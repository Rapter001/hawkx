from datetime import timezone
from sqlalchemy import select
from ..extensions import db
from ..models import LiveAnnouncement, utcnow


def current_announcement():
    latest = db.session.scalar(select(LiveAnnouncement).order_by(LiveAnnouncement.id.desc()).limit(1))
    if not latest or not latest.message:
        return None
    if latest.expires_at is None:
        return latest
    expires = latest.expires_at.replace(tzinfo=timezone.utc)
    return latest if expires > utcnow() else None
