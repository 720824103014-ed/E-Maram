from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models


class Report(models.Model):
    class Status(models.TextChoices):
        PENDING_REVIEW = "pending_review", "Pending review"
        VERIFIED = "verified", "Verified"
        DISMISSED = "dismissed", "Dismissed"

    ref = models.CharField(max_length=50, unique=True)
    point = gis_models.PointField(srid=4326)
    details = models.TextField()
    photo = models.ImageField(upload_to="reports/%Y/%m/", null=True, blank=True)
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING_REVIEW,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reviewed_reports",
    )
    action_notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.ref} ({self.status})"
