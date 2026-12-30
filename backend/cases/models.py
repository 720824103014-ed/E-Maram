import uuid
from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models


def generate_application_ref() -> str:
    """Generate a unique, never-reused application reference."""
    return f"EM-{uuid.uuid4().hex[:10].upper()}"


class LandParcel(models.Model):
    village = models.CharField(max_length=150)
    survey_no = models.CharField(max_length=100)
    boundary = gis_models.PolygonField(srid=4326, null=True, blank=True)
    location = gis_models.PointField(srid=4326, null=True, blank=True)
    suggested_category = models.CharField(max_length=100, blank=True, default="")
    category = models.CharField(max_length=100, blank=True, default="")
    category_reason = models.TextField(blank=True, default="")
    category_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="confirmed_parcels",
    )
    category_confirmed_at = models.DateTimeField(null=True, blank=True)
    source = models.CharField(max_length=100, default="applicant_input")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.village} / {self.survey_no}"


class Application(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        LAND_CONFIRMED = "land_confirmed", "Land category confirmed"
        SENT_BACK = "sent_back", "Sent back"
        INSPECTED = "inspected", "Inspected"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        PROOF_RECEIVED = "proof_received", "Cutting proof received"
        REPLANTING = "replanting", "Replanting checks"
        CLOSED = "closed", "Closed"

    ref = models.CharField(max_length=50, unique=True, default=generate_application_ref)
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="applications",
    )
    parcel = models.ForeignKey(
        LandParcel,
        on_delete=models.PROTECT,
        related_name="applications",
    )
    reason = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    assigned_users = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="assigned_applications",
    )
    is_sample = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.ref} ({self.status})"


class Tree(models.Model):
    application = models.ForeignKey(
        Application,
        on_delete=models.CASCADE,
        related_name="trees",
    )
    tag_no = models.CharField(max_length=64, unique=True, null=True, blank=True)
    species = models.CharField(max_length=120)
    girth_cm = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    point = gis_models.PointField(srid=4326, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.tag_no or 'UNTAGGED'} - {self.species}"


class TreeBlock(models.Model):
    application = models.ForeignKey(
        Application,
        on_delete=models.CASCADE,
        related_name="tree_blocks",
    )
    species = models.CharField(max_length=120)
    count = models.PositiveIntegerField()
    area = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.species} x {self.count}"


class Document(models.Model):
    application = models.ForeignKey(
        Application,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    type = models.CharField(max_length=64)
    file = models.FileField(upload_to="documents/%Y/%m/")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_documents",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.type} for {self.application.ref}"
