import json
import mimetypes
from decimal import Decimal, InvalidOperation

from django.contrib.gis.geos import Point
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import AuditLog, User
from inspections.models import Inspection, Photo
from inspections.utils import compute_photo_fingerprints, validate_uploaded_photo
from permits.models import Decision, Permit
from permits.services import create_permit_for_application
from .models import Application, Document, Tree
from .permissions import IsCaseParty
from .serializers import (
    ApplicationAdminLimitedSerializer,
    ApplicationSerializer,
    ApplicationWriteSerializer,
    DEFAULT_LAND_CATEGORIES,
    DEFAULT_MAX_UPLOAD_MB,
    DEFAULT_REPLANTING_RATIO,
    DEFAULT_REQUIRED_DOCUMENTS,
    DocumentSerializer,
    get_placeholder_setting,
    suggest_land_category,
)
from .services import change_status
from .validators import validate_uploaded_document


class ApplicationConfigView(APIView):
    """Return editable placeholder settings needed by the application & inspection forms."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(
            {
                "required_documents": get_placeholder_setting(
                    "required_documents", DEFAULT_REQUIRED_DOCUMENTS
                ),
                "max_upload_size_mb": get_placeholder_setting(
                    "max_upload_size_mb", DEFAULT_MAX_UPLOAD_MB
                ),
                "land_categories": get_placeholder_setting(
                    "land_categories", DEFAULT_LAND_CATEGORIES
                ),
                "replanting_ratio": get_placeholder_setting(
                    "replanting_ratio", DEFAULT_REPLANTING_RATIO
                ),
                "allowed_mime_types": ["image/jpeg", "image/png", "application/pdf"],
                "is_placeholder": True,
            },
            status=status.HTTP_200_OK,
        )


class ApplicationViewSet(viewsets.ModelViewSet):
    """
    Application CRUD + draft editing + submit + land check + inspection + decision + permit.
    Enforces strict server-side role and ownership checks (404 for unauthorized cases).
    """

    permission_classes = [permissions.IsAuthenticated, IsCaseParty]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.request.user.role == "admin":
            return ApplicationAdminLimitedSerializer
        if self.action in {"create", "partial_update"}:
            return ApplicationWriteSerializer
        return ApplicationSerializer

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated or not user.active:
            return Application.objects.none()

        qs = (
            Application.objects.select_related("parcel", "applicant", "permit")
            .prefetch_related(
                "trees__photos__flags__reviewed_by",
                "trees__saplings__checks__photo",
                "tree_blocks",
                "documents",
                "inspections__officer",
                "decisions__by",
            )
            .all()
        )
        if user.role == "applicant":
            return qs.filter(applicant=user)
        if user.role in {"officer", "committee"}:
            return qs.filter(assigned_users=user).exclude(applicant=user)
        if user.role == "admin":
            return qs
        return Application.objects.none()

    def _require_editable_owner(self, request, application):
        if request.user.role != "applicant" or application.applicant_id != request.user.id:
            return Response(
                {"detail": "Only the applicant who owns this application can modify it."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if application.status not in {Application.Status.DRAFT, Application.Status.SENT_BACK}:
            return Response(
                {"detail": "Only draft or sent-back applications can be edited."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return None

    def create(self, request, *args, **kwargs):
        if request.user.role != "applicant":
            return Response(
                {"detail": "Only applicants can create applications."},
                status=status.HTTP_403_FORBIDDEN,
            )
        write_serializer = ApplicationWriteSerializer(
            data=request.data, context={"request": request}
        )
        write_serializer.is_valid(raise_exception=True)
        application = write_serializer.save()
        return Response(
            ApplicationSerializer(application, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request, *args, **kwargs):
        application = self.get_object()
        error_res = self._require_editable_owner(request, application)
        if error_res is not None:
            return error_res

        write_serializer = ApplicationWriteSerializer(
            instance=application,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        write_serializer.is_valid(raise_exception=True)
        updated = write_serializer.save()
        return Response(
            ApplicationSerializer(updated, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        return Response(
            {"detail": "Applications cannot be deleted."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        application = self.get_object()
        error_res = self._require_editable_owner(request, application)
        if error_res is not None:
            return error_res

        errors = {}
        parcel = application.parcel
        if not parcel.village.strip():
            errors["village"] = "Village is required."
        if not parcel.survey_no.strip():
            errors["survey_no"] = "Survey number is required."
        if parcel.location is None:
            errors["location"] = "Map pin location is required."
        if not application.reason.strip():
            errors["reason"] = "Reason for cutting is required."
        if not application.trees.exists() and not application.tree_blocks.exists():
            errors["trees"] = "Add at least one single tree or one tree block."

        required_docs = get_placeholder_setting(
            "required_documents", DEFAULT_REQUIRED_DOCUMENTS
        )
        uploaded_types = set(application.documents.values_list("type", flat=True))
        missing_docs = [doc_type for doc_type in required_docs if doc_type not in uploaded_types]
        if missing_docs:
            errors["documents"] = f"Missing required documents: {', '.join(missing_docs)}."

        if errors:
            return Response(
                {"detail": "Please complete all required fields before submitting.", "errors": errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not parcel.suggested_category:
            parcel.suggested_category = suggest_land_category(parcel)
            parcel.save(update_fields=["suggested_category"])

        if not application.assigned_users.exists():
            staff_users = User.objects.filter(
                role__in=[User.Role.OFFICER, User.Role.COMMITTEE], active=True
            ).exclude(pk=application.applicant_id)
            if staff_users.exists():
                application.assigned_users.add(*staff_users)

        note = str(request.data.get("note", "")).strip()
        updated = change_status(
            application.id,
            Application.Status.SUBMITTED,
            request.user,
            reason=note,
        )
        updated.refresh_from_db()
        return Response(
            ApplicationSerializer(updated, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="land")
    def confirm_land(self, request, pk=None):
        application = self.get_object()
        if request.user.role != User.Role.OFFICER or application.applicant_id == request.user.id:
            return Response(
                {"detail": "Only an assigned officer (not the applicant) can confirm land."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if application.status != Application.Status.SUBMITTED:
            return Response(
                {"detail": "Land category can only be confirmed when application is submitted."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        action_type = str(request.data.get("action", "confirm")).strip().lower()
        reason = str(request.data.get("reason", "")).strip()

        if action_type == "send_back":
            if not reason:
                return Response(
                    {"detail": "A reason is required to send the application back."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            updated = change_status(
                application.id,
                Application.Status.SENT_BACK,
                request.user,
                reason=reason,
            )
            return Response(
                ApplicationSerializer(updated, context={"request": request}).data,
                status=status.HTTP_200_OK,
            )

        category = str(request.data.get("category", "")).strip()
        if not category:
            return Response(
                {"detail": "Confirmed land category is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        parcel = application.parcel
        suggested = suggest_land_category(parcel)
        if category != suggested and not reason:
            return Response(
                {"detail": "A reason is required when changing the suggested land category."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            parcel.suggested_category = suggested
            parcel.category = category
            parcel.category_reason = reason
            parcel.category_confirmed_by = request.user
            parcel.category_confirmed_at = timezone.now()
            parcel.save(
                update_fields=[
                    "suggested_category",
                    "category",
                    "category_reason",
                    "category_confirmed_by",
                    "category_confirmed_at",
                ]
            )
            updated = change_status(
                application.id,
                Application.Status.LAND_CONFIRMED,
                request.user,
                reason=reason or f"Confirmed suggested category: {category}",
            )

        return Response(
            ApplicationSerializer(updated, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="inspection")
    def record_inspection(self, request, pk=None):
        application = self.get_object()
        if request.user.role != User.Role.OFFICER or application.applicant_id == request.user.id:
            return Response(
                {"detail": "Only an assigned officer (not the applicant) can record inspections."},
                status=status.HTTP_403_FORBIDDEN,
            )

        idempotency_key = (
            request.headers.get("Idempotency-Key")
            or request.data.get("idempotency_key")
            or ""
        ).strip() or None

        if idempotency_key is not None:
            existing_insp = Inspection.objects.filter(idempotency_key=idempotency_key).first()
            if existing_insp is not None:
                if (
                    existing_insp.application_id != application.id
                    or existing_insp.officer_id != request.user.id
                ):
                    return Response(
                        {"detail": "Idempotency-Key belongs to another inspection."},
                        status=status.HTTP_409_CONFLICT,
                    )
                payload = ApplicationSerializer(application, context={"request": request}).data
                payload["deduplicated"] = True
                return Response(payload, status=status.HTTP_200_OK)

        if application.status != Application.Status.LAND_CONFIRMED:
            return Response(
                {"detail": "Land category must be confirmed before inspection can be recorded."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        action_type = str(request.data.get("action", "inspect")).strip().lower()
        reason = str(request.data.get("reason", "")).strip()
        advice = str(request.data.get("advice", "")).strip()

        if action_type == "send_back":
            if not reason:
                return Response(
                    {"detail": "A reason is required to send the application back."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            updated = change_status(
                application.id,
                Application.Status.SENT_BACK,
                request.user,
                reason=reason,
            )
            return Response(
                ApplicationSerializer(updated, context={"request": request}).data,
                status=status.HTTP_200_OK,
            )

        raw_trees = request.data.get("trees", [])
        if isinstance(raw_trees, str):
            try:
                raw_trees = json.loads(raw_trees)
            except ValueError:
                return Response(
                    {"detail": "Invalid trees JSON format."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if not isinstance(raw_trees, list) or len(raw_trees) == 0:
            return Response(
                {"detail": "At least one tagged tree with girth, GPS, and photo is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        visited_at = timezone.now()
        if request.data.get("visited_at"):
            parsed_visited = parse_datetime(str(request.data.get("visited_at")))
            if parsed_visited is None:
                return Response(
                    {"detail": "Invalid visited_at timestamp."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            visited_at = (
                timezone.make_aware(parsed_visited, timezone.utc)
                if timezone.is_naive(parsed_visited)
                else parsed_visited
            )

        max_mb = get_placeholder_setting("max_upload_size_mb", DEFAULT_MAX_UPLOAD_MB)
        seen_tags = set()
        parsed_entries = []

        for idx, item in enumerate(raw_trees):
            if not isinstance(item, dict):
                return Response(
                    {"detail": f"Tree entry {idx + 1} is invalid."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            tag_no = str(item.get("tag_no", "")).strip()
            species = str(item.get("species", "")).strip()
            if not tag_no:
                return Response(
                    {"detail": f"Tree {idx + 1}: unique tag number is required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if tag_no in seen_tags:
                return Response(
                    {"detail": f"Duplicate tag number '{tag_no}' in inspection submission."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            seen_tags.add(tag_no)

            if not species:
                return Response(
                    {"detail": f"Tree {tag_no}: species is required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                girth = Decimal(str(item.get("girth_cm", "")))
                if girth <= 0:
                    raise ValueError()
            except (InvalidOperation, ValueError):
                return Response(
                    {"detail": f"Tree {tag_no}: girth_cm must be greater than 0."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                lat_f = float(item.get("lat"))
                lng_f = float(item.get("lng"))
                if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lng_f <= 180.0):
                    raise ValueError()
                point = Point(lng_f, lat_f, srid=4326)
            except (TypeError, ValueError):
                return Response(
                    {"detail": f"Tree {tag_no}: valid GPS latitude and longitude are required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            tree_id = item.get("id") or item.get("tree_id")
            existing_tree = None
            if tree_id:
                existing_tree = Tree.objects.filter(pk=tree_id, application=application).first()
                if existing_tree is None:
                    return Response(
                        {"detail": f"Tree {tree_id} does not belong to this application."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            conflict_qs = Tree.objects.filter(tag_no=tag_no)
            if existing_tree is not None:
                conflict_qs = conflict_qs.exclude(pk=existing_tree.pk)
            if conflict_qs.exists():
                return Response(
                    {"detail": f"Tag number '{tag_no}' is already in use and cannot be reused."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            photo_file = request.FILES.get(f"photo_{idx}") or request.FILES.get(f"photo_{tag_no}")
            has_existing_photo = (
                existing_tree is not None
                and existing_tree.photos.filter(kind=Photo.Kind.STANDING).exists()
            )
            if photo_file is None and not has_existing_photo:
                return Response(
                    {"detail": f"Tree {tag_no}: a standing tree photo is required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            sha256 = ""
            phash = ""
            if photo_file is not None:
                try:
                    validate_uploaded_photo(photo_file, max_size_mb=max_mb)
                except Exception as exc:
                    detail = exc.detail[0] if hasattr(exc, "detail") and isinstance(exc.detail, list) else str(exc)
                    return Response({"detail": str(detail)}, status=status.HTTP_400_BAD_REQUEST)
                sha256, phash = compute_photo_fingerprints(photo_file)

            parsed_entries.append(
                {
                    "existing_tree": existing_tree,
                    "tag_no": tag_no,
                    "species": species,
                    "girth_cm": girth,
                    "point": point,
                    "photo_file": photo_file,
                    "sha256": sha256,
                    "phash": phash,
                }
            )

        try:
            with transaction.atomic():
                for idx, entry in enumerate(parsed_entries):
                    tree_obj = entry["existing_tree"]
                    if tree_obj is None:
                        tree_obj = Tree.objects.create(
                            application=application,
                            tag_no=entry["tag_no"],
                            species=entry["species"],
                            girth_cm=entry["girth_cm"],
                            point=entry["point"],
                        )
                    else:
                        tree_obj.tag_no = entry["tag_no"]
                        tree_obj.species = entry["species"]
                        tree_obj.girth_cm = entry["girth_cm"]
                        tree_obj.point = entry["point"]
                        tree_obj.save(update_fields=["tag_no", "species", "girth_cm", "point"])

                    if entry["photo_file"] is not None:
                        photo_idem = (
                            f"{idempotency_key}:standing:{idx}" if idempotency_key else None
                        )
                        Photo.objects.create(
                            tree=tree_obj,
                            kind=Photo.Kind.STANDING,
                            file=entry["photo_file"],
                            point=entry["point"],
                            taken_at=visited_at,
                            sha256=entry["sha256"],
                            phash=entry["phash"],
                            idempotency_key=photo_idem,
                            uploaded_by=request.user,
                        )

                Inspection.objects.create(
                    application=application,
                    officer=request.user,
                    visited_at=visited_at,
                    advice=advice,
                    idempotency_key=idempotency_key,
                )
                updated = change_status(
                    application.id,
                    Application.Status.INSPECTED,
                    request.user,
                    reason=advice,
                )
        except IntegrityError:
            if idempotency_key is not None:
                existing_insp = Inspection.objects.filter(idempotency_key=idempotency_key).first()
                if existing_insp is not None and existing_insp.application_id == application.id:
                    application.refresh_from_db()
                    payload = ApplicationSerializer(application, context={"request": request}).data
                    payload["deduplicated"] = True
                    return Response(payload, status=status.HTTP_200_OK)
            raise

        payload = ApplicationSerializer(updated, context={"request": request}).data
        payload["deduplicated"] = False
        return Response(payload, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="decision")
    def decide(self, request, pk=None):
        application = self.get_object()
        if request.user.role != User.Role.COMMITTEE or application.applicant_id == request.user.id:
            return Response(
                {"detail": "Only an assigned committee member (not the applicant) can decide."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if application.status != Application.Status.INSPECTED:
            return Response(
                {"detail": "Inspection must be completed before committee decision."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        result = str(request.data.get("result", "")).strip().lower()
        reason = str(request.data.get("reason", "")).strip()
        if result not in {
            Decision.Result.APPROVED,
            Decision.Result.REJECTED,
            Decision.Result.SENT_BACK,
        }:
            return Response(
                {"detail": "Decision result must be approved, rejected, or sent_back."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not reason:
            return Response(
                {"detail": "A reason is required for every committee decision."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        conditions = request.data.get("conditions") or {}
        if not isinstance(conditions, dict):
            return Response(
                {"detail": "Conditions must be a JSON object."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if result == Decision.Result.APPROVED:
            if "replacement_count" not in conditions or conditions["replacement_count"] in (None, ""):
                ratio = int(get_placeholder_setting("replanting_ratio", DEFAULT_REPLANTING_RATIO))
                tree_total = application.trees.count() + sum(
                    b.count for b in application.tree_blocks.all()
                )
                conditions["replacement_count"] = max(1, tree_total) * ratio
            else:
                try:
                    rep = int(conditions["replacement_count"])
                    if rep < 0:
                        raise ValueError()
                    conditions["replacement_count"] = rep
                except (TypeError, ValueError):
                    return Response(
                        {"detail": "replacement_count must be a non-negative integer."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        base_url = request.build_absolute_uri("/").rstrip("/")
        with transaction.atomic():
            decision = Decision.objects.create(
                application=application,
                result=result,
                reason=reason,
                conditions=conditions,
                by=request.user,
            )
            updated = change_status(application.id, result, request.user, reason=reason)
            if result == Decision.Result.APPROVED:
                create_permit_for_application(updated, decision, base_url=base_url)

        updated.refresh_from_db()
        return Response(
            ApplicationSerializer(updated, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"], url_path="permit")
    def download_permit(self, request, pk=None):
        if request.user.role == User.Role.ADMIN:
            raise Http404("Not found")
        application = self.get_object()
        permit = getattr(application, "permit", None)
        if permit is None or not permit.pdf_file:
            raise Http404("Permit not issued")

        response = FileResponse(
            permit.pdf_file.open("rb"),
            content_type="application/pdf",
            as_attachment=True,
            filename=f"{permit.number}.pdf",
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @action(detail=True, methods=["post"], url_path="permit/cancel")
    def cancel_permit(self, request, pk=None):
        application = self.get_object()
        if request.user.role != User.Role.COMMITTEE or application.applicant_id == request.user.id:
            return Response(
                {"detail": "Only an assigned committee member can cancel a permit."},
                status=status.HTTP_403_FORBIDDEN,
            )
        permit = getattr(application, "permit", None)
        if permit is None:
            raise Http404("Permit not found")

        reason = str(request.data.get("reason", "")).strip()
        if not reason:
            return Response(
                {"detail": "A reason is required to cancel a permit."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if permit.status != Permit.Status.VALID:
            return Response(
                {"detail": "Only a valid permit can be cancelled."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            old_status = permit.status
            permit.status = Permit.Status.CANCELLED
            permit.save(update_fields=["status"])
            AuditLog.objects.create(
                actor=request.user,
                action="permit_cancelled",
                record=application.ref,
                before={"permit_status": old_status},
                after={"permit_status": permit.status},
                reason=reason,
            )

        application.refresh_from_db()
        return Response(
            ApplicationSerializer(application, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="replanting")
    def start_replanting(self, request, pk=None):
        application = self.get_object()
        if request.user.role != User.Role.OFFICER or application.applicant_id == request.user.id:
            return Response(
                {"detail": "Only an assigned officer can start replanting monitoring."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if application.status != Application.Status.PROOF_RECEIVED:
            return Response(
                {"detail": "Stump proof must be received before moving to replanting."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        updated = change_status(
            application.id,
            Application.Status.REPLANTING,
            request.user,
            reason=str(request.data.get("reason", "")).strip(),
        )
        return Response(
            ApplicationSerializer(updated, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="close")
    def close_case(self, request, pk=None):
        application = self.get_object()
        if (
            request.user.role not in {User.Role.OFFICER, User.Role.COMMITTEE}
            or application.applicant_id == request.user.id
        ):
            return Response(
                {"detail": "Only assigned officer or committee can close a case."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if application.status != Application.Status.REPLANTING:
            return Response(
                {"detail": "Case must be in replanting status before closing."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        incomplete_checks = application.trees.filter(
            saplings__checks__checked_on__isnull=True
        ).exists()
        if incomplete_checks:
            return Response(
                {"detail": "Complete all scheduled sapling checks before closing the case."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        updated = change_status(
            application.id,
            Application.Status.CLOSED,
            request.user,
            reason=str(request.data.get("reason", "")).strip(),
        )
        return Response(
            ApplicationSerializer(updated, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="documents")
    def upload_document(self, request, pk=None):
        application = self.get_object()
        error_res = self._require_editable_owner(request, application)
        if error_res is not None:
            return error_res

        doc_type = str(request.data.get("type", "")).strip()
        uploaded_file = request.FILES.get("file")
        if not doc_type:
            return Response(
                {"detail": "Document type is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        max_mb = get_placeholder_setting("max_upload_size_mb", DEFAULT_MAX_UPLOAD_MB)
        try:
            validate_uploaded_document(uploaded_file, max_size_mb=max_mb)
        except Exception as exc:
            detail = exc.detail[0] if hasattr(exc, "detail") and isinstance(exc.detail, list) else str(exc)
            return Response({"detail": str(detail)}, status=status.HTTP_400_BAD_REQUEST)

        doc = Document.objects.create(
            application=application,
            type=doc_type,
            file=uploaded_file,
            uploaded_by=request.user,
        )
        AuditLog.objects.create(
            actor=request.user,
            action="document_uploaded",
            record=application.ref,
            after={"document_id": doc.id, "type": doc.type},
        )
        return Response(DocumentSerializer(doc).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["delete"], url_path=r"documents/(?P<doc_id>\d+)")
    def delete_document(self, request, pk=None, doc_id=None):
        application = self.get_object()
        error_res = self._require_editable_owner(request, application)
        if error_res is not None:
            return error_res

        doc = get_object_or_404(Document, pk=doc_id, application=application)
        doc_info = {"document_id": doc.id, "type": doc.type}
        if doc.file:
            doc.file.delete(save=False)
        doc.delete()
        AuditLog.objects.create(
            actor=request.user,
            action="document_deleted",
            record=application.ref,
            before=doc_info,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get"], url_path=r"documents/(?P<doc_id>\d+)/download")
    def download_document(self, request, pk=None, doc_id=None):
        if request.user.role == "admin":
            raise Http404("Not found")
        application = self.get_object()
        doc = get_object_or_404(Document, pk=doc_id, application=application)
        if not doc.file:
            raise Http404("File missing")

        content_type, _ = mimetypes.guess_type(doc.file.name)
        response = FileResponse(
            doc.file.open("rb"),
            content_type=content_type or "application/octet-stream",
            as_attachment=True,
            filename=doc.file.name.split("/")[-1],
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response
