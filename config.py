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


def _resolve_database_uri() -> str:
    """Pick the DB connection string, preferring Turso (libSQL) when set.

    Turso is SQLite-compatible but remote, so it works on serverless hosts
    (Vercel) where a local SQLite file can't persist. Configure with either:

      TURSO_DATABASE_URL = libsql://<db>-<org>.turso.io   (from `turso db show`)
      TURSO_AUTH_TOKEN   = <token>                        (from `turso db tokens create`)

    …and we build the SQLAlchemy URL:
      sqlite+libsql://<db>-<org>.turso.io/?authToken=<token>&secure=true

    Falls back to DATABASE_URL (Postgres/SQLite), then a local SQLite file.
    """
    turso_url = os.environ.get("TURSO_DATABASE_URL", "").strip()
    turso_token = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
    if turso_url:
        host = turso_url.replace("libsql://", "").replace("https://", "").rstrip("/")
        q = f"?authToken={turso_token}&secure=true" if turso_token else "?secure=true"
        return f"sqlite+libsql://{host}/{q}"

    return _normalize_db_url(
        os.environ.get("DATABASE_URL", f"sqlite:///{BASE_DIR / 'instance' / 'app.db'}")
    )


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
    SQLALCHEMY_DATABASE_URI = _resolve_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # libSQL/Turso is remote SQLite — don't keep stale pooled connections.
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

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
