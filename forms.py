from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    StringField,
    PasswordField,
    BooleanField,
    TextAreaField,
    SelectField,
    DateField,
    DateTimeLocalField,
    HiddenField,
    EmailField,
    TelField,
    URLField,
    SubmitField,
)
from wtforms.validators import (
    DataRequired,
    Email,
    Length,
    Optional,
    URL,
    EqualTo,
    Regexp,
)


class _AntiSpamMixin:
    """Honeypot + Cloudflare Turnstile token. Verified in the view."""
    website = StringField("Leave blank")  # honeypot
    cf_turnstile_response = HiddenField()


class LoginForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    remember = BooleanField("Remember me")
    submit = SubmitField("Sign In")


class PrayerForm(FlaskForm):
    date = DateField("Date", validators=[DataRequired()])
    slot = SelectField(
        "Slot",
        choices=[("morning", "Morning"), ("midday", "Midday"), ("night", "Night")],
        validators=[DataRequired()],
    )
    title_en = StringField("Title (English)", validators=[DataRequired(), Length(max=255)])
    title_ta = StringField("Title (Tamil)", validators=[Optional(), Length(max=255)])
    scripture_ref = StringField("Scripture reference", validators=[Optional(), Length(max=120)])
    body_en = TextAreaField("Reflection (English)", validators=[DataRequired()])
    body_ta = TextAreaField("Reflection (Tamil)", validators=[Optional()])
    youtube_url = URLField("YouTube URL", validators=[Optional(), URL()])
    audio = FileField("Audio (mp3/m4a)", validators=[Optional(), FileAllowed(["mp3", "m4a", "wav"])])
    submit = SubmitField("Save Prayer")


class SermonForm(FlaskForm):
    title_en = StringField("Title (English)", validators=[DataRequired(), Length(max=255)])
    title_ta = StringField("Title (Tamil)", validators=[Optional(), Length(max=255)])
    youtube_url = URLField("YouTube URL", validators=[DataRequired(), URL()])
    description_en = TextAreaField("Description (English)", validators=[Optional()])
    description_ta = TextAreaField("Description (Tamil)", validators=[Optional()])
    published_at = DateTimeLocalField("Published at", format="%Y-%m-%dT%H:%M", validators=[Optional()])
    is_sermon = BooleanField("This is a sermon / preaching (not a song or general clip)")
    submit = SubmitField("Save Sermon")


class EventForm(FlaskForm):
    title_en = StringField("Title (English)", validators=[DataRequired(), Length(max=255)])
    title_ta = StringField("Title (Tamil)", validators=[Optional(), Length(max=255)])
    starts_at = DateTimeLocalField("Starts at", format="%Y-%m-%dT%H:%M", validators=[DataRequired()])
    ends_at = DateTimeLocalField("Ends at", format="%Y-%m-%dT%H:%M", validators=[Optional()])
    location = StringField("Location", validators=[Optional(), Length(max=255)])
    description_en = TextAreaField("Description (English)", validators=[Optional()])
    description_ta = TextAreaField("Description (Tamil)", validators=[Optional()])
    link = URLField("Sign-up / info link", validators=[Optional(), URL()])
    submit = SubmitField("Save Event")


class PrayerRequestForm(_AntiSpamMixin, FlaskForm):
    name = StringField("Your name", validators=[DataRequired(), Length(max=120)])
    email = EmailField("Email (optional)", validators=[Optional(), Email()])
    phone = TelField("Phone (optional)", validators=[Optional(), Length(max=40)])
    intention = TextAreaField("Prayer intention", validators=[DataRequired(), Length(max=2000)])
    is_public = BooleanField("Share my first name on the public prayer wall")
    submit = SubmitField("Send Prayer Request")


class ContactForm(_AntiSpamMixin, FlaskForm):
    name = StringField("Your name", validators=[DataRequired(), Length(max=120)])
    email = EmailField("Email", validators=[DataRequired(), Email()])
    subject = StringField("Subject", validators=[Optional(), Length(max=255)])
    message = TextAreaField("Message", validators=[DataRequired(), Length(max=4000)])
    submit = SubmitField("Send Message")


class TestimonyForm(_AntiSpamMixin, FlaskForm):
    name = StringField("Your name", validators=[DataRequired(), Length(max=120)])
    location = StringField("City / country", validators=[Optional(), Length(max=120)])
    body_en = TextAreaField("Your testimony (English)", validators=[DataRequired(), Length(max=3000)])
    body_ta = TextAreaField("Your testimony (Tamil)", validators=[Optional(), Length(max=3000)])
    submit = SubmitField("Share Testimony")


class NewsletterForm(_AntiSpamMixin, FlaskForm):
    email = EmailField("Email address", validators=[DataRequired(), Email()])
    lang = SelectField(
        "Language", choices=[("en", "English"), ("ta", "தமிழ்")], default="en"
    )
    submit = SubmitField("Subscribe")


class UserInviteForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Email()])
    name = StringField("Name", validators=[DataRequired(), Length(max=120)])
    role = SelectField(
        "Role", choices=[("helper", "Helper"), ("owner", "Owner")], default="helper"
    )
    password = PasswordField(
        "Temporary password",
        validators=[DataRequired(), Length(min=8, message="Min 8 chars")],
    )
    submit = SubmitField("Create User")


class TamilReadingForm(FlaskForm):
    date = DateField("Date", validators=[DataRequired()])
    first_reading = TextAreaField("First Reading (Tamil)", validators=[Optional()])
    psalm = TextAreaField("Responsorial Psalm (Tamil)", validators=[Optional()])
    second_reading = TextAreaField("Second Reading (Tamil)", validators=[Optional()])
    gospel_acclamation = TextAreaField("Gospel Acclamation (Tamil)", validators=[Optional()])
    gospel = TextAreaField("Gospel (Tamil)", validators=[Optional()])
    source_label = StringField(
        "Source attribution",
        validators=[Optional(), Length(max=120)],
        default="திருவிவிலியம் (Catholic Tamil Bible)",
    )
    submit = SubmitField("Save Tamil Readings")


class SettingsForm(FlaskForm):
    """Generic dynamic form is built in the view; keeping CSRF only here."""
    submit = SubmitField("Save")
