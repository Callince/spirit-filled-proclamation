import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _bool(value, default=False):
    if value is None:
        return default
    return str(value).lower() in {"1", "true", "yes", "on"}


def _normalize_db_url(url: str) -> str:
    """Render/Heroku hand out 'postgres://…' but SQLAlchemy 2.x needs
    'postgresql://'."""
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def _resolve_database() -> tuple:
    """Return (SQLALCHEMY_DATABASE_URI, SQLALCHEMY_ENGINE_OPTIONS).

    Prefers Turso (libSQL) when TURSO_DATABASE_URL is set — remote SQLite that
    works on serverless (Vercel). Two non-obvious requirements of the
    sqlalchemy-libsql + libsql-experimental stack:

      1. The driver URL must be https://host/?... (note the slash before "?").
         A single slash yields "https://host?..." which Rust's http::Uri
         rejects with InvalidUriChar. We use a DOUBLE slash in the SQLAlchemy
         URL so url.database becomes "/" → the driver URL keeps its slash.
      2. libsql-experimental IGNORES authToken in the query string; the token
         must be passed as the `auth_token` connect arg. So we put it in
         connect_args, NOT the URL.

    Falls back to DATABASE_URL (Postgres/SQLite), then a local SQLite file.
    """
    opts = {"pool_pre_ping": True}
    turso_url = os.environ.get("TURSO_DATABASE_URL", "").strip()
    turso_token = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
    if turso_url:
        host = turso_url.replace("libsql://", "").replace("https://", "").rstrip("/")
        uri = f"sqlite+libsql://{host}//?secure=true"   # double slash on purpose
        if turso_token:
            opts["connect_args"] = {"auth_token": turso_token}
        return uri, opts

    uri = _normalize_db_url(
        os.environ.get("DATABASE_URL", f"sqlite:///{BASE_DIR / 'instance' / 'app.db'}")
    )
    return uri, opts


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
    SQLALCHEMY_DATABASE_URI, SQLALCHEMY_ENGINE_OPTIONS = _resolve_database()
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # External-cron shared secret (free Render web services sleep, so the
    # in-process APScheduler can't be relied on — an external cron hits
    # /cron/<job>?token=CRON_TOKEN instead).
    CRON_TOKEN = os.environ.get("CRON_TOKEN", "")

    BASE_URL = os.environ.get("BASE_URL", "http://localhost:5000")
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "priest@spiritfilledproclamation.com")

    BABEL_DEFAULT_LOCALE = "en"
    BABEL_SUPPORTED_LOCALES = ["en", "ta"]
    BABEL_DEFAULT_TIMEZONE = os.environ.get("TZ", "Asia/Kolkata")

    MAIL_SERVER = os.environ.get("MAIL_SERVER", "localhost")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", 25))
    MAIL_USE_TLS = _bool(os.environ.get("MAIL_USE_TLS"), True)
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.environ.get(
        "MAIL_DEFAULT_SENDER",
        "Spirit-Filled Proclamation <noreply@spiritfilledproclamation.com>",
    )

    # Google OAuth 2.0 — used by the Gmail-API mail sender as a more reliable
    # alternative to SMTP app passwords. Configure once via the Google Cloud
    # Console (see admin docs), then the priest connects their account once at
    # /admin/mail/oauth/start.
    GOOGLE_CLIENT_ID     = os.environ.get("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")

    YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY", "")
    YOUTUBE_CHANNEL_ID = os.environ.get("YOUTUBE_CHANNEL_ID", "")

    TURNSTILE_SITE_KEY = os.environ.get("TURNSTILE_SITE_KEY", "")
    TURNSTILE_SECRET = os.environ.get("TURNSTILE_SECRET", "")

    VAPID_PUBLIC = os.environ.get("VAPID_PUBLIC", "")
    VAPID_PRIVATE = os.environ.get("VAPID_PRIVATE", "")
    VAPID_CONTACT = os.environ.get("VAPID_CONTACT", "mailto:admin@example.com")

    UNIVERSALIS_BASE = os.environ.get("UNIVERSALIS_BASE", "https://universalis.com/India/")

    # Analytics — privacy-friendly. Set PLAUSIBLE_DOMAIN to enable.
    # Leave blank to disable (no script loaded, no requests sent).
    PLAUSIBLE_DOMAIN = os.environ.get("PLAUSIBLE_DOMAIN", "")
    # Optional self-hosted Plausible URL (default: official plausible.io)
    PLAUSIBLE_SRC = os.environ.get("PLAUSIBLE_SRC", "https://plausible.io/js/script.js")

    BACKUP_DEST = os.environ.get("BACKUP_DEST", "local")
    BACKUP_BUCKET = os.environ.get("BACKUP_BUCKET", "")
    AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1")

    # Overridable so a Render persistent Disk path can be injected in prod
    UPLOAD_FOLDER = os.environ.get(
        "UPLOAD_FOLDER", str(BASE_DIR / "static" / "uploads" / "audio")
    )
    MAX_CONTENT_LENGTH = 20 * 1024 * 1024  # 20 MB

    RATELIMIT_DEFAULT = "200 per hour"
    RATELIMIT_STORAGE_URI = "memory://"

    SCHEDULER_ENABLED = _bool(os.environ.get("SCHEDULER_ENABLED"), True)


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
