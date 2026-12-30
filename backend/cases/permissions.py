from rest_framework import permissions


class IsCaseParty(permissions.BasePermission):
    """
    Object-level permission enforcing ownership/assignment on Application records.
    """

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated or not user.active:
            return False
        if user.role == "applicant":
            return obj.applicant_id == user.id
        if user.role in {"officer", "committee"}:
            return obj.assigned_users.filter(id=user.id).exists() and obj.applicant_id != user.id
        if user.role == "admin":
            return request.method in permissions.SAFE_METHODS
        return False
