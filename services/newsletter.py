"""Daily prayer email newsletter."""
from flask import current_app, render_template, url_for
from flask_mail import Message

from extensions import db, mail
from models import NewsletterSubscriber, DailyPrayer
from services.mail_send import send_message  # prefers Gmail OAuth, falls back to SMTP


def send_for_prayer(prayer: DailyPrayer, recipients=None):
    """Email a freshly published prayer to all confirmed subscribers."""
    if recipients is None:
        recipients = NewsletterSubscriber.query.filter_by(confirmed=True).filter(
            NewsletterSubscriber.unsubscribed_at.is_(None)
        ).all()

    sent = 0
    base_url = current_app.config.get("BASE_URL", "")
    for sub in recipients:
        try:
            unsub_url = f"{base_url}/newsletter/unsubscribe/{sub.confirm_token}"
            prayer_url = f"{base_url}/prayers/{prayer.date.isoformat()}/{prayer.slot}"
            html = render_template(
                "emails/new_prayer.html",
                prayer=prayer,
                lang=sub.lang,
                unsub_url=unsub_url,
                prayer_url=prayer_url,
            )
            subject = (
                prayer.title_for(sub.lang)
                or ("Today's Prayer" if sub.lang == "en" else "இன்றைய ஜெபம்")
            )
            msg = Message(subject=subject, recipients=[sub.email], html=html)
            if send_message(msg):
                sent += 1
        except Exception:
            current_app.logger.warning("Newsletter send failed for %s", sub.email, exc_info=True)
    return sent


def send_confirmation(sub: NewsletterSubscriber):
    base = current_app.config.get("BASE_URL", "")
    confirm_url = f"{base}/newsletter/confirm/{sub.confirm_token}"
    html = render_template("emails/newsletter_confirm.html", confirm_url=confirm_url, lang=sub.lang)
    subject = (
        "Confirm your subscription — Spirit-Filled Proclamation"
        if sub.lang == "en"
        else "உங்கள் சந்தாவை உறுதிப்படுத்துங்கள்"
    )
    msg = Message(subject=subject, recipients=[sub.email], html=html)
    try:
        return send_message(msg)
    except Exception:
        current_app.logger.warning("Confirmation email failed", exc_info=True)
        return False
