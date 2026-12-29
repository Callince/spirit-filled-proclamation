from datetime import date, datetime, timedelta

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    session,
    g,
    current_app,
    Response,
)
from flask_mail import Message

from extensions import db, mail, limiter
from services.mail_send import send_message  # prefers Gmail OAuth, falls back to SMTP
from models import (
    DailyPrayer,
    Sermon,
    PrayerRequest,
    Testimony,
    Event,
    ContactMessage,
    NewsletterSubscriber,
    SiteSetting,
)
from forms import (
    PrayerRequestForm,
    ContactForm,
    TestimonyForm,
    NewsletterForm,
)
from services.turnstile import passes_antispam
from services.universalis import summary_for as readings_summary, full_for as readings_full
from services.search import search as run_search, snippet
from services.newsletter import send_confirmation


bp = Blueprint("public", __name__)


@bp.route("/")
def index():
    from services.saint_of_day import saint_for
    from services.tamil_readings import get_for as get_tamil_reading

    today = date.today()
    prayers_today = {
        p.slot: p
        for p in DailyPrayer.query.filter_by(date=today).all()
    }
    # Prefer the latest curated sermon; fall back to the latest full video
    # (not a Short) so the homepage card is never empty.
    latest_sermon = (
        Sermon.query.filter(Sermon.is_sermon.is_(True), Sermon.is_short.is_(False))
        .order_by(Sermon.published_at.desc())
        .first()
        or Sermon.query.filter(Sermon.is_short.is_(False))
        .order_by(Sermon.published_at.desc())
        .first()
    )
    approved_testimonies = (
        Testimony.query.filter_by(status="approved")
        .order_by(Testimony.approved_at.desc())
        .limit(6)
        .all()
    )
    upcoming_events = (
        Event.query.filter(Event.starts_at >= datetime.utcnow())
        .order_by(Event.starts_at.asc())
        .limit(3)
        .all()
    )
    readings = readings_summary(today)
    tamil_reading = get_tamil_reading(today)
    saint = saint_for(today)
    return render_template(
        "index.html",
        today=today,
        prayers_today=prayers_today,
        latest_sermon=latest_sermon,
        testimonies=approved_testimonies,
        events=upcoming_events,
        readings=readings,
        tamil_reading=tamil_reading,
        saint=saint,
    )


@bp.route("/about")
def about():
    return render_template("about.html")


@bp.route("/api/docs")
@bp.route("/api-docs")
def api_docs():
    """Public-facing documentation for the Saint of the Day JSON API."""
    return render_template("api_docs.html")


@bp.route("/prayers")
def prayers_archive():
    page = request.args.get("page", 1, type=int)
    slot = request.args.get("slot")
    q = DailyPrayer.query
    if slot in ("morning", "midday", "night"):
        q = q.filter_by(slot=slot)
    pagination = q.order_by(DailyPrayer.date.desc(), DailyPrayer.slot).paginate(
        page=page, per_page=12, error_out=False
    )
    return render_template(
        "prayers_archive.html", pagination=pagination, current_slot=slot
    )


@bp.route("/prayers/<date_str>/<slot>")
def prayer_detail(date_str, slot):
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        abort(404)
    prayer = DailyPrayer.query.filter_by(date=d, slot=slot).first_or_404()
    other_slots = (
        DailyPrayer.query.filter_by(date=d).filter(DailyPrayer.id != prayer.id).all()
    )
    return render_template(
        "prayer_detail.html", prayer=prayer, other_slots=other_slots
    )


