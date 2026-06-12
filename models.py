from datetime import datetime, date as date_cls
from secrets import token_urlsafe

from flask_login import UserMixin
from sqlalchemy import event, UniqueConstraint, Index
from sqlalchemy.orm import validates
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db, login_manager


SLOTS = ("morning", "midday", "night")
ROLES = ("owner", "helper")
REQUEST_STATUS = ("new", "read", "prayed")
TESTIMONY_STATUS = ("pending", "approved", "rejected")


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(16), nullable=False, default="helper")
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def set_password(self, raw):
        self.password_hash = generate_password_hash(raw)

    def check_password(self, raw):
        return check_password_hash(self.password_hash, raw)

    @property
    def is_owner(self):
        return self.role == "owner"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


class DailyPrayer(db.Model):
    __tablename__ = "daily_prayers"
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, index=True)
    slot = db.Column(db.String(16), nullable=False)
    title_en = db.Column(db.String(255), nullable=False)
    title_ta = db.Column(db.String(255))
    body_en = db.Column(db.Text, nullable=False)
    body_ta = db.Column(db.Text)
    audio_filename = db.Column(db.String(255))
    youtube_url = db.Column(db.String(500))
    scripture_ref = db.Column(db.String(120))
    slug = db.Column(db.String(255), unique=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    __table_args__ = (UniqueConstraint("date", "slot", name="uq_prayer_date_slot"),)

    @validates("slot")
    def _v_slot(self, key, value):
        if value not in SLOTS:
            raise ValueError(f"slot must be one of {SLOTS}")
        return value

    def title_for(self, lang):
        return self.title_ta if lang == "ta" and self.title_ta else self.title_en

    def body_for(self, lang):
        return self.body_ta if lang == "ta" and self.body_ta else self.body_en

    def ensure_slug(self):
        if not self.slug:
            self.slug = f"{self.date.isoformat()}-{self.slot}"


class Sermon(db.Model):
    __tablename__ = "sermons"
    id = db.Column(db.Integer, primary_key=True)
    title_en = db.Column(db.String(255), nullable=False)
    title_ta = db.Column(db.String(255))
    youtube_url = db.Column(db.String(500), nullable=False)
    thumbnail_url = db.Column(db.String(500))
    description_en = db.Column(db.Text)
    description_ta = db.Column(db.Text)
    published_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # YouTube classification
    is_short = db.Column(db.Boolean, default=False, nullable=False, index=True)
    is_sermon = db.Column(db.Boolean, default=False, nullable=False, index=True)
    duration_seconds = db.Column(db.Integer, default=0, nullable=False)

    @property
    def category(self):
        """Mutually-exclusive bucket for tabs/badges."""
        if self.is_short:
            return "short"
        if self.is_sermon:
            return "sermon"
        return "video"

    @property
    def video_id(self):
        import re
        m = re.search(r"(?:v=|youtu\.be/|/shorts/|/embed/)([\w-]{11})", self.youtube_url or "")
        return m.group(1) if m else ""

    @property
    def duration_label(self):
        s = self.duration_seconds or 0
        if s <= 0:
            return ""
        h, rem = divmod(s, 3600)
        m, sec = divmod(rem, 60)
        return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"

    def title_for(self, lang):
        return self.title_ta if lang == "ta" and self.title_ta else self.title_en

    def description_for(self, lang):
        return (
            self.description_ta if lang == "ta" and self.description_ta else self.description_en
        )


class PrayerRequest(db.Model):
    __tablename__ = "prayer_requests"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255))
    phone = db.Column(db.String(40))
    intention = db.Column(db.Text, nullable=False)
    is_public = db.Column(db.Boolean, default=False, nullable=False)
    status = db.Column(db.String(16), default="new", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class Testimony(db.Model):
    __tablename__ = "testimonies"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    location = db.Column(db.String(120))
    body_en = db.Column(db.Text, nullable=False)
    body_ta = db.Column(db.Text)
    status = db.Column(db.String(16), default="pending", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    approved_at = db.Column(db.DateTime)

    def body_for(self, lang):
        return self.body_ta if lang == "ta" and self.body_ta else self.body_en


class Event(db.Model):
    __tablename__ = "events"
    id = db.Column(db.Integer, primary_key=True)
    title_en = db.Column(db.String(255), nullable=False)
    title_ta = db.Column(db.String(255))
    starts_at = db.Column(db.DateTime, nullable=False, index=True)
    ends_at = db.Column(db.DateTime)
    location = db.Column(db.String(255))
    description_en = db.Column(db.Text)
    description_ta = db.Column(db.Text)
    link = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def title_for(self, lang):
        return self.title_ta if lang == "ta" and self.title_ta else self.title_en

    def description_for(self, lang):
        return (
            self.description_ta if lang == "ta" and self.description_ta else self.description_en
        )


class ContactMessage(db.Model):
    __tablename__ = "contact_messages"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    subject = db.Column(db.String(255))
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class NewsletterSubscriber(db.Model):
    __tablename__ = "newsletter_subscribers"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    lang = db.Column(db.String(8), default="en", nullable=False)
    confirmed = db.Column(db.Boolean, default=False, nullable=False)
    confirm_token = db.Column(db.String(64), default=lambda: token_urlsafe(32), nullable=False)
    unsubscribed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class PushSubscription(db.Model):
    __tablename__ = "push_subscriptions"
    id = db.Column(db.Integer, primary_key=True)
    endpoint = db.Column(db.String(500), unique=True, nullable=False, index=True)
    p256dh = db.Column(db.String(255), nullable=False)
    auth = db.Column(db.String(255), nullable=False)
    lang = db.Column(db.String(8), default="en", nullable=False)
    last_seen = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class SiteSetting(db.Model):
    __tablename__ = "site_settings"
    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.Text)

    @classmethod
    def get(cls, key, default=""):
        row = db.session.get(cls, key)
        return row.value if row and row.value is not None else default

    @classmethod
    def set(cls, key, value):
        row = db.session.get(cls, key)
        if row is None:
            row = cls(key=key, value=value)
            db.session.add(row)
        else:
            row.value = value
        return row


class ReadingsCache(db.Model):
    __tablename__ = "readings_cache"
    date = db.Column(db.Date, primary_key=True)
    payload = db.Column(db.Text, nullable=False)
    fetched_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class SaintCache(db.Model):
    """Per-day cache of liturgical-calendar/saint payload from the
    catholic-readings-api (Wikipedia-sourced descriptions + images)."""
    __tablename__ = "saint_cache"
    date = db.Column(db.Date, primary_key=True)
    payload = db.Column(db.Text, nullable=False)
    fetched_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # Full enriched saint_for() result (bio + Tamil translation + image).
    # DB-backed so serverless instances (ephemeral /tmp) share the cache and
    # only ONE instance ever pays the slow fetch+translate per day.
    enriched = db.Column(db.Text)


class TamilReading(db.Model):
    """Per-day Tamil Mass readings auto-fetched from a Catholic source
    (catholicgallery.org / திருவிவிலியம்), with admin override support."""
    __tablename__ = "tamil_readings"
    date = db.Column(db.Date, primary_key=True)
    day_label = db.Column(db.String(255))   # e.g. "மே 9, 2026"
    season_label = db.Column(db.String(255))  # e.g. "பாஸ்கா 5ஆம் வாரம் – சனி"
    first_reading = db.Column(db.Text)
    psalm = db.Column(db.Text)
    second_reading = db.Column(db.Text)
    gospel_acclamation = db.Column(db.Text)
    gospel = db.Column(db.Text)
    source_label = db.Column(
        db.String(120),
        default="திருவிவிலியம் (Catholic Tamil Bible)",
    )
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


class BackupLog(db.Model):
    __tablename__ = "backup_logs"
    id = db.Column(db.Integer, primary_key=True)
    started_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    finished_at = db.Column(db.DateTime)
    success = db.Column(db.Boolean, default=False, nullable=False)
    destination = db.Column(db.String(255))
    bytes_uploaded = db.Column(db.Integer, default=0)
    error = db.Column(db.Text)


class OAuthToken(db.Model):
    """Stores OAuth2 tokens for outbound mail (Gmail API).

    There's only one row at a time per provider — the priest's account
    used to send newsletters/notifications. The refresh_token is long-lived;
    the access_token is short-lived and auto-refreshed before each send.
    """
    __tablename__ = "oauth_tokens"
    provider = db.Column(db.String(32), primary_key=True)   # 'gmail'
    email = db.Column(db.String(255), nullable=False)
    access_token = db.Column(db.Text, nullable=False)
    refresh_token = db.Column(db.Text, nullable=False)
    token_uri = db.Column(db.String(255), default="https://oauth2.googleapis.com/token")
    client_id = db.Column(db.Text, nullable=False)
    client_secret = db.Column(db.Text, nullable=False)
    scopes = db.Column(db.Text, default="https://www.googleapis.com/auth/gmail.send")
    expires_at = db.Column(db.DateTime)  # UTC
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


@event.listens_for(DailyPrayer, "before_insert")
@event.listens_for(DailyPrayer, "before_update")
def _prayer_slug(mapper, connection, target):
    target.ensure_slug()


DEFAULT_SETTINGS = {
    "site_title": "Spirit-Filled Proclamation",
    "site_tagline_en": "Daily prayer, Spirit-led — morning, midday, night.",
    "site_tagline_ta": "ஆவியால் நிரப்பப்பட்ட ஜெபம் — காலை, மதியம், இரவு.",
    "priest_name": "Fr. Spirit-Filled Proclamation",
    "priest_bio_en": "A Catholic priest devoted to spreading the Gospel through daily prayer and proclamation.",
    "priest_bio_ta": "தினசரி ஜெபம் மற்றும் பிரசங்கம் மூலம் நற்செய்தியைப் பரப்புவதில் ஈடுபட்டுள்ள கத்தோலிக்க அருட்தந்தை.",
    "whatsapp_number": "",
    "whatsapp_invite_link": "",
    "instagram_handle": "",
    "instagram_url": "",
    "youtube_url": "",
    "facebook_url": "",
    "upi_id": "",
    "bank_details_en": "",
    "bank_details_ta": "",
    "morning_time": "06:00",
    "midday_time": "12:00",
    "night_time": "21:00",
    "contact_email": "",
    "contact_phone": "",
    "address_en": "",
    "address_ta": "",
}
