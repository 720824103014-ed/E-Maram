from django.conf import settings
from django.db import models


class Decision(models.Model):
    class Result(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        SENT_BACK = "sent_back", "Sent back"

    application = models.ForeignKey(
        "cases.Application",
        on_delete=models.CASCADE,
        related_name="decisions",
    )
    result = models.CharField(max_length=20, choices=Result.choices)
    reason = models.TextField()
    conditions = models.JSONField(default=dict, blank=True)
    by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="decisions",
    )
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Decision records are immutable and cannot be overwritten")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.application.ref}: {self.result}"


class Permit(models.Model):
    class Status(models.TextChoices):
        VALID = "valid", "Valid"
        EXPIRED = "expired", "Expired"
        CANCELLED = "cancelled", "Cancelled"

    application = models.OneToOneField(
        "cases.Application",
        on_delete=models.CASCADE,
        related_name="permit",
    )
    number = models.CharField(max_length=50, unique=True)
    token = models.CharField(max_length=64, unique=True, db_index=True)
    valid_until = models.DateTimeField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.VALID)
    pdf_file = models.FileField(upload_to="permits/%Y/%m/", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.number} ({self.status})"
