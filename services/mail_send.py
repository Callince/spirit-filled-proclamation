"""Unified mail-send entry point.

Order of preference:
  1. Gmail OAuth API  — used when /admin/mail/oauth/start was completed
  2. Flask-Mail SMTP  — fallback (app password or local SMTP)

Existing code that uses `from extensions import mail; mail.send(msg)` keeps
working unchanged. Code that wants the smart fallback calls
`from services.mail_send import send_message` instead.
"""
from __future__ import annotations

from flask import current_app
from flask_mail import Message


def send_message(msg: Message) -> bool:
    """Send a flask_mail.Message, preferring Gmail OAuth API when connected.
    Returns True on success, False on failure (logged)."""
    # Try Gmail API first
    try:
        from services.gmail_oauth import is_connected, send_flask_message
        if is_connected():
            if send_flask_message(msg):
                return True
            current_app.logger.warning(
                "Gmail OAuth send failed; falling back to SMTP for: %s", msg.subject
            )
    except Exception:
        current_app.logger.warning("Gmail OAuth path errored, falling back to SMTP", exc_info=True)

    # Fall back to Flask-Mail SMTP
    try:
        from extensions import mail
        mail.send(msg)
        return True
    except Exception:
        current_app.logger.exception("All mail send paths failed for: %s", msg.subject)
        return False


def send(
    *,
    to,
    subject: str,
    body_text: str = "",
    body_html: str | None = None,
    sender: str | None = None,
    cc=None,
    bcc=None,
    reply_to: str | None = None,
) -> bool:
    """Convenience helper that builds the Message + sends in one call."""
    if isinstance(to, str):
        to = [to]
    if isinstance(cc, str):
        cc = [cc]
    if isinstance(bcc, str):
        bcc = [bcc]
    msg = Message(
        subject=subject,
        recipients=to,
        body=body_text,
        html=body_html,
        sender=sender,
        cc=cc,
        bcc=bcc,
        reply_to=reply_to,
    )
    return send_message(msg)
