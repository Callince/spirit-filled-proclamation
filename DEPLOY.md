# Deploying to Render

## 1. Push to GitHub
This repo is already initialised. After cloning/forking, ensure `main` is pushed.

## Database: free managed PostgreSQL

This Blueprint provisions a **free Render PostgreSQL** instance (`sfp-db`)
and wires `DATABASE_URL` into the web service automatically. `config.py`
rewrites the `postgres://` URL Render injects → `postgresql://`, and
`db.create_all()` builds the schema on first boot. **No code changes, $0,
and data survives every deploy.**

> Free Postgres caveats: it's paused if idle and **expires ~90 days** after
> creation — back up regularly (`/api/cron/backup`) and recreate, or attach
> a card to keep it. SQLite is **not** used in this Blueprint because
> Render's free filesystem is ephemeral (would wipe the DB every deploy);
> the only durable SQLite option needs a paid disk (~$7/mo, `plan: starter`).

## 2. Create the Render Blueprint
1. Sign in at <https://render.com>.
2. **New +  →  Blueprint**.
3. Connect your GitHub and pick this repository.
4. Render reads `render.yaml` and provisions a free **web service** plus a
   free **PostgreSQL** database (`sfp-db`).
5. `SECRET_KEY` and `CRON_TOKEN` are auto-generated. `DATABASE_URL` is wired
   from the database automatically. The schema auto-creates on first boot
   (`db.create_all()`).

## 3. Set the secret env vars
In the service's **Environment** tab fill the `sync:false` keys:

| Key | Value |
|---|---|
| `BASE_URL` | `https://<your-service>.onrender.com` (after first deploy) |
| `MAIL_DEFAULT_SENDER` | `Spirit-Filled Proclamation <spiritfilledproclamation@gmail.com>` |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | from Google Cloud (Gmail OAuth) |
| `YOUTUBE_API_KEY` / `YOUTUBE_CHANNEL_ID` | from Google Cloud / the channel |
| `TURNSTILE_SITE_KEY` / `TURNSTILE_SECRET` | from Cloudflare Turnstile |
| `ADMIN_EMAIL` | priest's inbox for notifications |

Then **Manual Deploy → Clear build cache & deploy**.

## 4. First-run setup
The schema auto-creates on boot (`db.create_all()`). Then, in the Render
**Shell** (or locally against the prod `DATABASE_URL`):

```bash
flask seed-admin            # create the priest's owner login
flask generate-icons        # favicons/PWA icons from the logo
```

## 5. Gmail OAuth redirect URI
In Google Cloud → Credentials → your OAuth client, add the production
redirect URI:

```
https://<your-service>.onrender.com/admin/mail/oauth/callback
```

Then log in to `/admin/settings` and click **Connect with Google**.

## 6. Scheduled jobs
The Starter (paid) instance is **always-on**, so `render.yaml` sets
`SCHEDULER_ENABLED=1` and the in-process APScheduler runs every job
(YouTube 12 PM sync, readings 04:00, saint pre-warm 23:30, backup 02:00).
**No external cron is required.**

If you run on a sleeping free instance instead, set `SCHEDULER_ENABLED=0`
and drive the jobs with a free external cron (cron-job.org / GitHub
Actions), which also keeps the dyno warm:

| Schedule (IST) | URL |
|---|---|
| Daily 12:00 PM | `https://<svc>.onrender.com/api/cron/youtube-sync?token=CRON_TOKEN` |
| Daily 04:00 AM | `https://<svc>.onrender.com/api/cron/readings?token=CRON_TOKEN` |
| Daily 11:30 PM | `https://<svc>.onrender.com/api/cron/saint-prewarm?token=CRON_TOKEN` |
| Daily 02:00 AM | `https://<svc>.onrender.com/api/cron/backup?token=CRON_TOKEN` |

Copy `CRON_TOKEN` from the Render Environment tab.

## 7. Notes
- **Database is the free Postgres** (`sfp-db`) — it persists across deploys.
  Priest-uploaded prayer **audio** (`static/uploads/audio/`) still lives on
  the ephemeral web filesystem and is **lost on redeploy**; saint/OG images
  regenerate automatically so their loss is harmless. To keep audio, move
  uploads to S3 (boto3 is already a dependency) or run on a paid instance
  with a disk.
- **Back up regularly** via `/api/cron/backup` or `flask backup-now` — the
  free Postgres expires ~90 days after creation.
- **Want durable SQLite instead?** Switch to a paid instance: in
  `render.yaml` set `plan: starter`, add a `disk:` at `/var/data`, set
  `DATABASE_URL` to `sqlite:////var/data/app.db`, `SCHEDULER_ENABLED=1`,
  and delete the `databases:` block (~$7/mo, no external cron needed).
