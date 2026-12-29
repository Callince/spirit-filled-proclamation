# Deploying to Vercel

> ⚠️ **Vercel is a sub-optimal host for this app.** It runs short-lived
> serverless functions with a read-only filesystem and no always-on process.
> Render (`DEPLOY.md`) or a DigitalOcean Droplet (`DEPLOY_DROPLET.md`) are
> better fits. Use Vercel only if you specifically need its CDN/DX.
>
> What does NOT work on Vercel and the workaround:
> | Feature | Problem | Workaround |
> |---|---|---|
> | Database | No persistent disk | **External Postgres** (Neon/Supabase, free) |
> | Scheduler (12 PM YouTube sync…) | No background process | **External cron** → `/api/cron/*` |
> | Audio uploads | Read-only FS | **S3** (boto3 already a dep) or skip |
> | Disk caches | `/tmp` wiped per cold start | Auto — just slower (refetch) |
> | Cold saint fetch (15–30 s) | 10 s timeout on Hobby (free) | **Pre-warm via cron** + Pro plan (60 s) |

## 1. Get a Turso (libSQL) database — SQLite that works on serverless
Turso is SQLite-compatible but **remote**, so it persists on Vercel (a local
SQLite *file* can't). Free tier is generous.

```bash
# install the Turso CLI (PowerShell)
irm get.tur.so/install.ps1 | iex      # or: npm i -g turso
turso auth signup                      # opens browser
turso db create spiritfilledproclamation --location sin   # Singapore
turso db show spiritfilledproclamation --url   # -> libsql://...-....turso.io
turso db tokens create spiritfilledproclamation           # -> eyJhbGc...  (the token)
```
Keep the **URL** and the **token** for step 4. (`config.py` turns them into
the `sqlite+libsql://…?authToken=…&secure=true` SQLAlchemy URL automatically.)

> Alternative: a free **Neon/Supabase Postgres** also works — set `DATABASE_URL`
> to its connection string instead of the two `TURSO_*` vars. `config.py`
> rewrites `postgres://` → `postgresql://`.

## 2. Push the repo to GitHub (already done)
```bash
git push origin main
```

## 3. Import into Vercel
1. <https://vercel.com/new> → import `spirit-filled-proclamation`.
2. Framework Preset: **Other**. Vercel detects `vercel.json` + `api/index.py`.
3. Leave build/output blank — `@vercel/python` builds the function.

## 4. Environment variables (Settings → Environment Variables)
| Key | Value |
|---|---|
| `TURSO_DATABASE_URL` | `libsql://…-….turso.io` (from `turso db show … --url`) |
| `TURSO_AUTH_TOKEN` | the `eyJ…` token (from `turso db tokens create …`) |
| `SECRET_KEY` | `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `CRON_TOKEN` | another `secrets.token_urlsafe(32)` |
| `SCHEDULER_ENABLED` | `0` |
| `FLASK_ENV` | `production` |
| `BASE_URL` | `https://<your-project>.vercel.app` |
| `UPLOAD_FOLDER` | `/tmp/uploads/audio` (note: audio won't persist) |
| `MAIL_DEFAULT_SENDER`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `YOUTUBE_API_KEY`, `YOUTUBE_CHANNEL_ID`, `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET`, `ADMIN_EMAIL` | same as local `.env` |

Deploy.

## 5. First-run schema + admin (automatic — no shell needed)
The schema auto-creates on first request (`db.create_all()`), and the owner
login **auto-creates from env vars** on first boot (so you don't need a shell,
which Vercel lacks). Add these to the Vercel env vars for the first deploy:

| Key | Value |
|---|---|
| `ADMIN_EMAIL` | `spiritfilledproclamation@gmail.com` |
| `ADMIN_PASSWORD` | a strong password you'll log in with |
| `ADMIN_NAME` | `Father` (optional) |

On the first request the app creates the owner account, then never touches it
again (it only seeds when the users table is empty). **After you've logged in
once, remove `ADMIN_PASSWORD`** from the env vars and redeploy for safety.

## 6. Scheduled jobs (external cron)
`vercel.json` already has a **Vercel Cron** entry that pre-warms tomorrow's
saint daily at 18:00 UTC (11:30 PM IST). It only works once you add a
`CRON_SECRET` env var (any `secrets.token_urlsafe(32)`) — Vercel sends it as
`Authorization: Bearer …`. For the other jobs use **cron-job.org** hitting
(token from step 4):
```
https://<proj>.vercel.app/api/cron/saint-prewarm?token=CRON_TOKEN   # 11:30 PM IST — avoids the 10s timeout next morning
https://<proj>.vercel.app/api/cron/readings?token=CRON_TOKEN        # 04:00 AM
https://<proj>.vercel.app/api/cron/youtube-sync?token=CRON_TOKEN    # 12:00 PM
```
`saint-prewarm` is important on Vercel: it warms the saint cache overnight so
the first daytime visitor doesn't hit the 15–30 s fetch (which would time out
on the free 10 s limit).

## 7. Gmail OAuth redirect URI
Google Cloud → Credentials → add:
`https://<proj>.vercel.app/admin/mail/oauth/callback`

## Known limitations on Vercel
- **Audio uploads vanish** between deploys/cold-starts — wire S3 or avoid.
- **Saint/OG images** can't be written to `static/` (read-only); they fall
  back to remote URLs / the bundled fallback image automatically.
- **First request after idle** is slow (cold start + uncached fetches).
- **10 s function timeout** on Hobby — upgrade to Pro (60 s) if any page
  still times out after pre-warming.
