import requests
from flask import current_app, request


VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def is_human(token: str) -> bool:
    """Verify Cloudflare Turnstile token. If no secret configured, allow (dev)."""
    secret = current_app.config.get("TURNSTILE_SECRET")
    if not secret:
        return True
    if not token:
        return False
    try:
        resp = requests.post(
            VERIFY_URL,
            data={
                "secret": secret,
                "response": token,
                "remoteip": request.remote_addr or "",
            },
            timeout=5,
        )
        data = resp.json()
        return bool(data.get("success"))
    except Exception:
        current_app.logger.warning("Turnstile verify failed", exc_info=True)
        return False


def passes_antispam(form) -> bool:
    """Honeypot + Turnstile combined check."""
    if getattr(form, "website", None) and form.website.data:
        return False
    token = getattr(form, "cf_turnstile_response", None)
    return is_human(token.data if token else "")
