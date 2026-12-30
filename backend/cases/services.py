from django.db import transaction
from django.utils import timezone

from accounts.models import AuditLog
from .models import Application

ALLOWED_TRANSITIONS = {
    "draft": {"submitted"},
    "submitted": {"land_confirmed", "sent_back"},
    "sent_back": {"submitted"},
    "land_confirmed": {"inspected", "sent_back"},
    "inspected": {"approved", "rejected", "sent_back"},
    "approved": {"proof_received"},
    "proof_received": {"replanting"},
    "replanting": {"closed"},
}

ALLOWED_ROLE_TRANSITIONS = {
    ("draft", "submitted"): {"applicant"},
    ("sent_back", "submitted"): {"applicant"},
    ("submitted", "land_confirmed"): {"officer"},
    ("submitted", "sent_back"): {"officer"},
    ("land_confirmed", "inspected"): {"officer"},
    ("land_confirmed", "sent_back"): {"officer"},
    ("inspected", "approved"): {"committee"},
    ("inspected", "rejected"): {"committee"},
    ("inspected", "sent_back"): {"committee"},
    ("approved", "proof_received"): {"applicant", "officer"},
    ("proof_received", "replanting"): {"officer"},
    ("replanting", "closed"): {"officer", "committee"},
}


def change_status(application_id: int, new_status: str, user, reason: str = "") -> Application:
    """
    Transition an Application's status inside a locked transaction, enforcing
    allowed state order, user role, party ownership, self-action prohibition,
    mandatory reasons for rejection/send-back, and AuditLog recording.
    """
    if user is None or not user.is_authenticated or not user.active:
        raise PermissionError("Active authenticated user required.")

    clean_reason = (reason or "").strip()

    with transaction.atomic():
        application = Application.objects.select_for_update().get(pk=application_id)
        old_status = application.status

        if new_status not in ALLOWED_TRANSITIONS.get(old_status, set()):
            raise ValueError("This status transition is not allowed.")

        allowed_roles = ALLOWED_ROLE_TRANSITIONS.get((old_status, new_status), set())
        if user.role not in allowed_roles:
            raise PermissionError("Your role cannot perform this status change.")

        if user.role in {"officer", "committee"} and application.applicant_id == user.id:
            raise PermissionError("Officers and committee members cannot act on their own application.")

        if user.role == "applicant" and application.applicant_id != user.id:
            raise PermissionError("You can only act on your own application.")

        if user.role in {"officer", "committee"} and not application.assigned_users.filter(id=user.id).exists():
            raise PermissionError("You are not assigned to this application.")

        if new_status in {"rejected", "sent_back"} and not clean_reason:
            raise ValueError("A reason is required when rejecting or sending back an application.")

        application.status = new_status
        update_fields = ["status", "updated_at"]
        if new_status == Application.Status.SUBMITTED and application.submitted_at is None:
            application.submitted_at = timezone.now()
            update_fields.append("submitted_at")
        application.save(update_fields=update_fields)

        AuditLog.objects.create(
            actor=user,
            action="status_change",
            record=application.ref,
            before={"status": old_status},
            after={"status": new_status},
            reason=clean_reason,
        )
        return application
