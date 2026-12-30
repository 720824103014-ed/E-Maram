from django.http import Http404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from config.timeutils import format_ist
from .models import Permit


class PublicPermitVerifyView(APIView):
    """
    Public QR verification endpoint (no login).
    Exposes ONLY status, permit number, validity, village, and tree count.
    Never leaks applicant name, phone, survey number, documents, or coordinates.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request, token: str):
        permit = (
            Permit.objects.select_related("application__parcel")
            .prefetch_related("application__trees", "application__tree_blocks")
            .filter(token=token)
            .first()
        )
        if permit is None:
            return Response(
                {"status": "unknown", "detail": "Permit not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        effective_status = permit.status
        if effective_status == Permit.Status.VALID and permit.valid_until < timezone.now():
            effective_status = Permit.Status.EXPIRED

        app = permit.application
        tree_count = app.trees.count() + sum(b.count for b in app.tree_blocks.all())

        return Response(
            {
                "status": effective_status,
                "permit_number": permit.number,
                "valid_until": permit.valid_until,
                "valid_until_ist": format_ist(permit.valid_until),
                "village": app.parcel.village,
                "tree_count": tree_count,
                "is_sample": app.is_sample,
            },
            status=status.HTTP_200_OK,
        )
