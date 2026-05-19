import os
from datetime import date, datetime
from functools import wraps
from uuid import uuid4

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    current_app,
)
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.utils import secure_filename

from extensions import db, limiter
from models import (
    User,
    DailyPrayer,
    Sermon,
    Event,
    Testimony,
    PrayerRequest,
    ContactMessage,
    NewsletterSubscriber,
    PushSubscription,
    SiteSetting,
    BackupLog,
    TamilReading,
    DEFAULT_SETTINGS,
)
from forms import (
    LoginForm,
    PrayerForm,
    SermonForm,
    EventForm,
    UserInviteForm,
    SettingsForm,
    TamilReadingForm,
)
from services.newsletter import send_for_prayer


bp = Blueprint("admin", __name__)


def owner_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_owner:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.strip().lower()).first()
        if user and user.is_active and user.check_password(form.password.data):
            login_user(user, remember=form.remember.data)
            return redirect(request.args.get("next") or url_for("admin.dashboard"))
        flash("Invalid credentials.", "error")
    return render_template("admin/login.html", form=form)


@bp.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("public.index"))


@bp.route("/")
@login_required
def dashboard():
    today = date.today()
    today_status = {
        slot: DailyPrayer.query.filter_by(date=today, slot=slot).first()
        for slot in ("morning", "midday", "night")
    }
    counts = {
        "new_requests": PrayerRequest.query.filter_by(status="new").count(),
        "unread_messages": ContactMessage.query.filter_by(is_read=False).count(),
        "pending_testimonies": Testimony.query.filter_by(status="pending").count(),
        "subscribers": NewsletterSubscriber.query.filter_by(confirmed=True)
        .filter(NewsletterSubscriber.unsubscribed_at.is_(None))
        .count(),
        "push": PushSubscription.query.count(),
    }
    last_backup = BackupLog.query.order_by(BackupLog.id.desc()).first()
    return render_template(
        "admin/dashboard.html",
        today_status=today_status,
        counts=counts,
        last_backup=last_backup,
    )


# --- Daily Prayers ---

@bp.route("/prayers/new", methods=["GET", "POST"])
@bp.route("/prayers/<int:prayer_id>/edit", methods=["GET", "POST"])
@login_required
def prayer_edit(prayer_id=None):
    prayer = db.session.get(DailyPrayer, prayer_id) if prayer_id else None
    if prayer_id and not prayer:
        abort(404)

    form = PrayerForm(obj=prayer)
    if not prayer and request.method == "GET":
        # prefill from query string
        slot = request.args.get("slot", "morning")
        if slot in ("morning", "midday", "night"):
            form.slot.data = slot
        if not form.date.data:
            form.date.data = date.today()

    if form.validate_on_submit():
        if prayer is None:
            existing = DailyPrayer.query.filter_by(
                date=form.date.data, slot=form.slot.data
            ).first()
            if existing:
                flash("A prayer for that slot/date already exists; editing it.", "info")
                return redirect(url_for("admin.prayer_edit", prayer_id=existing.id))
            prayer = DailyPrayer(date=form.date.data, slot=form.slot.data)
            db.session.add(prayer)

        prayer.date = form.date.data
        prayer.slot = form.slot.data
        prayer.title_en = form.title_en.data.strip()
        prayer.title_ta = form.title_ta.data.strip() if form.title_ta.data else None
        prayer.scripture_ref = form.scripture_ref.data.strip() if form.scripture_ref.data else None
        prayer.body_en = form.body_en.data.strip()
        prayer.body_ta = form.body_ta.data.strip() if form.body_ta.data else None
        prayer.youtube_url = form.youtube_url.data.strip() if form.youtube_url.data else None

        if form.audio.data:
            f = form.audio.data
            ext = os.path.splitext(secure_filename(f.filename))[1].lower()
            if ext in (".mp3", ".m4a", ".wav"):
                fname = f"{prayer.date.isoformat()}-{prayer.slot}-{uuid4().hex[:6]}{ext}"
                fpath = os.path.join(current_app.config["UPLOAD_FOLDER"], fname)
                f.save(fpath)
                prayer.audio_filename = fname

        db.session.commit()

        try:
            send_for_prayer(prayer)
        except Exception:
            current_app.logger.warning("Newsletter send failed", exc_info=True)

        flash("Prayer saved. Newsletter dispatched.", "success")
        return redirect(url_for("admin.dashboard"))

    return render_template("admin/prayer_form.html", form=form, prayer=prayer)


@bp.route("/prayers/<int:prayer_id>/delete", methods=["POST"])
@login_required
def prayer_delete(prayer_id):
    prayer = db.session.get(DailyPrayer, prayer_id) or abort(404)
    db.session.delete(prayer)
    db.session.commit()
    flash("Prayer deleted.", "info")
    return redirect(url_for("admin.dashboard"))


