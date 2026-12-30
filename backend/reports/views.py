from collections import Counter
import csv
import mimetypes
import statistics
import uuid

from django.contrib.gis.geos import Point
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from accounts.models import AuditLog, User
from cases.models import Application
from cases.serializers import DEFAULT_MAX_UPLOAD_MB, get_placeholder_setting
from config.timeutils import format_ist, to_ist
from inspections.models import Flag, SaplingCheck
from inspections.utils import validate_uploaded_photo
from .models import Report

STAFF_ROLES = {User.Role.OFFICER, User.Role.COMMITTEE, User.Role.ADMIN}


class PublicReportThrottle(AnonRateThrottle):
    scope = "public_report"


class IsStaffRole(permissions.BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.active and u.role in STAFF_ROLES)


class PublicReportCreateView(APIView):
    """
    Public illegal-cutting report submission (rate-limited, no login, reporter private).
    Saved with status='pending_review' and never published until reviewed by staff.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [PublicReportThrottle]
    parser_classes = [FormParser, MultiPartParser, JSONParser]

    def post(self, request):
        details = str(request.data.get("details", "")).strip()
        if not details:
            return Response(
                {"detail": "Report details are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            lat_f = float(request.data.get("lat"))
            lng_f = float(request.data.get("lng"))
            if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lng_f <= 180.0):
                raise ValueError()
            point = Point(lng_f, lat_f, srid=4326)
        except (TypeError, ValueError):
            return Response(
                {"detail": "Valid latitude and longitude coordinates are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        photo_file = request.FILES.get("photo")
        if photo_file is not None:
            max_mb = get_placeholder_setting("max_upload_size_mb", DEFAULT_MAX_UPLOAD_MB)
            try:
                validate_uploaded_photo(photo_file, max_size_mb=max_mb)
            except Exception as exc:
                detail = (
                    exc.detail[0]
                    if hasattr(exc, "detail") and isinstance(exc.detail, list)
                    else str(exc)
                )
                return Response({"detail": str(detail)}, status=status.HTTP_400_BAD_REQUEST)

        ref = f"EM-RPT-{uuid.uuid4().hex[:8].upper()}"
        with transaction.atomic():
            report = Report.objects.create(
                ref=ref,
                point=point,
                details=details,
                photo=photo_file,
                status=Report.Status.PENDING_REVIEW,
            )
            AuditLog.objects.create(
                actor=None,
                action="public_report_submitted",
                record=report.ref,
                after={"status": report.status},
            )

        return Response(
            {"ref": report.ref, "status": report.status},
            status=status.HTTP_201_CREATED,
        )


class PublicVerifiedReportListView(APIView):
    """Public list of verified reports only (never pending_review or dismissed; no reporter PII)."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        verified = Report.objects.filter(status=Report.Status.VERIFIED).order_by("-created_at", "-id")
        items = [
            {
                "ref": r.ref,
                "lat": round(r.point.y, 6),
                "lng": round(r.point.x, 6),
                "details": r.details,
                "status": r.status,
                "created_at_ist": format_ist(r.created_at),
            }
            for r in verified
        ]
        return Response({"results": items}, status=status.HTTP_200_OK)


class StaffReportListView(APIView):
    """Staff list of all public reports for review."""

    permission_classes = [permissions.IsAuthenticated, IsStaffRole]

    def get(self, request):
        reports = Report.objects.select_related("reviewed_by").all()
        items = [
            {
                "id": r.id,
                "ref": r.ref,
                "lat": round(r.point.y, 6),
                "lng": round(r.point.x, 6),
                "details": r.details,
                "status": r.status,
                "action_notes": r.action_notes,
                "reviewed_by_name": r.reviewed_by.name if r.reviewed_by else None,
                "photo_url": f"/api/reports/{r.id}/photo/" if r.photo else None,
                "created_at_ist": format_ist(r.created_at),
            }
            for r in reports
        ]
        return Response({"results": items}, status=status.HTTP_200_OK)


