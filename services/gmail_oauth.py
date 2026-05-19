"""Gmail OAuth 2.0 + Gmail API mail sender.

Replaces SMTP-with-app-password. The flow:

  1. Admin clicks "Connect Gmail" in /admin → /admin/mail/oauth/start
  2. We redirect to Google's consent screen with offline access + send scope
  3. Google redirects back to /admin/mail/oauth/callback?code=...
  4. We exchange the code for an access_token + (long-lived) refresh_token
  5. Both are persisted in the oauth_tokens table
  6. Every outbound mail re-uses the refresh_token to mint a fresh access_token

The Google libs handle token refresh transparently — we just call
`Credentials.refresh(Request())` whenever expiry is near.

Required env vars:
    GOOGLE_CLIENT_ID
    GOOGLE_CLIENT_SECRET

Required scope:
    https://www.googleapis.com/auth/gmail.send
"""
from __future__ import annotations

import base64
import secrets
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

from flask import current_app, session
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from extensions import db
from models import OAuthToken


PROVIDER = "gmail"
SCOPES = ["https://www.googleapis.com/auth/gmail.send", "openid", "email"]
DISCOVERY_URL = "https://www.googleapis.com/discovery/v1/apis/gmail/v1/rest"


# -------------------------------------------------------------- OAuth flow
def _client_config():
    """Build the in-memory client config dict that google_auth_oauthlib accepts."""
    cid = current_app.config.get("GOOGLE_CLIENT_ID", "").strip()
    cs  = current_app.config.get("GOOGLE_CLIENT_SECRET", "").strip()
    if not (cid and cs):
        raise RuntimeError(
            "GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET are not configured. "
            "Set them in .env (see Google Cloud Console)."
        )
    return {
        "web": {
            "client_id": cid,
            "client_secret": cs,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
        }
    }


def build_authorization_url(redirect_uri: str) -> tuple[str, str]:
    """Start the OAuth flow. Returns (auth_url, state_token).

    The state token is also stashed in the Flask session and verified on
    callback to prevent CSRF.
    """
    flow = Flow.from_client_config(_client_config(), scopes=SCOPES, redirect_uri=redirect_uri)
    state = secrets.token_urlsafe(32)
    auth_url, _ = flow.authorization_url(
        access_type="offline",     # ← critical: gets us the refresh_token
        include_granted_scopes="true",
        prompt="consent",          # ← force a refresh_token even if user previously consented
        state=state,
    )
    # google-auth-oauthlib uses PKCE: a code_verifier is generated during
    # authorization_url() and MUST be replayed at fetch_token() time. Since the
    # callback runs in a separate request with a fresh Flow object, persist the
    # verifier (and state) in the signed session cookie.
    session["gmail_oauth_state"] = state
    session["gmail_oauth_verifier"] = flow.code_verifier
    return auth_url, state


def handle_callback(authorization_response_url: str, redirect_uri: str, expected_state: str | None = None) -> dict:
    """Exchange the authorization code for tokens and persist them.

    Returns the saved row's dict-ish view: {email, has_refresh_token}.
    Raises on state-mismatch or token-exchange failure.
    """
    if expected_state is None:
        expected_state = session.pop("gmail_oauth_state", None)
    code_verifier = session.pop("gmail_oauth_verifier", None)

    flow = Flow.from_client_config(_client_config(), scopes=SCOPES, redirect_uri=redirect_uri, state=expected_state)
    # Replay the PKCE verifier captured during build_authorization_url()
    flow.code_verifier = code_verifier
    flow.fetch_token(authorization_response=authorization_response_url)
    creds: Credentials = flow.credentials

    if not creds.refresh_token:
        # This happens if the user has previously authorised this app and Google
        # silently re-uses the consent. We force prompt=consent on every flow,
        # but if it still happens, the user must revoke at myaccount.google.com.
        raise RuntimeError(
            "Google did not return a refresh_token. Revoke this app at "
            "https://myaccount.google.com/permissions and retry the connect."
        )

    # Probe Gmail userinfo to record which account this is
    email_addr = _lookup_email(creds)

    row = db.session.get(OAuthToken, PROVIDER)
    if row is None:
        row = OAuthToken(provider=PROVIDER)
    row.email = email_addr or ""
    row.access_token = creds.token or ""
    row.refresh_token = creds.refresh_token
    row.token_uri = creds.token_uri or "https://oauth2.googleapis.com/token"
    row.client_id = creds.client_id or current_app.config["GOOGLE_CLIENT_ID"]
    row.client_secret = creds.client_secret or current_app.config["GOOGLE_CLIENT_SECRET"]
    row.scopes = " ".join(creds.scopes or SCOPES)
    row.expires_at = creds.expiry  # already UTC
    db.session.add(row)
    db.session.commit()

    return {"email": row.email, "has_refresh_token": True}