# --- Sermons ---

@bp.route("/sermons")
@login_required
def sermons_list():
    f = request.args.get("filter", "all")
    q = Sermon.query
    if f == "sermon":
        q = q.filter(Sermon.is_sermon.is_(True), Sermon.is_short.is_(False))
    elif f == "video":
        q = q.filter(Sermon.is_sermon.is_(False), Sermon.is_short.is_(False))
    elif f == "short":
        q = q.filter(Sermon.is_short.is_(True))
    items = q.order_by(Sermon.published_at.desc()).all()
    counts = {
        "all": Sermon.query.count(),
        "sermon": Sermon.query.filter(Sermon.is_sermon.is_(True), Sermon.is_short.is_(False)).count(),
        "video": Sermon.query.filter(Sermon.is_sermon.is_(False), Sermon.is_short.is_(False)).count(),
        "short": Sermon.query.filter(Sermon.is_short.is_(True)).count(),
    }

    # "Last synced X ago" status for the daily auto-import
    last_sync_human = None
    last_sync_summary = SiteSetting.get("youtube_last_sync_summary", "")
    iso = SiteSetting.get("youtube_last_sync", "")
    if iso:
        try:
            ts = datetime.fromisoformat(iso)
            delta = datetime.utcnow() - ts
            secs = int(delta.total_seconds())
            if secs < 60:
                last_sync_human = "just now"
            elif secs < 3600:
                last_sync_human = f"{secs // 60} min ago"
            elif secs < 86400:
                h = secs // 3600
                last_sync_human = f"{h} hour{'s' if h != 1 else ''} ago"
            else:
                d = secs // 86400
                last_sync_human = f"{d} day{'s' if d != 1 else ''} ago"
        except Exception:
            last_sync_human = None

    return render_template(
        "admin/sermons_list.html",
        items=items, filter=f, counts=counts,
        last_sync_human=last_sync_human,
        last_sync_summary=last_sync_summary,
    )