@bp.route("/sermons")
@bp.route("/youtube")
def sermons():
    page = request.args.get("page", 1, type=int)
    tab = request.args.get("tab", "sermons")
    if tab not in ("sermons", "videos", "shorts"):
        tab = "sermons"

    base = Sermon.query
    if tab == "shorts":
        q = base.filter(Sermon.is_short.is_(True))
        per_page = 18  # vertical cards pack tighter
    elif tab == "sermons":
        q = base.filter(Sermon.is_sermon.is_(True), Sermon.is_short.is_(False))
        per_page = 12
    else:  # videos = everything that is neither a curated sermon nor a short
        q = base.filter(Sermon.is_sermon.is_(False), Sermon.is_short.is_(False))
        per_page = 12

    pagination = q.order_by(Sermon.published_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    counts = {
        "sermons": Sermon.query.filter(Sermon.is_sermon.is_(True), Sermon.is_short.is_(False)).count(),
        "videos": Sermon.query.filter(Sermon.is_sermon.is_(False), Sermon.is_short.is_(False)).count(),
        "shorts": Sermon.query.filter(Sermon.is_short.is_(True)).count(),
    }
    return render_template("sermons.html", pagination=pagination, tab=tab, counts=counts)


@bp.route("/devotions")
def devotions():
    return render_template("devotions.html")


@bp.route("/bible")
def bible_index():
    from services.bible import all_books_for_lang
    books = all_books_for_lang(g.get("lang", "en"))
    ot = [b for b in books if b["testament"] == "OT"]
    nt = [b for b in books if b["testament"] == "NT"]
    return render_template("bible_index.html", ot=ot, nt=nt)


@bp.route("/bible/<slug>")
def bible_book(slug):
    from services.bible import book_for_lang
    book = book_for_lang(slug, g.get("lang", "en"))
    if not book:
        abort(404)
    return render_template("bible_book.html", book=book)


@bp.route("/bible/<slug>/<int:chapter>")
def bible_chapter(slug, chapter):
    from services.bible import book_for_lang, fetch_chapter
    book = book_for_lang(slug, g.get("lang", "en"))
    if not book or chapter < 1 or chapter > book["chapters"]:
        abort(404)
    lang = g.get("lang", "en")
    payload = fetch_chapter(slug, chapter, lang=lang)
    return render_template(
        "bible_chapter.html",
        book=book,
        chapter=chapter,
        payload=payload,
        prev_ch=chapter - 1 if chapter > 1 else None,
        next_ch=chapter + 1 if chapter < book["chapters"] else None,
    )


@bp.route("/saint")
@bp.route("/saint/<date_str>")
def saint(date_str=None):
    from datetime import timedelta
    from services.saint_of_day import saint_for
    from flask import url_for as _url_for

    if date_str:
        try:
            d = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            abort(404)
    else:
        d = date.today()

    today = date.today()
    s = saint_for(d)

    # Share image is drawn on request by saint_card() below. It used to be saved
    # under static/, but Vercel's disk is read-only, so it never got built there.
    og_image_path = (_url_for(".saint_card", date_str=d.isoformat())
                     if s.get("has_saint") and s.get("name_en") else "")

    return render_template(
        "saint.html",
        saint=s,
        target_date=d,
        today=today,
        prev_date=d - timedelta(days=1),
        next_date=d + timedelta(days=1),
        is_today=(d == today),
        og_image_path=og_image_path,
    )


@bp.route("/saint/<date_str>/share.png")
def saint_card(date_str):
    """1200×630 share image for social previews."""
    from io import BytesIO
    from services.saint_of_day import saint_for
    from services.og_image import render_saint_card

    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        abort(404)
    s = saint_for(d)
    if not (s.get("has_saint") and s.get("name_en")):
        abort(404)

    buf = BytesIO()
    render_saint_card(
        name=s["name_en"],
        date_label=d.strftime("%B %d, %Y"),
        type_label=s.get("type", ""),
        portrait_src=s.get("image", ""),  # local /static path or empty
        logo_src=url_for("static", filename="img/logo.png"),
    ).save(buf, "PNG", optimize=True)
    resp = Response(buf.getvalue(), mimetype="image/png")
    # ponytail: no disk cache, each fetch re-renders (~1s). The CDN ignores s-maxage while the
    # app sends Vary: Cookie (session/locale); stop touching the session here or use Blob storage if load grows.
    resp.headers["Cache-Control"] = "public, max-age=86400, s-maxage=604800"
    return resp


@bp.route("/readings")
@bp.route("/readings/<date_str>")
def readings(date_str=None):
    from services.tamil_readings import get_for as get_tamil_reading

    if date_str:
        try:
            d = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            abort(404)
    else:
        d = date.today()
    payload = readings_full(d)
    tamil = get_tamil_reading(d)
    return render_template(
        "readings.html", readings=payload, target_date=d, tamil=tamil
    )


@bp.route("/events")
def events():
    upcoming = (
        Event.query.filter(Event.starts_at >= datetime.utcnow())
        .order_by(Event.starts_at.asc())
        .all()
    )
    past = (
        Event.query.filter(Event.starts_at < datetime.utcnow())
        .order_by(Event.starts_at.desc())
        .limit(8)
        .all()
    )
    return render_template("events.html", upcoming=upcoming, past=past)


@bp.route("/testimonies", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def testimonies():
    form = TestimonyForm()
    if form.validate_on_submit():
        if not passes_antispam(form):
            flash("Spam check failed. Please try again.", "error")
        else:
            t = Testimony(
                name=form.name.data.strip(),
                location=form.location.data.strip() if form.location.data else None,
                body_en=form.body_en.data.strip(),
                body_ta=form.body_ta.data.strip() if form.body_ta.data else None,
                status="pending",
            )
            db.session.add(t)
            db.session.commit()
            flash(
                "Thank you! Your testimony has been received and will appear after review.",
                "success",
            )
            return redirect(url_for("public.testimonies"))

    approved = (
        Testimony.query.filter_by(status="approved")
        .order_by(Testimony.approved_at.desc())
        .all()
    )
    return render_template("testimonies.html", form=form, testimonies=approved)


@bp.route("/prayer-request", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def prayer_request():
    form = PrayerRequestForm()
    if form.validate_on_submit():
        if not passes_antispam(form):
            flash("Spam check failed. Please try again.", "error")
        else:
            pr = PrayerRequest(
                name=form.name.data.strip(),
                email=form.email.data.strip() if form.email.data else None,
                phone=form.phone.data.strip() if form.phone.data else None,
                intention=form.intention.data.strip(),
                is_public=bool(form.is_public.data),
            )
            db.session.add(pr)
            db.session.commit()
            _notify_admin_request(pr)
            flash(
                "Your prayer request has been received. Father will pray for you.",
                "success",
            )
            return redirect(url_for("public.prayer_request"))
    return render_template("prayer_request.html", form=form)


def _notify_admin_request(pr):
    admin = current_app.config.get("ADMIN_EMAIL")
    if not admin:
        return
    try:
        body = render_template(
            "emails/prayer_request_admin.html", pr=pr
        )
        send_message(Message(
            subject=f"[Prayer Request] {pr.name}",
            recipients=[admin],
            html=body,
        ))
    except Exception:
        current_app.logger.warning("Admin notify failed", exc_info=True)


@bp.route("/contact", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def contact():
    form = ContactForm()
    if form.validate_on_submit():
        if not passes_antispam(form):
            flash("Spam check failed. Please try again.", "error")
        else:
            cm = ContactMessage(
                name=form.name.data.strip(),
                email=form.email.data.strip(),
                subject=form.subject.data.strip() if form.subject.data else None,
                message=form.message.data.strip(),
            )
            db.session.add(cm)
            db.session.commit()
            _notify_admin_contact(cm)
            flash("Thank you for reaching out. We will respond soon.", "success")
            return redirect(url_for("public.contact"))
    return render_template("contact.html", form=form)


def _notify_admin_contact(cm):
    admin = current_app.config.get("ADMIN_EMAIL")
    if not admin:
        return
    try:
        body = render_template("emails/contact_admin.html", cm=cm)
        send_message(Message(
            subject=f"[Contact] {cm.subject or cm.name}",
            recipients=[admin],
            html=body,
        ))
    except Exception:
        current_app.logger.warning("Admin notify failed", exc_info=True)


@bp.route("/donate")
def donate():
    return render_template("donate.html")


@bp.route("/search")
def search():
    q = request.args.get("q", "").strip()
    results = run_search(q, lang=g.get("lang", "en")) if q else {"prayers": [], "sermons": []}
    return render_template("search.html", q=q, results=results, snippet=snippet)


@bp.route("/newsletter/subscribe", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def newsletter_subscribe():
    form = NewsletterForm()
    if form.validate_on_submit():
        if not passes_antispam(form):
            flash("Spam check failed. Please try again.", "error")
        else:
            from sqlalchemy import func
            from sqlalchemy.exc import IntegrityError

            email = form.email.data.strip().lower()
            existing = NewsletterSubscriber.query.filter(
                func.lower(NewsletterSubscriber.email) == email
            ).first()
            if existing:
                if existing.confirmed and not existing.unsubscribed_at:
                    flash("You are already subscribed.", "info")
                    return redirect(url_for("public.newsletter_subscribe"))
                existing.email = email
                existing.lang = form.lang.data
                existing.unsubscribed_at = None
                db.session.commit()
                send_confirmation(existing)
            else:
                sub = NewsletterSubscriber(email=email, lang=form.lang.data)
                db.session.add(sub)
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    sub = NewsletterSubscriber.query.filter(
                        func.lower(NewsletterSubscriber.email) == email
                    ).first()
                    if sub:
                        sub.lang = form.lang.data
                        sub.unsubscribed_at = None
                        db.session.commit()
                send_confirmation(sub)
            flash(
                "Almost there! Please check your email and click the confirmation link.",
                "success",
            )
            return redirect(url_for("public.newsletter_subscribe"))
    return render_template("newsletter_subscribe.html", form=form)


@bp.route("/newsletter/confirm/<token>")
def newsletter_confirm(token):
    sub = NewsletterSubscriber.query.filter_by(confirm_token=token).first_or_404()
    sub.confirmed = True
    sub.unsubscribed_at = None
    db.session.commit()
    flash("Subscription confirmed. Thank you and God bless you!", "success")
    return redirect(url_for("public.index"))


@bp.route("/newsletter/unsubscribe/<token>")
def newsletter_unsubscribe(token):
    sub = NewsletterSubscriber.query.filter_by(confirm_token=token).first_or_404()
    sub.unsubscribed_at = datetime.utcnow()
    db.session.commit()
    flash("You have been unsubscribed. We will pray for you.", "info")
    return redirect(url_for("public.index"))


@bp.route("/set-lang/<lang>")
def set_lang(lang):
    if lang in ("en", "ta"):
        session["lang"] = lang
    return redirect(request.referrer or url_for("public.index"))


@bp.route("/manifest.json")
def manifest():
    return current_app.send_static_file("manifest.json")


@bp.route("/service-worker.js")
def service_worker():
    resp = current_app.send_static_file("service-worker.js")
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


def _site_base():
    # ponytail: derive from the requested host so the custom domain (or any
    # domain) is used, not a hardcoded BASE_URL. Force https — the site is TLS.
    return f"https://{request.host}"


@bp.route("/robots.txt")
def robots():
    return Response(
        "User-agent: *\nAllow: /\nDisallow: /admin/\nSitemap: "
        + _site_base() + "/sitemap.xml\n",
        mimetype="text/plain",
    )


@bp.route("/sitemap.xml")
def sitemap():
    base = _site_base()
    static_paths = [
        "/",
        "/about",
        "/prayers",
        "/sermons",
        "/devotions",
        "/events",
        "/testimonies",
        "/prayer-request",
        "/contact",
        "/donate",
        "/newsletter/subscribe",
    ]
    urls = [f"{base}{p}" for p in static_paths]
    for p in DailyPrayer.query.order_by(DailyPrayer.date.desc()).limit(500).all():
        urls.append(f"{base}/prayers/{p.date.isoformat()}/{p.slot}")

    body = ['<?xml version="1.0" encoding="UTF-8"?>']
    body.append('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">')
    for u in urls:
        body.append(f"  <url><loc>{u}</loc></url>")
    body.append("</urlset>")
    return Response("\n".join(body), mimetype="application/xml")
