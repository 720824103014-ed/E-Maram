import calendar
from datetime import date
import mimetypes

from django.contrib.gis.geos import Point
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import permissions, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import AuditLog, Setting, User
from cases.models import Application, Tree
from cases.serializers import DEFAULT_MAX_UPLOAD_MB, get_placeholder_setting
from cases.services import change_status
from config.timeutils import format_ist, to_ist
from .models import Flag, Photo, Sapling, SaplingCheck
from .utils import compute_photo_fingerprints, validate_uploaded_photo
from .verification import run_photo_checks


def _add_months(base_date: date, months: int) -> date:
    month_zero = base_date.month - 1 + months
    year = base_date.year + month_zero // 12
    month = month_zero % 12 + 1
    day = min(base_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _can_access_tree(user, application: Application) -> bool:
    if not user or not user.is_authenticated or not user.active:
        return False
    if user.role == "applicant":
        return application.applicant_id == user.id
    if user.role in {"officer", "committee"}:
        return (
            application.assigned_users.filter(id=user.id).exists()
            and application.applicant_id != user.id
        )
    return False


def _is_assigned_staff(user, application: Application) -> bool:
    if not user or not user.is_authenticated or not user.active:
        return False
    if user.role not in {"officer", "committee"}:
        return False
    return (
        application.assigned_users.filter(id=user.id).exists()
        and application.applicant_id != user.id
    )


def _serialize_photo_response(photo: Photo, deduplicated: bool = False) -> dict:
    flags = [
        {
            "id": f.id,
            "type": f.type,
            "reason": f.reason,
            "state": f.state,
            "reviewed_by_name": f.reviewed_by.name if f.reviewed_by else None,
            "reviewed_at_ist": format_ist(f.reviewed_at),
            "created_at_ist": format_ist(f.created_at),
        }
        for f in photo.flags.select_related("reviewed_by").all().order_by("id")
    ]
    return {
        "id": photo.id,
        "tree": photo.tree_id,
        "kind": photo.kind,
        "sha256": photo.sha256,
        "phash": photo.phash,
        "taken_at_ist": format_ist(photo.taken_at),
        "received_at_ist": format_ist(photo.received_at),
        "download_url": f"/api/trees/{photo.tree_id}/photos/{photo.id}/download/",
        "stump_detection": "stump detection: not checked" if photo.kind == Photo.Kind.STUMP else None,
        "flags": flags,
        "deduplicated": deduplicated,
    }


def _parse_point_from_data(data):
    lat_raw = data.get("lat")
    lng_raw = data.get("lng")
    if lat_raw in (None, "") and lng_raw in (None, ""):
        return None
    if lat_raw in (None, "") or lng_raw in (None, ""):
        raise ValueError("Both latitude and longitude are required when providing GPS.")
    lat_f = float(lat_raw)
    lng_f = float(lng_raw)
    if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lng_f <= 180.0):
        raise ValueError("GPS coordinates out of range.")
    return Point(lng_f, lat_f, srid=4326)


def _parse_taken_at(raw):
    if raw in (None, ""):
        return None
    parsed = parse_datetime(str(raw))
    if parsed is None:
        raise ValueError("Invalid taken_at timestamp.")
    return timezone.make_aware(parsed, timezone.utc) if timezone.is_naive(parsed) else parsed


