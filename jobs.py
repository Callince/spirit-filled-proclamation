from datetime import date, datetime, timedelta

from apscheduler.triggers.cron import CronTrigger
from flask import current_app


def register_jobs(app, scheduler):
    @scheduler.scheduled_job(CronTrigger(hour=4, minute=0), id="readings_refresh")
    def readings_refresh():
        from services.universalis import refresh_today
        with app.app_context():
            refresh_today()

    @scheduler.scheduled_job(CronTrigger(hour=4, minute=15), id="tamil_readings_refresh")
    def tamil_readings_refresh():
        from services.tamil_readings import refresh_today as refresh_ta
        with app.app_context():
            refresh_ta()

    # Live poll — zero API quota (HTML probe), so a tight 3-min cadence is fine
    @scheduler.scheduled_job(CronTrigger(minute="*/3"), id="youtube_live_poll")
    def youtube_live_poll():
        from services.youtube import refresh_live_status
        with app.app_context():
            refresh_live_status()

    # Daily full-channel YouTube sync at 12:00 PM IST (scheduler tz = Asia/Kolkata).
    # import_all_videos() paginates the whole channel (~32 quota units of the
    # 10,000/day free limit), auto-classifies new uploads as sermon/video/short,
    # refreshes durations, and NEVER overwrites the priest's manual curation.
    @scheduler.scheduled_job(CronTrigger(hour=12, minute=0), id="youtube_daily_sync")
    def youtube_daily_sync():
        from services.youtube import import_all_videos
        with app.app_context():
            try:
                res = import_all_videos(auto_classify=True)
                current_app.logger.info(
                    "Daily YouTube sync: +%d new, %d updated -> %d total "
                    "(%d sermons, %d videos, %d shorts)",
                    res["added"], res["updated"], res["total"],
                    res["sermons"], res["videos"], res["shorts"],
                )
            except Exception:
                current_app.logger.warning("Daily YouTube sync failed", exc_info=True)

    @scheduler.scheduled_job(CronTrigger(hour=2, minute=0), id="nightly_backup")
    def nightly_backup():
        from services.backup import run_backup
        with app.app_context():
            run_backup()

    # Pre-warm tomorrow's saint payload (mycatholic.life fetch + image
    # download + Tamil translation can take 15–30s on cold cache). Running
    # at 23:30 means the first morning visitor on the new date hits a
    # warm disk cache and gets an instant response.
    @scheduler.scheduled_job(CronTrigger(hour=23, minute=30), id="prewarm_tomorrow_saint")
    def prewarm_tomorrow_saint():
        from services.saint_of_day import saint_for
        tomorrow = date.today() + timedelta(days=1)
        with app.app_context():
            try:
                s = saint_for(tomorrow)
                current_app.logger.info(
                    "Pre-warmed saint for %s: %s", tomorrow, s.get("name_en", "(no saint)")
                )
            except Exception:
                current_app.logger.warning("Saint pre-warm failed for %s", tomorrow, exc_info=True)

    # Refresh the mycatholic.life index every Sunday at 03:00 (TTL is 7 days
    # but proactive refresh keeps it fresh and surfaces new additions sooner)
    @scheduler.scheduled_job(CronTrigger(day_of_week="sun", hour=3, minute=0), id="refresh_mcl_index")
    def refresh_mcl_index():
        from services.mycatholic_life import _fetch_index_raw, _index_path
        import json
        with app.app_context():
            data = _fetch_index_raw()
            if data:
                p = _index_path()
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(
                    json.dumps({"fetched_at": datetime.utcnow().isoformat(), "by_date": data}, ensure_ascii=False),
                    encoding="utf-8",
                )
                current_app.logger.info("mycatholic.life index refreshed: %d dates", len(data))

    # Prayer-time push reminders. Times are read fresh from SiteSetting.
    for slot, default_hour in (("morning", 6), ("midday", 12), ("night", 21)):
        scheduler.add_job(
            _make_push_job(slot),
            CronTrigger(hour=default_hour, minute=0),
            id=f"push_{slot}",
            replace_existing=True,
        )


def _make_push_job(slot):
    from flask import current_app

    def _job():
        from services.push import send_prayer_reminder
        from app import app as flask_app

        with flask_app.app_context():
            send_prayer_reminder(slot)

    return _job
