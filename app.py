import os
from datetime import datetime, date

from flask import Flask, g, request, session, render_template, url_for
from flask_babel import format_datetime, get_locale

from config import Config, DevelopmentConfig, ProductionConfig
from extensions import db, migrate, login_manager, babel, mail, limiter, scheduler
from models import (
    DEFAULT_SETTINGS,
    SiteSetting,
    DailyPrayer,
    Sermon,
    Event,
)


def _bool_env(name, default=False):
    v = os.environ.get(name)
    if v is None:
        return default
    return str(v).lower() in {"1", "true", "yes", "on"}


def select_locale():
    lang = session.get("lang")
    if lang in ("en", "ta"):
        return lang
    return request.accept_languages.best_match(["en", "ta"]) or "en"


def create_app(config=None):
    # On read-only serverless hosts (Vercel/Lambda) only /tmp is writable, so
    # point Flask's instance folder there. Harmless everywhere else.
    instance_override = None
    if os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        instance_override = os.path.abspath("/tmp/instance")
        os.environ.setdefault("UPLOAD_FOLDER", os.path.abspath("/tmp/uploads/audio"))

    app = Flask(__name__, instance_relative_config=True, instance_path=instance_override)

    if config is None:
        config = ProductionConfig if os.environ.get("FLASK_ENV") == "production" else DevelopmentConfig
    app.config.from_object(config)

    # Best-effort writable dirs — never crash the app if the FS is read-only.
    for _d in (app.instance_path, app.config["UPLOAD_FOLDER"]):
        try:
            os.makedirs(_d, exist_ok=True)
        except OSError:
            app.logger.warning("Could not create dir %s (read-only FS?)", _d)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    babel.init_app(app, locale_selector=select_locale)
    mail.init_app(app)
    limiter.init_app(app)

    from routes.public import bp as public_bp
    from routes.admin import bp as admin_bp
    from routes.api import bp as api_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(api_bp, url_prefix="/api")

    register_template_helpers(app)
    register_error_handlers(app)
    register_cli(app)

    # DB bootstrap (create tables + seed defaults + seed owner). Idempotent,
    # but against a REMOTE DB (Turso) it costs ~20 round-trips — which on
    # serverless runs on EVERY cold start. Once the schema exists, set
    # DB_AUTO_INIT=0 in the host env to skip it entirely.
    if _bool_env("DB_AUTO_INIT", default=True):
        with app.app_context():
            # (Note: create_all does NOT add new columns to pre-existing
            # tables — schema changes after first deploy need a migration.)
            try:
                db.create_all()
            except Exception:
                app.logger.warning("db.create_all() failed at startup", exc_info=True)
            seed_default_settings()
            _auto_seed_owner(app)

    if app.config.get("SCHEDULER_ENABLED") and not app.debug and not app.testing:
        from jobs import register_jobs
        register_jobs(app, scheduler)
        if not scheduler.running:
            scheduler.start()

    @app.before_request
    def _set_lang():
        g.lang = select_locale()

    @app.context_processor
    def _ctx():
        from services.liturgy import current_season
        lang = g.get("lang", "en")
        season_en, color, season_ta = current_season(date.today())
        return {
            "current_year": datetime.utcnow().year,
            "lang": lang,
            "settings": _settings_dict(),
            "liturgical_season": season_ta if lang == "ta" else season_en,
            "liturgical_season_en": season_en,
            "liturgical_color": color,
            "search_q": request.args.get("q", ""),
            "turnstile_site_key": app.config["TURNSTILE_SITE_KEY"],
            "plausible_domain": app.config.get("PLAUSIBLE_DOMAIN", ""),
            "plausible_src": app.config.get("PLAUSIBLE_SRC", ""),
        }

    return app


# Settings change rarely but are needed on every request. Cache them
# in-process for 60s so each page render saves one DB round-trip (which on
# serverless + remote Turso is a real network hop, not a local file read).
_settings_cache = {"at": 0.0, "data": None}


def _settings_dict():
    import time
    now = time.time()
    if _settings_cache["data"] is not None and now - _settings_cache["at"] < 60:
        return _settings_cache["data"]
    rows = SiteSetting.query.all()
    data = {r.key: r.value or "" for r in rows}
    _settings_cache["data"] = data
    _settings_cache["at"] = now
    return data


def seed_default_settings():
    try:
        existing = {row.key for row in SiteSetting.query.all()}
    except Exception:
        return
    added = False
    for key, value in DEFAULT_SETTINGS.items():
        if key not in existing:
            db.session.add(SiteSetting(key=key, value=value))
            added = True
    if added:
        db.session.commit()


def _auto_seed_owner(app):
    """Create the owner login on first boot from env vars — needed on
    serverless hosts (Vercel) where there's no shell to run `flask seed-admin`.

    Set ADMIN_EMAIL + ADMIN_PASSWORD in the host's env. Runs only when the
    users table is empty, so it never overwrites an existing account. Once an
    owner exists you can remove ADMIN_PASSWORD from the env.
    """
    from models import User
    email = os.environ.get("ADMIN_EMAIL", "").strip()
    password = os.environ.get("ADMIN_PASSWORD", "").strip()
    if not (email and password):
        return
    try:
        if User.query.count() > 0:
            return
        name = os.environ.get("ADMIN_NAME", "Father")
        user = User(email=email, name=name, role="owner", is_active=True)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        app.logger.info("Auto-seeded owner account %s", email)
    except Exception:
        db.session.rollback()
        app.logger.warning("Auto-seed owner failed", exc_info=True)


def register_template_helpers(app):
    @app.template_filter("youtube_id")
    def youtube_id(url):
        if not url:
            return ""
        import re
        patterns = [
            r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/embed/|youtube\.com/live/)([\w-]{11})",
        ]
        for p in patterns:
            m = re.search(p, url)
            if m:
                return m.group(1)
        return ""

    @app.template_filter("youtube_thumb")
    def youtube_thumb(url):
        vid = youtube_id(url)
        return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else ""

    @app.template_filter("nice_date")
    def nice_date(value):
        if not value:
            return ""
        if isinstance(value, str):
            return value
        try:
            return format_datetime(value, "EEEE, d MMMM y")
        except Exception:
            return value.strftime("%A, %d %B %Y")

    @app.template_filter("nice_time")
    def nice_time(value):
        if not value:
            return ""
        try:
            return format_datetime(value, "h:mm a")
        except Exception:
            return value.strftime("%I:%M %p")


def register_error_handlers(app):
    @app.errorhandler(404)
    def _404(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def _500(e):
        return render_template("errors/500.html"), 500


def register_cli(app):
    from cli import register_commands
    register_commands(app)


app = create_app()


if __name__ == "__main__":
    # NOTE: On Windows, opening http://localhost:5000/ in a browser causes
    # a 2-second per-request delay because Windows resolves "localhost" to
    # IPv6 (::1) first and waits for the IPv6 connection to time out before
    # falling back to IPv4. The Flask dev server is IPv4-only.
    #
    # Use http://127.0.0.1:5000/ instead — every page loads in ~15 ms.
    print("\n" + "=" * 60)
    print("  Spirit-Filled Proclamation — dev server")
    print("  Open: http://127.0.0.1:5000/   (NOT http://localhost:5000/)")
    print("        Using localhost on Windows adds a 2s IPv6 timeout.")
    print("=" * 60 + "\n")
    app.run(host="0.0.0.0", port=5000, debug=True)
