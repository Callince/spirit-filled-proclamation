# Deploying to Render

## 1. Push to GitHub
This repo is already initialised. After cloning/forking, ensure `main` is pushed.

## Database: SQLite on a persistent Disk

This Blueprint uses **SQLite stored on a Render Disk** at
`/var/data/app.db` (env `DATABASE_URL=sqlite:////var/data/app.db`).

> ⚠️ **Render Disks require a paid instance plan** (`plan: starter`,
> ≈ $7/mo). The free plan **cannot mount a disk** — without one, the
> filesystem is ephemeral and **all SQLite data is wiped on every
> deploy/restart** (admin logins, prayers, testimonies, subscribers,
> sermon curation). Decide which you want:
>
> | Option | Cost | Data durability |
> |---|---|---|
> | SQLite + Disk (this `render.yaml`) | ~$7/mo | ✅ persists across deploys |
> | SQLite, free plan, no disk | $0 | ❌ wiped every deploy — demo only |
> | Free Postgres (revert change) | $0 | ✅ persists ~90 days, then recreate |
>
> To revert to **free Postgres**: in `render.yaml` set `plan: free`,
> delete the `disk:` block, change `DATABASE_URL` to
> `fromDatabase: {name: sfp-db, property: connectionString}`, set
> `SCHEDULER_ENABLED` to `"0"`, and re-add the `databases:` block:
> ```yaml
> databases:
>   - name: sfp-db
>     plan: free
>     region: singapore
> ```
> (`config.py` auto-rewrites `postgres://` → `postgresql://`; no code change.)

## 2. Create the Render Blueprint
1. Sign in at <https://render.com>.
2. **New +  →  Blueprint**.
3. Connect your GitHub and pick this repository.
4. Render reads `render.yaml` and provisions the **web service** with a
   1 GB **persistent Disk** mounted at `/var/data`.
5. `SECRET_KEY` and `CRON_TOKEN` are auto-generated. `DATABASE_URL` points
   at the SQLite file on the disk. The schema auto-creates on first boot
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
- **The Disk holds the database only.** Priest-uploaded prayer **audio**
  (`static/uploads/audio/`) still lives on the ephemeral app filesystem and
  is lost on redeploy. To persist audio too, either set the env var
  `UPLOAD_FOLDER=/var/data/uploads/audio` *and* serve it via a route (it's
  outside Flask's `static/`), or move uploads to S3 (boto3 is already a
  dependency). Saint/OG images regenerate automatically, so their loss is
  harmless.
- **Back up regularly** via `/api/cron/backup` or `flask backup-now`
  regardless of DB choice — a single Disk is not a backup.
- **Free Postgres alternative:** see the box at the top of this file to
  revert to a $0 (90-day) managed Postgres instead of a paid Disk.
