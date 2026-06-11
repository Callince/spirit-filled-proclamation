"""Automated DB + uploads backup. Local-disk default; S3 optional via env."""
import os
import shutil
import zipfile
from datetime import datetime, date
from pathlib import Path

from flask import current_app
from flask_mail import Message

from extensions import db, mail
from models import BackupLog
from services.mail_send import send_message  # prefers Gmail OAuth, falls back to SMTP


def _backup_dir():
    p = Path(current_app.root_path) / "backups"
    p.mkdir(exist_ok=True)
    return p


def _make_archive():
    base = Path(current_app.root_path)
    timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    out_path = _backup_dir() / f"backup-{timestamp}.zip"

    db_path = base / "instance" / "app.db"
    audio_dir = base / "static" / "uploads" / "audio"

    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        if db_path.exists():
            zf.write(db_path, arcname="app.db")
        if audio_dir.exists():
            for fn in audio_dir.rglob("*"):
                if fn.is_file():
                    zf.write(fn, arcname=str(fn.relative_to(base)))
    return out_path


def _upload_to_s3(local_path: Path) -> str:
    try:
        import boto3
    except ImportError as e:
        raise RuntimeError(
            "S3 backup requires boto3 — install it with `pip install boto3` "
            "(omitted from the default install to keep serverless bundles small)."
        ) from e

    bucket = current_app.config.get("BACKUP_BUCKET")
    region = current_app.config.get("AWS_REGION", "ap-south-1")
    if not bucket:
        raise RuntimeError("BACKUP_BUCKET not configured")
    s3 = boto3.client("s3", region_name=region)
    key = f"backups/{local_path.name}"
    s3.upload_file(str(local_path), bucket, key)
    return f"s3://{bucket}/{key}"


def _prune_local(keep_dailies=30):
    files = sorted(_backup_dir().glob("backup-*.zip"))
    if len(files) <= keep_dailies:
        return
    for f in files[:-keep_dailies]:
        try:
            f.unlink()
        except Exception:
            pass


def run_backup():
    log = BackupLog(started_at=datetime.utcnow(), success=False, destination="")
    db.session.add(log)
    db.session.commit()
    try:
        archive = _make_archive()
        size = archive.stat().st_size
        dest = current_app.config.get("BACKUP_DEST", "local")
        if dest == "s3":
            location = _upload_to_s3(archive)
        else:
            location = str(archive)
        _prune_local()
        log.finished_at = datetime.utcnow()
        log.success = True
        log.destination = location
        log.bytes_uploaded = size
        db.session.commit()
        return {"success": True, "destination": location, "bytes": size}
    except Exception as e:
        current_app.logger.exception("Backup failed")
        log.finished_at = datetime.utcnow()
        log.success = False
        log.error = str(e)
        db.session.commit()
        _alert_failure(str(e))
        return {"success": False, "destination": "", "error": str(e)}


def _alert_failure(error: str):
    admin = current_app.config.get("ADMIN_EMAIL")
    if not admin:
        return
    try:
        send_message(Message(
            subject="[Spirit-Filled Proclamation] Backup FAILED",
            recipients=[admin],
            body=f"The nightly backup failed:\n\n{error}\n\nPlease investigate.",
        ))
    except Exception:
        pass