@bp.route("/sermons/new", methods=["GET", "POST"])
@bp.route("/sermons/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def sermon_edit(item_id=None):
    item = db.session.get(Sermon, item_id) if item_id else None
    if item_id and not item:
        abort(404)
    form = SermonForm(obj=item)
    if form.validate_on_submit():
        if item is None:
            item = Sermon()
            db.session.add(item)
        item.title_en = form.title_en.data.strip()
        item.title_ta = form.title_ta.data.strip() if form.title_ta.data else None
        item.youtube_url = form.youtube_url.data.strip()
        item.description_en = form.description_en.data
        item.description_ta = form.description_ta.data
        item.published_at = form.published_at.data or datetime.utcnow()
        item.is_sermon = bool(form.is_sermon.data)
        from app import app as flask_app
        with flask_app.app_context():
            vid = flask_app.jinja_env.filters["youtube_id"](item.youtube_url)
            if vid:
                item.thumbnail_url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        db.session.commit()
        flash("Sermon saved.", "success")
        return redirect(url_for("admin.sermons_list"))
    return render_template("admin/sermon_form.html", form=form, item=item)


@bp.route("/sermons/<int:item_id>/delete", methods=["POST"])
@login_required
def sermon_delete(item_id):
    item = db.session.get(Sermon, item_id) or abort(404)
    db.session.delete(item)
    db.session.commit()
    flash("Sermon deleted.", "info")
    return redirect(url_for("admin.sermons_list"))


@bp.route("/sermons/import-all", methods=["POST"])
@login_required
def sermons_import_all():
    """Pull EVERY video from the YouTube channel + auto-classify.
    Existing manual sermon-curation is preserved."""
    from services.youtube import import_all_videos
    try:
        res = import_all_videos(auto_classify=True)
        flash(
            f"Channel import done: +{res['added']} new, {res['updated']} updated. "
            f"Now {res['total']} total — {res['sermons']} sermons, "
            f"{res['videos']} videos, {res['shorts']} shorts.",
            "success",
        )
    except Exception as e:
        current_app.logger.exception("Full YouTube import failed")
        flash(f"Import failed: {e}", "error")
    return redirect(url_for("admin.sermons_list"))


@bp.route("/sermons/<int:item_id>/toggle-sermon", methods=["POST"])
@login_required
def sermon_toggle(item_id):
    """Quick flip of the is_sermon flag — fast curation from the list view."""
    item = db.session.get(Sermon, item_id) or abort(404)
    item.is_sermon = not item.is_sermon
    db.session.commit()
    flash(
        f"\"{item.title_en[:40]}\" marked as "
        f"{'Sermon' if item.is_sermon else ('Short' if item.is_short else 'Video')}.",
        "success",
    )
    # Preserve the list filter the user was on
    return redirect(request.referrer or url_for("admin.sermons_list"))


# --- Events ---

@bp.route("/events")
@login_required
def events_list():
    items = Event.query.order_by(Event.starts_at.desc()).all()
    return render_template("admin/events_list.html", items=items)


@bp.route("/events/new", methods=["GET", "POST"])
@bp.route("/events/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def event_edit(item_id=None):
    item = db.session.get(Event, item_id) if item_id else None
    if item_id and not item:
        abort(404)
    form = EventForm(obj=item)
    if form.validate_on_submit():
        if item is None:
            item = Event()
            db.session.add(item)
        for field in (
            "title_en",
            "title_ta",
            "starts_at",
            "ends_at",
            "location",
            "description_en",
            "description_ta",
            "link",
        ):
            setattr(item, field, getattr(form, field).data)
        db.session.commit()
        flash("Event saved.", "success")
        return redirect(url_for("admin.events_list"))
    return render_template("admin/event_form.html", form=form, item=item)


@bp.route("/events/<int:item_id>/delete", methods=["POST"])
@login_required
def event_delete(item_id):
    item = db.session.get(Event, item_id) or abort(404)
    db.session.delete(item)
    db.session.commit()
    flash("Event deleted.", "info")
    return redirect(url_for("admin.events_list"))


# --- Testimonies moderation ---

@bp.route("/testimonies")
@login_required
def testimonies_list():
    items = Testimony.query.order_by(Testimony.created_at.desc()).all()
    return render_template("admin/testimony_moderation.html", items=items)


@bp.route("/testimonies/<int:item_id>/<action>", methods=["POST"])
@login_required
def testimony_action(item_id, action):
    item = db.session.get(Testimony, item_id) or abort(404)
    if action == "approve":
        item.status = "approved"
        item.approved_at = datetime.utcnow()
    elif action == "reject":
        item.status = "rejected"
    elif action == "delete":
        db.session.delete(item)
    else:
        abort(400)
    db.session.commit()
    flash(f"Testimony {action}d.", "info")
    return redirect(url_for("admin.testimonies_list"))


# --- Prayer Requests / Messages inboxes ---

@bp.route("/requests")
@login_required
def requests_inbox():
    items = PrayerRequest.query.order_by(PrayerRequest.created_at.desc()).all()
    return render_template("admin/requests_inbox.html", items=items)


@bp.route("/requests/<int:item_id>/<action>", methods=["POST"])
@login_required
def request_action(item_id, action):
    item = db.session.get(PrayerRequest, item_id) or abort(404)
    if action in ("read", "prayed", "new"):
        item.status = action
    elif action == "delete":
        db.session.delete(item)
    db.session.commit()
    return redirect(url_for("admin.requests_inbox"))


@bp.route("/messages")
@login_required
def messages_inbox():
    items = ContactMessage.query.order_by(ContactMessage.created_at.desc()).all()
    return render_template("admin/messages_inbox.html", items=items)


@bp.route("/messages/<int:item_id>/<action>", methods=["POST"])
@login_required
def message_action(item_id, action):
    item = db.session.get(ContactMessage, item_id) or abort(404)
    if action == "read":
        item.is_read = True
    elif action == "delete":
        db.session.delete(item)
    db.session.commit()
    return redirect(url_for("admin.messages_inbox"))


# --- Users (owner only) ---

@bp.route("/users", methods=["GET", "POST"])
@owner_required
def users():
    form = UserInviteForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if User.query.filter_by(email=email).first():
            flash("User already exists.", "error")
        else:
            u = User(email=email, name=form.name.data.strip(), role=form.role.data)
            u.set_password(form.password.data)
            db.session.add(u)
            db.session.commit()
            flash(f"User {email} created.", "success")
            return redirect(url_for("admin.users"))
    items = User.query.order_by(User.created_at.desc()).all()
    return render_template("admin/users.html", form=form, items=items)


@bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@owner_required
def user_toggle(user_id):
    u = db.session.get(User, user_id) or abort(404)
    if u.id == current_user.id:
        flash("You cannot deactivate yourself.", "error")
    else:
        u.is_active = not u.is_active
        db.session.commit()
    return redirect(url_for("admin.users"))


# --- Tamil Mass Readings (per-day, manual entry from Catholic Tamil Bible) ---

@bp.route("/tamil-readings", methods=["GET", "POST"])
@bp.route("/tamil-readings/<date_str>", methods=["GET", "POST"])
@login_required
def tamil_readings(date_str=None):
    if date_str:
        try:
            d = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            abort(404)
    else:
        d = date.today()

    row = db.session.get(TamilReading, d)
    form = TamilReadingForm(obj=row)
    if not row and request.method == "GET":
        form.date.data = d

    if form.validate_on_submit():
        target_date = form.date.data
        row = db.session.get(TamilReading, target_date)
        if row is None:
            row = TamilReading(date=target_date)
            db.session.add(row)
        for field in (
            "first_reading",
            "psalm",
            "second_reading",
            "gospel_acclamation",
            "gospel",
            "source_label",
        ):
            setattr(row, field, getattr(form, field).data or None)
        db.session.commit()
        flash(f"Tamil readings for {target_date.isoformat()} saved.", "success")
        return redirect(url_for("admin.tamil_readings", date_str=target_date.isoformat()))

    recent = (
        TamilReading.query.order_by(TamilReading.date.desc()).limit(14).all()
    )
    return render_template(
        "admin/tamil_readings.html", form=form, target_date=d, recent=recent
    )


# --- Settings ---

@bp.route("/settings", methods=["GET", "POST"])
@owner_required
def settings():
    form = SettingsForm()
    if request.method == "POST" and form.validate_on_submit():
        for key in DEFAULT_SETTINGS.keys():
            if key in request.form:
                SiteSetting.set(key, request.form.get(key, "").strip())
        db.session.commit()
        flash("Settings saved.", "success")
        return redirect(url_for("admin.settings"))

    rows = {row.key: row.value or "" for row in SiteSetting.query.all()}
    for key, default in DEFAULT_SETTINGS.items():
        rows.setdefault(key, default)

    # Gmail OAuth status — drives the "Connect Gmail" card in the settings page
    from services.gmail_oauth import is_connected as _gm_connected, connected_email as _gm_email
    return render_template(
        "admin/settings.html",
        form=form,
        rows=rows,
        keys=list(DEFAULT_SETTINGS.keys()),
        gmail_connected=_gm_connected(),
        gmail_email=_gm_email(),
        google_client_configured=bool(
            current_app.config.get("GOOGLE_CLIENT_ID")
            and current_app.config.get("GOOGLE_CLIENT_SECRET")
        ),
    )


# ============================================================
#  Gmail OAuth — connect the priest's Google account for mail
# ============================================================
@bp.route("/mail/oauth/start")
@login_required
def mail_oauth_start():
    """Owner-only: kick off the Google OAuth consent flow."""
    if current_user.role != "owner":
        abort(403)

    from services.gmail_oauth import build_authorization_url
    redirect_uri = url_for("admin.mail_oauth_callback", _external=True)
    try:
        auth_url, _state = build_authorization_url(redirect_uri)
    except RuntimeError as e:
        flash(str(e), "error")
        return redirect(url_for("admin.settings"))
    return redirect(auth_url)


@bp.route("/mail/oauth/callback")
@login_required
def mail_oauth_callback():
    """Google redirects here with ?code=... after the user consents."""
    if current_user.role != "owner":
        abort(403)

    if "error" in request.args:
        flash(f"Gmail connection cancelled: {request.args.get('error')}", "error")
        return redirect(url_for("admin.settings"))

    from services.gmail_oauth import handle_callback
    redirect_uri = url_for("admin.mail_oauth_callback", _external=True)
    try:
        result = handle_callback(request.url, redirect_uri)
        flash(f"Gmail connected as {result['email']}.", "success")
    except Exception as e:
        current_app.logger.exception("Gmail OAuth callback failed")
        flash(f"Gmail connection failed: {e}", "error")
    return redirect(url_for("admin.settings"))


@bp.route("/mail/oauth/disconnect", methods=["POST"])
@login_required
def mail_oauth_disconnect():
    """Forget the stored tokens. Doesn't revoke on Google's side — user can
    do that at https://myaccount.google.com/permissions if they want."""
    if current_user.role != "owner":
        abort(403)
    from services.gmail_oauth import disconnect
    disconnect()
    flash("Gmail disconnected. Mail will fall back to SMTP.", "success")
    return redirect(url_for("admin.settings"))


@bp.route("/mail/oauth/test", methods=["POST"])
@login_required
def mail_oauth_test():
    """Send a test email to the logged-in priest's mailbox to verify Gmail API works."""
    if current_user.role != "owner":
        abort(403)
    from services.gmail_oauth import send_mail, connected_email, is_connected
    if not is_connected():
        flash("Gmail not connected yet.", "error")
        return redirect(url_for("admin.settings"))

    target = connected_email() or current_user.email
    ok = send_mail(
        to=target,
        subject="[Spirit-Filled Proclamation] Gmail API test OK",
        body_text=(
            "If you're reading this, the Gmail OAuth + API integration is working.\n\n"
            "Newsletters, prayer-request notifications, contact-form replies, and the daily "
            "saint-prayer digest will all flow through this same connection — no app passwords "
            "needed.\n\n"
            "— Spirit-Filled Proclamation\n"
        ),
    )
    if ok:
        flash(f"Test email sent to {target}. Check the inbox.", "success")
    else:
        flash("Gmail API send failed — see server logs.", "error")
    return redirect(url_for("admin.settings"))
