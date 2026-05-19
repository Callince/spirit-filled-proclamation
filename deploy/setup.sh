#!/usr/bin/env bash
# ============================================================
# Spirit-Filled Proclamation — DigitalOcean Droplet bootstrap
# Ubuntu 24.04 LTS. Run as root on a FRESH droplet:
#
#   sudo bash setup.sh git@github.com:Callince/spirit-filled-proclamation.git
#
# Idempotent — safe to re-run. Assumes a GitHub deploy key for the
# private repo is already added (the guide covers that step first).
# ============================================================
set -euo pipefail

REPO_URL="${1:?Usage: setup.sh <git-ssh-or-https-repo-url>}"
APP_DIR="/opt/spirit-filled"
APP_USER="sfp"

echo "==> 1/8  System packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip git nginx ufw

echo "==> 2/8  Swap (512 MB droplet needs it for pip builds)"
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 1G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> 3/8  App user + directory"
id -u "$APP_USER" &>/dev/null || useradd --system --create-home --shell /bin/bash "$APP_USER"
mkdir -p "$APP_DIR"
chown -R "$APP_USER:$APP_USER" "$APP_DIR"

echo "==> 4/8  Clone / update the repo"
if [ -d "$APP_DIR/.git" ]; then
  sudo -u "$APP_USER" git -C "$APP_DIR" pull --ff-only
else
  sudo -u "$APP_USER" git clone "$REPO_URL" "$APP_DIR"
fi

echo "==> 5/8  Python venv + dependencies"
sudo -u "$APP_USER" python3 -m venv "$APP_DIR/.venv"
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install --upgrade pip
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

echo "==> 6/8  Compile translations + ensure instance/uploads dirs"
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pybabel" compile -d "$APP_DIR/translations" || true
sudo -u "$APP_USER" mkdir -p "$APP_DIR/instance" "$APP_DIR/static/uploads/audio"

if [ ! -f "$APP_DIR/.env" ]; then
  echo "    !! $APP_DIR/.env not found — create it before starting (see DEPLOY_DROPLET.md §4)"
fi

echo "==> 7/8  systemd service"
cp "$APP_DIR/deploy/spirit-filled.service" /etc/systemd/system/spirit-filled.service
systemctl daemon-reload
systemctl enable spirit-filled
systemctl restart spirit-filled

echo "==> 8/8  nginx + firewall"
cp "$APP_DIR/deploy/nginx-spirit-filled.conf" /etc/nginx/sites-available/spirit-filled
ln -sf /etc/nginx/sites-available/spirit-filled /etc/nginx/sites-enabled/spirit-filled
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
ufw allow OpenSSH
ufw allow 'Nginx Full'
ufw --force enable

echo
echo "============================================================"
echo " Done. Service status:"
systemctl --no-pager --lines=5 status spirit-filled || true
echo "------------------------------------------------------------"
echo " Visit  http://<droplet-ip>/  to verify."
echo " Then:  sudo -u $APP_USER $APP_DIR/.venv/bin/flask --app app seed-admin"
echo "============================================================"
