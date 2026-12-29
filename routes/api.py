from datetime import date, datetime

from flask import Blueprint, jsonify, request, abort, g, url_for

from extensions import db, limiter
from models import PushSubscription
from services.youtube import get_live_status
from services.universalis import summary_for as readings_summary
from services.search import search as run_search
from services.saint_of_day import saint_for


bp = Blueprint("api", __name__)


def _public_image_url(path_or_url: str) -> str:
    """Convert '/static/uploads/saints/abc.jpg' → absolute URL.
    Leaves external https:// URLs untouched.
    """
    if not path_or_url:
        return ""
    if path_or_url.startswith(("http://", "https://")):
        return path_or_url
    return request.url_root.rstrip("/") + path_or_url


def _fallback_image_url() -> str:
    """Brand fallback shown when no saint image was found."""
    return request.url_root.rstrip("/") + url_for("static", filename="img/saint-fallback.webp")


def _summarize(text: str, max_chars: int = 320) -> str:
    """First-sentence(s) summary suitable for cards/notifications."""
    if not text:
        return ""
    t = " ".join(text.split())  # collapse newlines/whitespace
    if len(t) <= max_chars:
        return t
    cut = t[: max_chars]
    last_dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if last_dot > max_chars * 0.5:
        return cut[: last_dot + 1].strip()
    last_space = cut.rfind(" ")
    return (cut[: last_space if last_space > 0 else max_chars]).strip() + "…"


def _saint_payload(
    d: date,
    *,
    lang: str | None = None,
    summary: bool = False,
) -> dict:
    """Shared shape for /api/saint endpoints.

    Query params honored by the public endpoints:
      ?lang=en | ?lang=ta   — return only that language's name + description
      ?summary=true         — return only a ~300-char summary (cuts payload ~95%)
    """
    s = saint_for(d)

    raw_img = s.get("image", "")
    image_url = _public_image_url(raw_img) if raw_img else _fallback_image_url()
    is_fallback = not raw_img

    desc_en = s.get("description", "") or ""
    desc_ta = s.get("description_ta", "") or ""
    if summary:
        desc_en = _summarize(desc_en)
        desc_ta = _summarize(desc_ta)

    name_field: dict | str
    desc_field: dict | str
    if lang in ("en", "ta"):
        name_field = s.get(f"name_{lang}", "") or s.get("name_en", "")
        desc_field = desc_ta if lang == "ta" else desc_en
    else:
        name_field = {"en": s.get("name_en", ""), "ta": s.get("name_ta", "")}
        desc_field = {"en": desc_en, "ta": desc_ta}

    return {
        "date":           s.get("date"),
        "has_saint":      s.get("has_saint", False),
        "name":           name_field,
        "type":           s.get("type", "FERIA"),
        "description":    desc_field,
        "quote":          s.get("quote", ""),
        "image":          image_url,
        "image_is_fallback": is_fallback,
        "image_source":   s.get("image_remote", ""),
        "source_url":     s.get("source_url", ""),
        "season":         s.get("season", ""),
        "next_saint":     s.get("next_saint"),
    }


def _parse_saint_params():
    """Read ?lang= and ?summary= from query string."""
    lang = (request.args.get("lang") or "").lower() or None
    if lang not in (None, "en", "ta"):
        lang = None
    summary = (request.args.get("summary") or "").lower() in ("1", "true", "yes")
    return lang, summary


@bp.route("/live-status")
def live_status():
    data = get_live_status()
    return jsonify(
        {
            "is_live": bool(data.get("is_live")),
            "video_id": data.get("video_id", ""),
            "title": data.get("title", ""),
        }
    )


@bp.route("/readings/today")
def readings_today():
    return jsonify(readings_summary(date.today()))


# ============================================================
#  Saint of the Day  (public JSON API)
#  GET /api/saint              → today
#  GET /api/saint/2026-05-12   → specific date
# ============================================================
@bp.route("/saint")
@bp.route("/saint/today")
@limiter.limit("60 per minute")
def saint_today_api():
    lang, summary = _parse_saint_params()
    resp = jsonify(_saint_payload(date.today(), lang=lang, summary=summary))
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@bp.route("/saint/<date_str>")
@limiter.limit("60 per minute")
def saint_on_date_api(date_str):
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"error": "date must be YYYY-MM-DD"}), 400
    lang, summary = _parse_saint_params()
    resp = jsonify(_saint_payload(d, lang=lang, summary=summary))
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@bp.route("/saints/range/<start>/<end>")
@limiter.limit("20 per minute")
def saints_range_api(start, end):
    """Return a list of saints between two dates (inclusive).

    Capped at 31 days to keep response sizes sane. Useful for week/month
    calendar widgets. Respects ?lang= and ?summary= just like single-date.
    """
    from datetime import timedelta

    try:
        d_start = datetime.strptime(start, "%Y-%m-%d").date()
        d_end = datetime.strptime(end, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"error": "dates must be YYYY-MM-DD"}), 400

    if d_end < d_start:
        return jsonify({"error": "end must be >= start"}), 400

    delta_days = (d_end - d_start).days
    if delta_days > 30:
        return jsonify({"error": "range is capped at 31 days"}), 400

    lang, summary = _parse_saint_params()
    days = []
    cursor = d_start
    while cursor <= d_end:
        days.append(_saint_payload(cursor, lang=lang, summary=summary))
        cursor += timedelta(days=1)

    resp = jsonify({
        "start":  d_start.isoformat(),
        "end":    d_end.isoformat(),
        "count":  len(days),
        "saints": days,
    })
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Cache-Control"] = "public, max-age=21600"  # 6 hours
    return resp


