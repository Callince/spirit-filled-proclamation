import os
import getpass
from datetime import date

import click
from flask import current_app

from extensions import db
from models import User, NewsletterSubscriber, DailyPrayer


def register_commands(app):
    @app.cli.command("seed-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt=True)
    def seed_admin(email, name):
        """Create or update the owner admin account."""
        password = getpass.getpass("Password: ")
        password2 = getpass.getpass("Confirm: ")
        if password != password2:
            click.echo("Passwords do not match.")
            return
        user = User.query.filter_by(email=email).first()
        if user:
            user.name = name
            user.role = "owner"
            user.is_active = True
            user.set_password(password)
            click.echo(f"Updated existing user {email}")
        else:
            user = User(email=email, name=name, role="owner")
            user.set_password(password)
            db.session.add(user)
            click.echo(f"Created owner user {email}")
        db.session.commit()

    @app.cli.command("generate-icons")
    def generate_icons():
        """Generate favicons + PWA app icons from static/img/logo.png."""
        from PIL import Image, ImageOps

        src = os.path.join(app.root_path, "static", "img", "logo.png")
        out_dir = os.path.join(app.root_path, "static", "icons")
        os.makedirs(out_dir, exist_ok=True)

        if not os.path.exists(src):
            click.echo(f"Source logo not found at {src}")
            click.echo("Drop your logo as static/img/logo.png and re-run.")
            return

        img = Image.open(src).convert("RGBA")
        sizes = [16, 32, 48, 96, 180, 192, 256, 512]
        for s in sizes:
            resized = img.resize((s, s), Image.LANCZOS)
            resized.save(os.path.join(out_dir, f"icon-{s}.png"))

        # Maskable icon: pad logo into safe zone (80% inner area)
        m = 512
        canvas = Image.new("RGBA", (m, m), (90, 42, 130, 255))  # brand purple bg
        inner = int(m * 0.8)
        logo_inner = ImageOps.contain(img, (inner, inner), Image.LANCZOS)
        offset = ((m - logo_inner.size[0]) // 2, (m - logo_inner.size[1]) // 2)
        canvas.paste(logo_inner, offset, logo_inner)
        canvas.save(os.path.join(out_dir, "maskable-512.png"))

        # Favicon
        favicon_sizes = [(16, 16), (32, 32), (48, 48)]
        ico_imgs = [img.resize(s, Image.LANCZOS) for s in favicon_sizes]
        ico_imgs[0].save(
            os.path.join(out_dir, "favicon.ico"),
            sizes=favicon_sizes,
            append_images=ico_imgs[1:],
        )
        click.echo(f"Icons written to {out_dir}")

    @app.cli.command("send-test-newsletter")
    @click.argument("email")
    def send_test_newsletter(email):
        """Send the most recent prayer to one email address (for testing)."""
        from services.newsletter import send_for_prayer

        prayer = (
            DailyPrayer.query.filter(DailyPrayer.date <= date.today())
            .order_by(DailyPrayer.date.desc(), DailyPrayer.created_at.desc())
            .first()
        )
        if not prayer:
            click.echo("No prayers in DB yet.")
            return
        sub = NewsletterSubscriber.query.filter_by(email=email).first()
        if not sub:
            sub = NewsletterSubscriber(email=email, lang="en", confirmed=True)
            db.session.add(sub)
            db.session.commit()
        send_for_prayer(prayer, recipients=[sub])
        click.echo(f"Sent prayer '{prayer.title_en}' to {email}")

    @app.cli.command("backup-now")
    def backup_now():
        """Trigger a one-shot backup."""
        from services.backup import run_backup

        result = run_backup()
        click.echo(f"Backup: success={result['success']} dest={result['destination']}")

    @app.cli.command("vapid-keys")
    def vapid_keys():
        """Generate a fresh VAPID keypair (public + private) for push."""
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import serialization
        import base64

        private_key = ec.generate_private_key(ec.SECP256R1())
        private_bytes = private_key.private_numbers().private_value.to_bytes(32, "big")
        public_key = private_key.public_key()
        public_numbers = public_key.public_numbers()
        x = public_numbers.x.to_bytes(32, "big")
        y = public_numbers.y.to_bytes(32, "big")
        public_bytes = b"\x04" + x + y

        def b64(b):
            return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

        click.echo(f"VAPID_PUBLIC={b64(public_bytes)}")
        click.echo(f"VAPID_PRIVATE={b64(private_bytes)}")
