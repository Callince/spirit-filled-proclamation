# Deploying to a DigitalOcean Droplet

A Droplet is a full Linux VM, so this is the **best fit** for this app:
SQLite persists on the 10 GB disk, the in-process scheduler runs 24/7
(no external cron), and there are no paid add-ons.

Specs assumed: **Ubuntu 24.04 LTS**, 1 vCPU / 512 MB / 10 GB, Bangalore.

---

## 1. Create the Droplet
- SSH key: the one you just added (`spirit-filled-deploy`)
- After it boots, copy the Droplet's **public IPv4** (e.g. `139.59.x.x`)

## 2. SSH in
From your machine (Git Bash / PowerShell):
```bash
ssh root@<DROPLET_IP>
```
(Your existing `~/.ssh/id_ed25519` authenticates automatically.)

## 3. Give the Droplet read access to the private GitHub repo
On the **Droplet**:
```bash
ssh-keygen -t ed25519 -C "droplet-deploy" -f ~/.ssh/id_ed25519 -N ""
cat ~/.ssh/id_ed25519.pub
```
Copy that line → GitHub → your repo **spirit-filled-proclamation** →
**Settings → Deploy keys → Add deploy key** → paste, name it `droplet`,
leave "Allow write access" **unchecked** → Add.

Verify:
```bash
ssh -T git@github.com    # type "yes"; expect "Hi Callince/... successfully authenticated"
```

## 4. Run the bootstrap
Still on the Droplet:
```bash
# clone just to get the deploy script, then hand the repo URL to it
git clone git@github.com:Callince/spirit-filled-proclamation.git /tmp/sfp
sudo bash /tmp/sfp/deploy/setup.sh git@github.com:Callince/spirit-filled-proclamation.git
```
This installs Python/nginx, makes swap, creates the `sfp` user, clones to
`/opt/spirit-filled`, builds the venv, compiles translations, and starts
gunicorn + nginx + the firewall. It will warn that `.env` is missing — next step.

## 5. Create the production `.env`
```bash
sudo -u sfp nano /opt/spirit-filled/.env
```
Paste your values (from your local `D:\vimal\.env`), with these prod changes:
```ini
FLASK_ENV=production
SECRET_KEY=<run: python3 -c "import secrets;print(secrets.token_urlsafe(48))">
DATABASE_URL=sqlite:////opt/spirit-filled/instance/app.db
BASE_URL=http://<DROPLET_IP>          # later: https://spiritfilledproclamation.com
SCHEDULER_ENABLED=1                   # always-on VM → in-process scheduler works
ADMIN_EMAIL=spiritfilledproclamation@gmail.com
# Mail / Gmail OAuth / YouTube / Turnstile — same secret values as local .env
```
Then restart and create the priest's login:
```bash
sudo systemctl restart spirit-filled
sudo -u sfp /opt/spirit-filled/.venv/bin/flask --app app seed-admin
sudo -u sfp /opt/spirit-filled/.venv/bin/flask --app app generate-icons
```

## 6. Verify
Open `http://<DROPLET_IP>/` — the site should load. Admin at `/admin/login`.
```bash
sudo systemctl status spirit-filled     # should be active (running)
sudo journalctl -u spirit-filled -f     # live logs
```

## 7. Domain + HTTPS (when DNS is ready)
Point an A record `spiritfilledproclamation.com → <DROPLET_IP>`, then:
```bash
sudo sed -i 's/server_name _;/server_name spiritfilledproclamation.com www.spiritfilledproclamation.com;/' \
     /etc/nginx/sites-available/spirit-filled
sudo nginx -t && sudo systemctl reload nginx
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d spiritfilledproclamation.com -d www.spiritfilledproclamation.com
```
Then update `.env`: `BASE_URL=https://spiritfilledproclamation.com`, restart,
and add the prod OAuth redirect in Google Cloud:
`https://spiritfilledproclamation.com/admin/mail/oauth/callback`

## 8. Deploying updates later
```bash
ssh root@<DROPLET_IP>
cd /opt/spirit-filled
sudo -u sfp git pull --ff-only
sudo -u sfp .venv/bin/pip install -r requirements.txt   # only if deps changed
sudo -u sfp .venv/bin/pybabel compile -d translations    # only if .po changed
sudo systemctl restart spirit-filled
```

## Notes
- **SQLite lives at** `/opt/spirit-filled/instance/app.db` on the persistent
  disk — survives restarts, reboots and redeploys. Back it up:
  `flask --app app backup-now` (or `/api/cron/backup`).
- **Scheduler runs natively** (`SCHEDULER_ENABLED=1`) — daily YouTube sync
  (12 PM), readings, saint pre-warm, backup all fire automatically. No
  external cron needed.
- **512 MB RAM:** the 1 GB swap from setup.sh covers pip builds and traffic
  spikes. If you see OOM, drop gunicorn to `--workers 1` in
  `deploy/spirit-filled.service`.