@bp.route("/saints/week")
@limiter.limit("20 per minute")
def saints_week_api():
    """Convenience endpoint: today + next 6 days. Equivalent to
    /api/saints/range/<today>/<today+6>.
    """
    from datetime import timedelta
    today = date.today()
    lang, summary = _parse_saint_params()
    days = [
        _saint_payload(today + timedelta(days=i), lang=lang, summary=summary)
        for i in range(7)
    ]
    resp = jsonify({
        "start":  today.isoformat(),
        "end":    (today + timedelta(days=6)).isoformat(),
        "count":  7,
        "saints": days,
    })
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@bp.route("/search")
def api_search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"prayers": [], "sermons": []})
    results = run_search(q, lang=g.get("lang", "en"))
    payload = {
        "prayers": [
            {
                "title": p.title_en,
                "scripture_ref": p.scripture_ref,
                "date": p.date.isoformat(),
                "slot": p.slot,
                "url": f"/prayers/{p.date.isoformat()}/{p.slot}",
            }
            for p in results["prayers"][:10]
        ],
        "sermons": [
            {"title": s.title_en, "url": s.youtube_url}
            for s in results["sermons"][:10]
        ],
    }
    return jsonify(payload)


@bp.route("/push/subscribe", methods=["POST"])
@limiter.limit("30 per hour")
def push_subscribe():
    data = request.get_json(silent=True) or {}
    sub = data.get("subscription") or {}
    keys = sub.get("keys") or {}
    endpoint = sub.get("endpoint")
    p256dh = keys.get("p256dh")
    auth = keys.get("auth")
    lang = data.get("lang", "en")
    if not (endpoint and p256dh and auth):
        return jsonify({"error": "invalid subscription"}), 400

    existing = PushSubscription.query.filter_by(endpoint=endpoint).first()
    if existing:
        existing.p256dh = p256dh
        existing.auth = auth
        existing.lang = lang if lang in ("en", "ta") else "en"
        existing.last_seen = datetime.utcnow()
    else:
        existing = PushSubscription(
            endpoint=endpoint,
            p256dh=p256dh,
            auth=auth,
            lang=lang if lang in ("en", "ta") else "en",
        )
        db.session.add(existing)
    db.session.commit()
    return jsonify({"ok": True})


@bp.route("/push/unsubscribe", methods=["POST"])
def push_unsubscribe():
    data = request.get_json(silent=True) or {}
    endpoint = data.get("endpoint")
    if not endpoint:
        return jsonify({"error": "endpoint required"}), 400
    PushSubscription.query.filter_by(endpoint=endpoint).delete()
    db.session.commit()
    return jsonify({"ok": True})


# ============================================================
#  External cron trigger
#  Render's free web service sleeps after ~15 min idle, so the
#  in-process APScheduler can't be relied on. An external free
#  cron (cron-job.org / GitHub Actions / UptimeRobot) hits these
#  endpoints on a schedule. Protected by a shared CRON_TOKEN.
# ============================================================
@bp.route("/cron/<job>")
@limiter.exempt
def cron_run(job):
    import hmac, os
    from flask import current_app
    token = request.args.get("token", "")
    expected = current_app.config.get("CRON_TOKEN", "")
    # Vercel Cron (vercel.json "crons") can't add ?token=; it sends
    # "Authorization: Bearer $CRON_SECRET" instead.
    vercel_secret = os.environ.get("CRON_SECRET", "")
    same = lambda a, b: hmac.compare_digest(a.encode(), b.encode())  # bytes: str form raises on non-ASCII
    ok = (expected and same(token, expected)) or (
        vercel_secret and same(request.headers.get("Authorization", ""), f"Bearer {vercel_secret}")
    )
    if not ok:
        abort(403)

    if job == "youtube-sync":
        from services.youtube import import_all_videos
        res = import_all_videos(auto_classify=True)
        return jsonify({"ok": True, "job": job, **res})

    if job == "readings":
        from services.universalis import refresh_today as r1
        from services.tamil_readings import refresh_today as r2
        r1(); r2()
        return jsonify({"ok": True, "job": job})

    if job == "saint-prewarm":
        from datetime import timedelta
        from services.saint_of_day import saint_for
        saint_for(date.today() + timedelta(days=1))
        return jsonify({"ok": True, "job": job})

    if job == "backup":
        from services.backup import run_backup
        run_backup()
        return jsonify({"ok": True, "job": job})

    return jsonify({"ok": False, "error": f"unknown job '{job}'"}), 400
