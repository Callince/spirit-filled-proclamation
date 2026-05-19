# Deploying to Render

## 1. Push to GitHub
This repo is already initialised. After cloning/forking, ensure `main` is pushed.

## 2. Create the Render Blueprint
1. Sign in at <https://render.com> (free).
2. **New +  →  Blueprint**.
3. Connect your GitHub and pick this repository.
4. Render reads `render.yaml` and provisions:
   - a **web service** (`spirit-filled-proclamation`)
   - a free **PostgreSQL** database (`sfp-db`)
5. `SECRET_KEY` and `CRON_TOKEN` are auto-generated. `DATABASE_URL` is wired
   automatically from the database.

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

## 6. Scheduled jobs (free tier)
Free Render web services sleep after ~15 min idle, so the in-process
scheduler (`SCHEDULER_ENABLED=0`) is intentionally off. Drive the jobs with a
free external cron such as **cron-job.org** or **GitHub Actions**, hitting:

| Schedule (IST) | URL |
|---|---|
| Daily 12:00 PM | `https://<svc>.onrender.com/api/cron/youtube-sync?token=CRON_TOKEN` |
| Daily 04:00 AM | `https://<svc>.onrender.com/api/cron/readings?token=CRON_TOKEN` |
| Daily 11:30 PM | `https://<svc>.onrender.com/api/cron/saint-prewarm?token=CRON_TOKEN` |
| Daily 02:00 AM | `https://<svc>.onrender.com/api/cron/backup?token=CRON_TOKEN` |

Copy `CRON_TOKEN` from the Render Environment tab. A cron ping also keeps the
dyno warm.

## 7. Upgrade notes
- **Persistent uploads:** the free tier filesystem is ephemeral. Saint/OG
  images regenerate automatically, but **priest-uploaded prayer audio** is
  lost on redeploy. Add a Render **Disk** (paid) mounted at
  `static/uploads/`, or move uploads to S3 (boto3 is already a dependency).
- **Always-on scheduler:** on a paid instance set `SCHEDULER_ENABLED=1` and
  you can drop the external cron.
- **Postgres free tier expires after 90 days** — back up regularly
  (`/api/cron/backup`) and recreate, or upgrade the DB.
