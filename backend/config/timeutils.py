from datetime import datetime
from django.conf import settings
from django.utils import timezone


def to_ist(dt: datetime | None) -> datetime | None:
    """Convert a UTC/aware datetime to Indian Standard Time (Asia/Kolkata)."""
    if dt is None:
        return None
    aware = timezone.make_aware(dt, timezone.utc) if timezone.is_naive(dt) else dt
    return aware.astimezone(settings.DISPLAY_TIME_ZONE)


def format_ist(dt: datetime | None) -> str | None:
    """Format an aware datetime as an ISO-8601 string in Asia/Kolkata."""
    ist_dt = to_ist(dt)
    return ist_dt.isoformat() if ist_dt is not None else None