class StaffReportPhotoView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStaffRole]

    def get(self, request, report_id: int):
        report = get_object_or_404(Report, pk=report_id)
        if not report.photo:
            raise Http404("Photo missing")
        content_type, _ = mimetypes.guess_type(report.photo.name)
        response = FileResponse(
            report.photo.open("rb"),
            content_type=content_type or "image/jpeg",
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class StaffReportHandleView(APIView):
    """Staff review of a public report: mark verified or dismissed with action notes."""

    permission_classes = [permissions.IsAuthenticated, IsStaffRole]
    parser_classes = [JSONParser]

    def post(self, request, report_id: int):
        report = get_object_or_404(Report, pk=report_id)
        new_status = str(request.data.get("status", "")).strip().lower()
        notes = str(request.data.get("action_notes", "")).strip()

        if new_status not in {Report.Status.VERIFIED, Report.Status.DISMISSED}:
            return Response(
                {"detail": "Status must be verified or dismissed."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not notes:
            return Response(
                {"detail": "Action notes are required when handling a report."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            old_status = report.status
            report.status = new_status
            report.reviewed_by = request.user
            report.action_notes = notes
            report.save(update_fields=["status", "reviewed_by", "action_notes"])
            AuditLog.objects.create(
                actor=request.user,
                action="report_handled",
                record=report.ref,
                before={"status": old_status},
                after={"status": new_status},
                reason=notes,
            )

        return Response(
            {
                "id": report.id,
                "ref": report.ref,
                "status": report.status,
                "action_notes": report.action_notes,
                "reviewed_by_name": request.user.name,
            },
            status=status.HTTP_200_OK,
        )


def _dashboard_apps_queryset(request):
    include_sample = request.query_params.get("include_sample", "true").lower() != "false"
    qs = Application.objects.select_related("parcel").prefetch_related(
        "trees", "tree_blocks", "decisions"
    )
    if not include_sample:
        qs = qs.filter(is_sample=False)
    return qs, include_sample


class DashboardView(APIView):
    """Staff dashboard counts and drill-down case lists matching database records."""

    permission_classes = [permissions.IsAuthenticated, IsStaffRole]

    def get(self, request):
        apps_qs, include_sample = _dashboard_apps_queryset(request)
        apps = list(apps_qs)
        app_ids = [a.id for a in apps]

        pending_statuses = {
            Application.Status.SUBMITTED,
            Application.Status.LAND_CONFIRMED,
            Application.Status.INSPECTED,
            Application.Status.SENT_BACK,
        }
        pending_apps = [a for a in apps if a.status in pending_statuses]

        decision_durations = []
        for a in apps:
            if a.submitted_at is not None:
                decisions = list(a.decisions.all())
                if decisions:
                    earliest = min(decisions, key=lambda d: (d.at, d.id))
                    days = (earliest.at - a.submitted_at).total_seconds() / 86400.0
                    decision_durations.append(max(0.0, days))

        median_days = (
            round(statistics.median(decision_durations), 2) if decision_durations else None
        )

        open_flags_qs = (
            Flag.objects.filter(
                state=Flag.State.OPEN,
                photo__tree__application_id__in=app_ids,
            )
            .select_related("photo__tree__application")
            .order_by("created_at", "id")
        )
        open_flags_list = [
            {
                "id": f.id,
                "type": f.type,
                "reason": f.reason,
                "application_id": f.photo.tree.application_id,
                "application_ref": f.photo.tree.application.ref,
                "tree_tag": f.photo.tree.tag_no,
            }
            for f in open_flags_qs
        ]

        today_ist = to_ist(timezone.now()).date()
        due_checks_qs = (
            SaplingCheck.objects.filter(
                checked_on__isnull=True,
                due_on__lte=today_ist,
                sapling__tree__application_id__in=app_ids,
            )
            .select_related("sapling__tree__application")
            .order_by("due_on", "id")
        )
        checks_due_list = [
            {
                "id": c.id,
                "month_interval": c.month_interval,
                "due_on": c.due_on.isoformat(),
                "application_id": c.sapling.tree.application_id,
                "application_ref": c.sapling.tree.application.ref,
                "tree_tag": c.sapling.tree.tag_no,
            }
            for c in due_checks_qs
        ]

        checked_qs = SaplingCheck.objects.filter(
            checked_on__isnull=False,
            sapling__tree__application_id__in=app_ids,
        )
        checked_count = checked_qs.count()
        alive_count = checked_qs.filter(alive=True).count()
        survival_pct = (
            round((alive_count * 100.0) / checked_count, 1) if checked_count > 0 else None
        )

        month_counts = Counter()
        for a in apps:
            dt = a.submitted_at or a.created_at
            month_counts[to_ist(dt).strftime("%Y-%m")] += 1

        cases_by_month = [
            {"month": m, "count": month_counts[m]} for m in sorted(month_counts.keys())
        ]

        pending_reports_count = Report.objects.filter(status=Report.Status.PENDING_REVIEW).count()

        return Response(
            {
                "includes_sample": include_sample,
                "sample_cases_count": sum(1 for a in apps if a.is_sample),
                "real_cases_count": sum(1 for a in apps if not a.is_sample),
                "total_cases": len(apps),
                "pending_cases": len(pending_apps),
                "pending_cases_list": [
                    {
                        "id": a.id,
                        "ref": a.ref,
                        "status": a.status,
                        "village": a.parcel.village,
                        "is_sample": a.is_sample,
                        "submitted_at_ist": format_ist(a.submitted_at),
                    }
                    for a in pending_apps
                ],
                "median_decision_days": median_days,
                "decided_cases_count": len(decision_durations),
                "open_flags": len(open_flags_list),
                "open_flags_list": open_flags_list,
                "sapling_checks_due": len(checks_due_list),
                "checks_due_list": checks_due_list,
                "sapling_survival": {
                    "checked": checked_count,
                    "alive": alive_count,
                    "percentage": survival_pct,
                },
                "pending_reports": pending_reports_count,
                "cases_by_month": cases_by_month,
            },
            status=status.HTTP_200_OK,
        )


class DashboardExportView(APIView):
    """Export permitted application summary fields as CSV (no personal data or survey numbers)."""

    permission_classes = [permissions.IsAuthenticated, IsStaffRole]

    def get(self, request):
        apps_qs, _ = _dashboard_apps_queryset(request)
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="emaram-summary-export.csv"'
        response["X-Content-Type-Options"] = "nosniff"

        writer = csv.writer(response)
        writer.writerow(
            [
                "ref",
                "status",
                "village",
                "land_category",
                "total_trees_count",
                "submitted_at_ist",
                "decision_result",
                "is_sample",
            ]
        )

        for app in apps_qs:
            decisions = list(app.decisions.all())
            latest_decision = max(decisions, key=lambda d: (d.at, d.id)) if decisions else None
            total_trees = app.trees.count() + sum(b.count for b in app.tree_blocks.all())
            writer.writerow(
                [
                    app.ref,
                    app.status,
                    app.parcel.village,
                    app.parcel.category or app.parcel.suggested_category or "",
                    total_trees,
                    format_ist(app.submitted_at) or "",
                    latest_decision.result if latest_decision else "",
                    "SAMPLE" if app.is_sample else "REAL",
                ]
            )
        return response
