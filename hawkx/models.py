from datetime import datetime, timezone
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from .extensions import db
import hashlib
from sqlalchemy.orm import validates
from sqlalchemy.dialects.mysql import MEDIUMTEXT, DATETIME


def utcnow():
    return datetime.now(timezone.utc)


def timestamp_type():
    return db.DateTime(timezone=True).with_variant(DATETIME(fsp=6), 'mysql')


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, nullable=False, default=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False)
    contents = db.relationship('Content', back_populates='category')


class Source(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False)
    url = db.Column(db.String(2048), nullable=False)
    url_digest = db.Column(db.String(64), nullable=False, unique=True)
    kind = db.Column(db.String(20), nullable=False)
    scope = db.Column(db.String(20), nullable=False, default='school')
    contents = db.relationship('Content', back_populates='source')

    @validates('url')
    def set_url(self, key, value):
        self.url_digest = hashlib.sha256(value.encode('utf-8')).hexdigest()
        return value


class Content(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(240), nullable=False)
    description = db.Column(db.Text().with_variant(MEDIUMTEXT(), 'mysql'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False, index=True)
    category = db.relationship('Category', back_populates='contents')
    status = db.Column(db.String(20), nullable=False, default='draft', index=True)
    published_at = db.Column(timestamp_type(), nullable=False, default=utcnow, index=True)
    updated_at = db.Column(timestamp_type(), nullable=False, default=utcnow, onupdate=utcnow)
    author = db.Column(db.String(120), nullable=False, default='Hillcrest editorial team')
    image_url = db.Column(db.String(2048))
    source_url = db.Column(db.String(2048))
    source_id = db.Column(db.Integer, db.ForeignKey('source.id'), index=True)
    source = db.relationship('Source', back_populates='contents')
    external_id = db.Column(db.String(512))
    imported_at = db.Column(db.DateTime(timezone=True))
    import_hash = db.Column(db.String(64))
    verified = db.Column(db.Boolean, nullable=False, default=False)
    important = db.Column(db.Boolean, nullable=False, default=False)
    event = db.relationship('CalendarEntry', back_populates='content', uselist=False, cascade='all, delete-orphan')
    school_record = db.relationship('SchoolRecord', back_populates='content', uselist=False, cascade='all, delete-orphan')
    __table_args__ = (
        db.UniqueConstraint('source_id', 'external_id', name='uq_source_external'),
        db.CheckConstraint("status IN ('draft','review','published')", name='ck_content_status'),
    )


class CalendarEntry(db.Model):
    """One optional calendar record per content item, for events and days off alike."""
    id = db.Column(db.Integer, primary_key=True)
    content_id = db.Column(db.Integer, db.ForeignKey('content.id'), nullable=False, unique=True)
    starts_on = db.Column(db.Date, nullable=False, index=True)
    ends_on = db.Column(db.Date, nullable=False, index=True)
    time_label = db.Column(db.String(120))
    location = db.Column(db.String(240))
    content = db.relationship('Content', back_populates='event')
    __table_args__ = (db.CheckConstraint('ends_on >= starts_on', name='ck_event_dates'),)


class SyncRun(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    source_id = db.Column(db.Integer, db.ForeignKey('source.id'), nullable=False)
    source = db.relationship('Source')
    started_at = db.Column(timestamp_type(), nullable=False, default=utcnow)
    finished_at = db.Column(db.DateTime(timezone=True))
    status = db.Column(db.String(20), nullable=False, default='running')
    count = db.Column(db.Integer, nullable=False, default=0)
    message = db.Column(db.String(500))


class SchoolRecord(db.Model):
    """Original CSV fields plus conservative, searchable schedule metadata."""
    id = db.Column(db.Integer, primary_key=True)
    content_id = db.Column(db.Integer, db.ForeignKey('content.id'), nullable=False, unique=True)
    identity = db.Column(db.String(64), nullable=False, unique=True)
    record_type = db.Column(db.String(30), nullable=False, index=True)
    title = db.Column(db.String(240), nullable=False)
    date_or_day = db.Column(db.String(240), nullable=False, default='')
    start_time = db.Column(db.String(80), nullable=False, default='')
    end_time = db.Column(db.String(80), nullable=False, default='')
    location = db.Column(db.String(240), nullable=False, default='')
    details = db.Column(db.Text().with_variant(MEDIUMTEXT(), 'mysql'), nullable=False, default='')
    source_url = db.Column(db.String(2048), nullable=False, default='')
    source_status = db.Column(db.String(120), nullable=False, default='')
    last_checked = db.Column(db.String(80), nullable=False, default='')
    checked_on = db.Column(db.Date)
    starts_on = db.Column(db.Date, index=True)
    ends_on = db.Column(db.Date)
    weekdays = db.Column(db.String(100), nullable=False, default='')
    subject = db.Column(db.String(240), nullable=False, default='')
    teacher = db.Column(db.String(120), nullable=False, default='')
    recurring = db.Column(db.Boolean, nullable=False, default=False)
    date_confirmed = db.Column(db.Boolean, nullable=False, default=False)
    warnings = db.Column(db.Text().with_variant(MEDIUMTEXT(), 'mysql'), nullable=False, default='')
    updated_at = db.Column(timestamp_type(), default=utcnow, nullable=False, onupdate=utcnow)
    content = db.relationship('Content', back_populates='school_record')


class EmailSubscriber(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), nullable=False, unique=True)
    joined_at = db.Column(timestamp_type(), nullable=False, default=utcnow)
    consent_version = db.Column(db.String(40), nullable=False, default='school-updates-v1')


class LiveAnnouncement(db.Model):
    """Append-only publication/clear history; newest action controls every TV."""
    id = db.Column(db.Integer, primary_key=True)
    message = db.Column(db.String(300), nullable=False)
    created_at = db.Column(timestamp_type(), nullable=False, default=utcnow)
    expires_at = db.Column(timestamp_type())
    author_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
