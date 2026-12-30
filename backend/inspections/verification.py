from datetime import timedelta
from math import asin, cos, radians, sin, sqrt

from django.utils import timezone
import imagehash

from accounts.models import Setting
from inspections.models import Flag, Photo


def metres(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute Haversine distance in metres between two WGS84 points."""
    rlat1, rlon1, rlat2, rlon2 = map(radians, (lat1, lon1, lat2, lon2))
    h = sin((rlat2 - rlat1) / 2) ** 2 + cos(rlat1) * cos(rlat2) * sin((rlon2 - rlon1) / 2) ** 2
    return 2 * 6371000 * asin(sqrt(h))


def _setting_int(key: str, default: int) -> int:
    s = Setting.objects.filter(key=key).first()
    try:
        return int(s.value) if s is not None else default
    except (TypeError, ValueError):
        return default


def run_photo_checks(photo: Photo, claimed_tag_no: str | None = None) -> list[Flag]:
    """
    Run automated server-side verification checks on an uploaded proof photo.
    Never auto-approves or auto-rejects; creates Flag records for officer review.
    """
    tree = photo.tree
    raised: list[tuple[str, str]] = []

    if claimed_tag_no is not None:
        expected = (tree.tag_no or "").strip()
        claimed = claimed_tag_no.strip()
        if expected and claimed != expected:
            raised.append(
                (
                    "tag_mismatch",
                    f"Tag mismatch: entered '{claimed or '(blank)'}', expected '{expected}'.",
                )
            )

    if photo.point is None:
        raised.append(("missing_location", "GPS location is missing on this photo."))
    elif tree.point is not None:
        max_metres = _setting_int("max_photo_distance_metres", 100)
        dist = metres(tree.point.y, tree.point.x, photo.point.y, photo.point.x)
        if dist > max_metres:
            raised.append(
                (
                    "location_too_far",
                    f"Photo location is {dist:.1f} m away from tagged tree (limit: {max_metres} m).",
                )
            )

    standing = (
        tree.photos.filter(kind=Photo.Kind.STANDING)
        .exclude(pk=photo.pk)
        .order_by("-taken_at", "-id")
        .first()
    )
    if photo.taken_at is None:
        raised.append(("time_out_of_order", "Photo capture timestamp is missing."))
    else:
        if photo.taken_at > timezone.now() + timedelta(minutes=10):
            raised.append(("time_out_of_order", "Photo capture time is in the future."))
        elif standing and standing.taken_at and photo.taken_at < standing.taken_at:
            raised.append(
                (
                    "time_out_of_order",
                    "Photo capture time is earlier than the standing tree inspection photo.",
                )
            )

    exact_match = Photo.objects.filter(sha256=photo.sha256).exclude(pk=photo.pk).first()
    if exact_match is not None:
        raised.append(
            (
                "exact_reuse",
                f"Exact duplicate image detected (SHA-256 matches photo #{exact_match.id}).",
            )
        )
    elif photo.phash:
        max_phash = _setting_int("phash_max_distance", 6)
        current_hash = imagehash.hex_to_hash(photo.phash)
        for other in Photo.objects.exclude(pk=photo.pk).exclude(phash=""):
            try:
                other_hash = imagehash.hex_to_hash(other.phash)
            except ValueError:
                continue
            if (current_hash - other_hash) <= max_phash:
                raised.append(
                    (
                        "near_reuse",
                        f"Near-duplicate image detected (pHash within threshold of photo #{other.id}).",
                    )
                )
                break

    created_flags = []
    for flag_type, reason in raised:
        created_flags.append(
            Flag.objects.create(
                photo=photo,
                type=flag_type,
                reason=reason,
                state=Flag.State.OPEN,
            )
        )
    return created_flags