class TreePhotoUploadView(APIView):
    """
    Upload standing, stump, or sapling photos linked to a Tree.
    Supports Idempotency-Key retries and server-side verification flags.
    """

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, tree_id: int):
        tree = get_object_or_404(Tree.objects.select_related("application"), pk=tree_id)
        app = tree.application
        if not _can_access_tree(request.user, app):
            raise Http404("Not found")

        kind = str(request.data.get("kind", Photo.Kind.STANDING)).strip()
        if kind not in {Photo.Kind.STANDING, Photo.Kind.STUMP, Photo.Kind.SAPLING}:
            return Response({"detail": "Invalid photo kind."}, status=status.HTTP_400_BAD_REQUEST)

        if kind == Photo.Kind.STANDING and request.user.role != User.Role.OFFICER:
            return Response(
                {"detail": "Only assigned officers can upload inspection standing photos."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if kind in {Photo.Kind.STUMP, Photo.Kind.SAPLING} and app.status not in {
            Application.Status.APPROVED,
            Application.Status.PROOF_RECEIVED,
            Application.Status.REPLANTING,
        }:
            return Response(
                {"detail": "Proof photos can only be uploaded after permit approval."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        idempotency_key = (
            request.headers.get("Idempotency-Key")
            or request.data.get("idempotency_key")
            or ""
        ).strip() or None

        if idempotency_key is not None:
            existing = Photo.objects.filter(idempotency_key=idempotency_key).first()
            if existing is not None:
                if existing.tree_id != tree.id or existing.uploaded_by_id != request.user.id:
                    return Response(
                        {"detail": "Idempotency-Key belongs to another resource."},
                        status=status.HTTP_409_CONFLICT,
                    )
                return Response(
                    _serialize_photo_response(existing, deduplicated=True),
                    status=status.HTTP_200_OK,
                )

        uploaded_file = request.FILES.get("file")
        max_mb = get_placeholder_setting("max_upload_size_mb", DEFAULT_MAX_UPLOAD_MB)
        try:
            validate_uploaded_photo(uploaded_file, max_size_mb=max_mb)
        except Exception as exc:
            detail = (
                exc.detail[0]
                if hasattr(exc, "detail") and isinstance(exc.detail, list)
                else str(exc)
            )
            return Response({"detail": str(detail)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            point = _parse_point_from_data(request.data)
            taken_at = _parse_taken_at(request.data.get("taken_at"))
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        claimed_tag_no = (
            str(request.data.get("claimed_tag_no"))
            if "claimed_tag_no" in request.data
            else None
        )
        sha256, phash = compute_photo_fingerprints(uploaded_file)

        try:
            with transaction.atomic():
                photo = Photo.objects.create(
                    tree=tree,
                    kind=kind,
                    file=uploaded_file,
                    point=point,
                    taken_at=taken_at,
                    sha256=sha256,
                    phash=phash,
                    idempotency_key=idempotency_key,
                    uploaded_by=request.user,
                )
                if kind in {Photo.Kind.STUMP, Photo.Kind.SAPLING}:
                    run_photo_checks(photo, claimed_tag_no=claimed_tag_no)

                AuditLog.objects.create(
                    actor=request.user,
                    action="photo_uploaded",
                    record=app.ref,
                    after={"photo_id": photo.id, "tree_id": tree.id, "kind": kind},
                )

                if kind == Photo.Kind.STUMP and app.status == Application.Status.APPROVED:
                    tagged_trees = app.trees.exclude(tag_no__isnull=True).exclude(tag_no="")
                    target_trees = tagged_trees if tagged_trees.exists() else app.trees.all()
                    all_have_stump = all(
                        t.photos.filter(kind=Photo.Kind.STUMP).exists() for t in target_trees
                    )
                    if target_trees.exists() and all_have_stump:
                        change_status(
                            app.id,
                            Application.Status.PROOF_RECEIVED,
                            request.user,
                            reason="Stump proof uploaded for tagged trees.",
                        )
        except IntegrityError:
            if idempotency_key is not None:
                existing = Photo.objects.filter(idempotency_key=idempotency_key).first()
                if existing is not None:
                    return Response(
                        _serialize_photo_response(existing, deduplicated=True),
                        status=status.HTTP_200_OK,
                    )
            raise

        return Response(_serialize_photo_response(photo), status=status.HTTP_201_CREATED)


class TreePhotoDownloadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, tree_id: int, photo_id: int):
        photo = get_object_or_404(
            Photo.objects.select_related("tree__application"),
            pk=photo_id,
            tree_id=tree_id,
        )
        if not _can_access_tree(request.user, photo.tree.application):
            raise Http404("Not found")
        if not photo.file:
            raise Http404("File missing")

        content_type, _ = mimetypes.guess_type(photo.file.name)
        response = FileResponse(
            photo.file.open("rb"),
            content_type=content_type or "image/jpeg",
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class FlagReviewView(APIView):
    """Officer or committee review of automated photo verification flags."""

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request, flag_id: int):
        flag = get_object_or_404(
            Flag.objects.select_related("photo__tree__application"),
            pk=flag_id,
        )
        app = flag.photo.tree.application
        if not _is_assigned_staff(request.user, app):
            raise Http404("Not found")

        new_state = str(request.data.get("state", "")).strip().lower()
        note = str(request.data.get("reason", "")).strip()
        if new_state not in {Flag.State.CONFIRMED, Flag.State.DISMISSED}:
            return Response(
                {"detail": "Flag state must be confirmed or dismissed."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            old_state = flag.state
            flag.state = new_state
            flag.reviewed_by = request.user
            flag.reviewed_at = timezone.now()
            flag.save(update_fields=["state", "reviewed_by", "reviewed_at"])
            AuditLog.objects.create(
                actor=request.user,
                action="flag_reviewed",
                record=app.ref,
                before={"flag_id": flag.id, "state": old_state},
                after={"flag_id": flag.id, "state": new_state},
                reason=note,
            )

        return Response(
            {
                "id": flag.id,
                "type": flag.type,
                "reason": flag.reason,
                "state": flag.state,
                "reviewed_by_name": request.user.name,
                "reviewed_at_ist": format_ist(flag.reviewed_at),
            },
            status=status.HTTP_200_OK,
        )


class TreeSaplingCreateView(APIView):
    """Record a replacement sapling and generate 3, 6, and 12 month checks."""

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request, tree_id: int):
        tree = get_object_or_404(Tree.objects.select_related("application"), pk=tree_id)
        app = tree.application
        if not _can_access_tree(request.user, app):
            raise Http404("Not found")
        if request.user.role not in {User.Role.APPLICANT, User.Role.OFFICER}:
            return Response(
                {"detail": "Only the applicant or assigned officer can record saplings."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if app.status not in {
            Application.Status.APPROVED,
            Application.Status.PROOF_RECEIVED,
            Application.Status.REPLANTING,
        }:
            return Response(
                {"detail": "Saplings can only be recorded after approval."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        species = str(request.data.get("species", "")).strip()
        if not species:
            return Response({"detail": "Sapling species is required."}, status=status.HTTP_400_BAD_REQUEST)

        planted_raw = request.data.get("planted_on")
        if planted_raw:
            planted_on = parse_date(str(planted_raw))
            if planted_on is None:
                return Response(
                    {"detail": "planted_on must be YYYY-MM-DD."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            planted_on = to_ist(timezone.now()).date()

        intervals_setting = Setting.objects.filter(key="sapling_check_months").first()
        intervals = (
            intervals_setting.value
            if intervals_setting and isinstance(intervals_setting.value, list)
            else [3, 6, 12]
        )

        with transaction.atomic():
            sapling = Sapling.objects.create(
                tree=tree,
                species=species,
                planted_on=planted_on,
            )
            checks = [
                SaplingCheck.objects.create(
                    sapling=sapling,
                    month_interval=int(m),
                    due_on=_add_months(planted_on, int(m)),
                )
                for m in intervals
            ]
            AuditLog.objects.create(
                actor=request.user,
                action="sapling_planted",
                record=app.ref,
                after={
                    "sapling_id": sapling.id,
                    "tree_id": tree.id,
                    "species": sapling.species,
                    "planted_on": sapling.planted_on.isoformat(),
                },
            )

        return Response(
            {
                "id": sapling.id,
                "tree": tree.id,
                "species": sapling.species,
                "planted_on": sapling.planted_on.isoformat(),
                "checks": [
                    {
                        "id": c.id,
                        "month_interval": c.month_interval,
                        "due_on": c.due_on.isoformat(),
                        "checked_on": None,
                        "alive": None,
                        "photo": None,
                    }
                    for c in checks
                ],
            },
            status=status.HTTP_201_CREATED,
        )


class SaplingCheckRecordView(APIView):
    """Officer records a 3, 6, or 12-month sapling survival check with optional photo."""

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def post(self, request, check_id: int):
        check = get_object_or_404(
            SaplingCheck.objects.select_related("sapling__tree__application"),
            pk=check_id,
        )
        tree = check.sapling.tree
        app = tree.application
        if not _can_access_tree(request.user, app):
            raise Http404("Not found")
        if request.user.role != User.Role.OFFICER:
            return Response(
                {"detail": "Only an assigned officer can record sapling checks."},
                status=status.HTTP_403_FORBIDDEN,
            )

        alive_raw = request.data.get("alive")
        if isinstance(alive_raw, bool):
            alive = alive_raw
        elif str(alive_raw).strip().lower() in {"true", "1", "yes"}:
            alive = True
        elif str(alive_raw).strip().lower() in {"false", "0", "no"}:
            alive = False
        else:
            return Response(
                {"detail": "alive (true or false) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        checked_raw = request.data.get("checked_on")
        if checked_raw:
            checked_on = parse_date(str(checked_raw))
            if checked_on is None:
                return Response(
                    {"detail": "checked_on must be YYYY-MM-DD."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            checked_on = to_ist(timezone.now()).date()

        photo_file = request.FILES.get("file")
        photo_obj = None
        if photo_file is not None:
            max_mb = get_placeholder_setting("max_upload_size_mb", DEFAULT_MAX_UPLOAD_MB)
            try:
                validate_uploaded_photo(photo_file, max_size_mb=max_mb)
                point = _parse_point_from_data(request.data)
                taken_at = _parse_taken_at(request.data.get("taken_at"))
            except Exception as exc:
                detail = (
                    exc.detail[0]
                    if hasattr(exc, "detail") and isinstance(exc.detail, list)
                    else str(exc)
                )
                return Response({"detail": str(detail)}, status=status.HTTP_400_BAD_REQUEST)
            sha256, phash = compute_photo_fingerprints(photo_file)

        with transaction.atomic():
            if photo_file is not None:
                photo_obj = Photo.objects.create(
                    tree=tree,
                    kind=Photo.Kind.SAPLING,
                    file=photo_file,
                    point=point,
                    taken_at=taken_at,
                    sha256=sha256,
                    phash=phash,
                    uploaded_by=request.user,
                )
                run_photo_checks(photo_obj, claimed_tag_no=None)

            check.checked_on = checked_on
            check.alive = alive
            if photo_obj is not None:
                check.photo = photo_obj
            check.save(update_fields=["checked_on", "alive", "photo"])

            AuditLog.objects.create(
                actor=request.user,
                action="sapling_check_recorded",
                record=app.ref,
                after={
                    "check_id": check.id,
                    "month_interval": check.month_interval,
                    "alive": alive,
                    "checked_on": checked_on.isoformat(),
                },
            )

        return Response(
            {
                "id": check.id,
                "month_interval": check.month_interval,
                "due_on": check.due_on.isoformat(),
                "checked_on": check.checked_on.isoformat(),
                "alive": check.alive,
                "photo": _serialize_photo_response(photo_obj) if photo_obj else None,
            },
            status=status.HTTP_200_OK,
        )