def _lookup_email(creds: Credentials) -> str:
    """Resolve the authorised account's email address.

    The `gmail.send` scope is send-only and cannot call Gmail's getProfile().
    Instead we use the OpenID userinfo endpoint, which the `openid`+`email`
    scopes (also requested) do grant.
    """
    # 1. Prefer the id_token claims if present (no extra HTTP call)
    id_tok = getattr(creds, "id_token", None)
    if id_tok:
        try:
            import jwt  # PyJWT ships transitively; fall back below if missing
            claims = jwt.decode(id_tok, options={"verify_signature": False})
            if claims.get("email"):
                return claims["email"]
        except Exception:
            pass

    # 2. OpenID / OAuth2 userinfo endpoint
    try:
        import requests
        r = requests.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=10,
        )
        if r.status_code == 200:
            return r.json().get("email", "")
    except Exception:
        current_app.logger.warning("OpenID userinfo lookup failed", exc_info=True)
    return ""


# --------------------------------------------------------- Credentials cache
def get_credentials() -> Optional[Credentials]:
    """Return live Credentials with a fresh access_token, or None if no row.

    Refreshes the token if it's within 60 s of expiry and persists the new one.
    """
    row = db.session.get(OAuthToken, PROVIDER)
    if not row:
        return None

    creds = Credentials(
        token=row.access_token,
        refresh_token=row.refresh_token,
        token_uri=row.token_uri,
        client_id=row.client_id,
        client_secret=row.client_secret,
        scopes=row.scopes.split() if row.scopes else SCOPES,
    )
    # Force a refresh if expired or near-expired
    needs_refresh = True
    if row.expires_at:
        needs_refresh = row.expires_at - datetime.utcnow() < timedelta(seconds=60)

    if needs_refresh:
        try:
            creds.refresh(GoogleAuthRequest())
            row.access_token = creds.token or row.access_token
            row.expires_at = creds.expiry
            db.session.commit()
        except Exception:
            current_app.logger.warning("Gmail token refresh failed", exc_info=True)
            return None
    return creds


def is_connected() -> bool:
    return db.session.get(OAuthToken, PROVIDER) is not None


def connected_email() -> str:
    row = db.session.get(OAuthToken, PROVIDER)
    return row.email if row else ""


def disconnect() -> None:
    """Forget the stored tokens. Does NOT revoke them on Google's side."""
    row = db.session.get(OAuthToken, PROVIDER)
    if row:
        db.session.delete(row)
        db.session.commit()


# ------------------------------------------------------------- Mail sending
def send_mail(
    to: str | list[str],
    subject: str,
    body_text: str,
    body_html: str | None = None,
    sender: str | None = None,
    cc: str | list[str] | None = None,
    bcc: str | list[str] | None = None,
    reply_to: str | None = None,
) -> bool:
    """Send a mail via the Gmail API. Returns True on success.

    Falls back gracefully (returns False) if OAuth isn't connected — callers
    should then attempt their SMTP path or surface an error.
    """
    creds = get_credentials()
    if not creds:
        return False

    # Build a proper MIME message
    if body_html:
        msg = MIMEMultipart("alternative")
        msg.attach(MIMEText(body_text or "", "plain", "utf-8"))
        msg.attach(MIMEText(body_html, "html", "utf-8"))
    else:
        msg = MIMEText(body_text or "", "plain", "utf-8")

    if isinstance(to, list):
        to = ", ".join(to)
    if isinstance(cc, list):
        cc = ", ".join(cc)
    if isinstance(bcc, list):
        bcc = ", ".join(bcc)

    msg["To"] = to
    msg["Subject"] = subject
    msg["From"] = sender or current_app.config.get("MAIL_DEFAULT_SENDER", connected_email())
    if cc:
        msg["Cc"] = cc
    if bcc:
        msg["Bcc"] = bcc
    if reply_to:
        msg["Reply-To"] = reply_to

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

    try:
        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        service.users().messages().send(userId="me", body={"raw": raw}).execute()
        return True
    except HttpError as e:
        current_app.logger.error("Gmail API send failed: %s", e, exc_info=True)
        return False
    except Exception:
        current_app.logger.error("Gmail API send unexpected error", exc_info=True)
        return False


# --------------------------------------------- Convenience: send a Flask-Mail Message
def send_flask_message(msg) -> bool:
    """Drop-in replacement that accepts a flask_mail.Message instance.

    Lets existing code (`mail.send(message)`) be swapped to `send_flask_message(message)`
    without rewriting the message construction.
    """
    recipients = msg.recipients or []
    return send_mail(
        to=recipients,
        subject=msg.subject or "",
        body_text=msg.body or "",
        body_html=msg.html,
        sender=msg.sender,
        cc=msg.cc,
        bcc=msg.bcc,
        reply_to=msg.reply_to,
    )
