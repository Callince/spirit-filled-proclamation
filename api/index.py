"""Vercel serverless entry point.

Vercel's @vercel/python runtime imports a WSGI/ASGI callable named `app`
from the file matched by the route. We re-export the Flask app from the
project root so every request is handled by the existing application.

NOTE: Vercel is a constrained serverless host. For this to work you MUST set
these env vars in the Vercel project (Settings → Environment Variables):

  DATABASE_URL        external Postgres (Neon / Supabase) — SQLite won't persist
  SCHEDULER_ENABLED   0   (no always-on process on serverless)
  CRON_TOKEN          shared secret for the external cron hitting /api/cron/*
  SECRET_KEY, BASE_URL, MAIL_*, GOOGLE_*, YOUTUBE_*, TURNSTILE_*, ADMIN_EMAIL

See DEPLOY_VERCEL.md for the full setup + caveats.
"""
import os
import sys

# Ensure the project root (one level up from api/) is importable.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app  # noqa: E402  Flask WSGI application

# Vercel looks for a module-level `app` callable — this re-export is it.
