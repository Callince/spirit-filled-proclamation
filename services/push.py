"""Web-push notification sender (VAPID)."""
import json
from datetime import date

from flask import current_app, url_for
from pywebpush import webpush, WebPushException

from extensions import db
from models import PushSubscription, DailyPrayer


def _vapid_claims():
    return {"sub": current_app.config["VAPID_CONTACT"]}


def send_to_subscription(sub: PushSubscription, payload: dict):
    private_key = current_app.config.get("VAPID_PRIVATE")
    if not private_key:
        current_app.logger.info("VAPID_PRIVATE not configured; skipping push.")
        return False
    try:
        webpush(
            subscription_info={
                "endpoint": sub.endpoint,
                "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
            },
            data=json.dumps(payload),
            vapid_private_key=private_key,
            vapid_claims=_vapid_claims(),
        )
        return True
    except WebPushException as e:
        current_app.logger.warning("Push send failed: %s", e)
        # 404 / 410 → endpoint dead; clean up
        if hasattr(e, "response") and e.response is not None and e.response.status_code in (404, 410):
            db.session.delete(sub)
            db.session.commit()
        return False


def send_prayer_reminder(slot: str):
    """Notify all subscribers it's prayer time."""
    today = date.today()
    prayer = (
        DailyPrayer.query.filter_by(date=today, slot=slot).first()
        or DailyPrayer.query.filter_by(slot=slot)
        .order_by(DailyPrayer.date.desc())
        .first()
    )
    titles = {
        "morning": ("Morning Prayer", "காலை ஜெபம்"),
        "midday": ("Midday Prayer", "மதிய ஜெபம்"),
        "night": ("Night Prayer", "இரவு ஜெபம்"),
    }
    title_en, title_ta = titles.get(slot, ("Prayer", "ஜெபம்"))

    body_en = prayer.title_en if prayer else "Time to pray together. Tap to join."
    body_ta = (prayer.title_ta if prayer and prayer.title_ta else "ஒன்றாக ஜெபிக்க நேரம். சேர அழுத்தவும்.")

    base = current_app.config.get("BASE_URL", "")
    if prayer:
        deep_link = f"{base}/prayers/{prayer.date.isoformat()}/{prayer.slot}"
    else:
        deep_link = f"{base}/"

    sent = 0
    subs = PushSubscription.query.all()
    for sub in subs:
        payload = {
            "title": title_ta if sub.lang == "ta" else title_en,
            "body": body_ta if sub.lang == "ta" else body_en,
            "url": deep_link,
            "icon": "/static/icons/icon-192.png",
            "badge": "/static/icons/icon-96.png",
            "tag": f"prayer-{slot}",
        }
        if send_to_subscription(sub, payload):
            sent += 1
    return sent
