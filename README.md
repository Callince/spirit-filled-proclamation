# Spirit-Filled Proclamation

Bilingual (English + Tamil) Flask website for a Catholic priest's daily-prayer ministry. Visitors get morning, midday, and night prayer reflections (text + audio + YouTube), today's Mass readings & Saint of the Day, sermons, devotions (Rosary / Novenas / Angelus), events, a testimonies wall, prayer-request and contact forms. Visitors can install it as a PWA and receive push notifications at prayer times.

The priest (and optional helpers) log into a private admin to post each day's content.

## Quick start (Windows / Bash)

```bash
# 1. Create venv + install deps
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt

# 2. Configure
cp .env.example .env
# Edit .env — set SECRET_KEY (generate via: python -c "import secrets; print(secrets.token_urlsafe(48))")

# 3. Initialize database
.venv/Scripts/python.exe -c "from app import app, db; ctx=app.app_context(); ctx.push(); db.create_all()"

# 4. Create the priest's admin login
.venv/Scripts/python.exe -m flask --app app seed-admin

# 5. Run
.venv/Scripts/python.exe app.py
# → http://localhost:5000   (admin: /admin/login)
```

## Default admin (already seeded for this dev install)

- URL: http://localhost:5000/admin/login
- Email: `digital@fourdm.com`
- Password: `changeme123` — **change this immediately** in /admin/users

## Drop your branding

- Save the priest's circular logo as `static/img/logo.png`
- Generate favicons + PWA icons: `flask --app app generate-icons`
- Add an Open-Graph cover at `static/img/og-cover.jpg` (1200×630 recommended)

## Configure socials, donations, prayer times

Log in as owner → **Settings** → fill in WhatsApp number / invite link, YouTube channel URL, Instagram, UPI ID, bank details, prayer times, etc.

## Daily workflow for the priest

1. Open `/admin/` (dashboard shows today's three slots).
2. Click **Post Morning Prayer** → fill in title, scripture, reflection (English + Tamil), paste YouTube URL, optionally attach audio.
3. Saving auto-emails the daily prayer to all confirmed newsletter subscribers and surfaces it on the home page.
4. Repeat for midday + night.
5. Approve testimonies and review prayer requests from the dashboard.

## Optional services

| Feature | Required env vars |
|---|---|
| YouTube live-banner + sermon thumbnails | `YOUTUBE_API_KEY`, `YOUTUBE_CHANNEL_ID` |
| Bot-spam protection | `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET` (free at cloudflare.com) |
| Push notifications | `VAPID_PUBLIC`, `VAPID_PRIVATE` — generate with `flask --app app vapid-keys` |
| Daily Mass readings | `UNIVERSALIS_BASE` (default works for India) |
| Email newsletter + admin alerts | `MAIL_SERVER`, `MAIL_USERNAME`, `MAIL_PASSWORD` (Gmail app password works) |
| S3 nightly backups | `BACKUP_DEST=s3`, `BACKUP_BUCKET`, AWS credentials |

## CLI commands

```bash
flask --app app seed-admin          # Create / update owner admin
flask --app app generate-icons      # Build favicons + PWA icons from logo.png
flask --app app vapid-keys          # Print fresh VAPID keypair
flask --app app send-test-newsletter you@example.com   # Test newsletter
flask --app app backup-now          # One-shot backup
```

## Project layout

```
app.py               Flask app factory + entry point
config.py            Environment-driven config
extensions.py        SQLAlchemy / Login / Babel / Mail / Limiter / Scheduler
models.py            All DB models
forms.py             WTForms with Turnstile + honeypot
cli.py               Custom flask CLI commands
jobs.py              APScheduler jobs (readings refresh, live poll, backup, push reminders)

routes/
  public.py          All public pages
  admin.py           Admin CRUD + moderation
  api.py             /api/live-status, /api/push/*, /api/readings, /api/search

services/
  universalis.py     Mass readings + Saint of Day fetcher
  youtube.py         Live status detection
  liturgy.py         Liturgical season + accent color
  push.py            Web-push sender (VAPID)
  newsletter.py      Daily email
  search.py          Site-wide search
  backup.py          Nightly DB + audio backup
  turnstile.py       Cloudflare bot check

templates/           Jinja2 templates (public + admin + emails + errors)
static/              CSS, JS, manifest, service-worker, uploads, icons, logo
translations/        Babel .po files (en + ta)
instance/app.db      SQLite (auto-created)
```

## Production deploy (sketch)

- **Host:** Railway, PythonAnywhere, or any Linux box with Python 3.11+
- **Domain:** Point `spiritfilledproclamation.com` at the host
- **HTTPS:** Cloudflare in front (free) — also needed for Turnstile + Push to work
- **Run:** `gunicorn -w 2 -b 0.0.0.0:5000 app:app`
- **Persist:** mount `instance/` and `static/uploads/audio/` on a volume that survives redeploys
- **Backups:** set `BACKUP_DEST=s3` + S3 credentials and ensure the scheduler runs (single-dyno deploy is fine)

## Security checklist before going live

- [ ] Rotate `SECRET_KEY` to a strong random value
- [ ] Change the seeded admin password (`/admin/users` → deactivate the default + create a fresh one)
- [ ] Configure Turnstile (otherwise public forms are open to bots)
- [ ] Configure mail so prayer requests reach the priest
- [ ] Set up at least one backup destination + verify a manual `flask backup-now`
- [ ] Replace the placeholder `static/img/og-cover.jpg`

## License

Private project — © Spirit-Filled Proclamation. All rights reserved.
