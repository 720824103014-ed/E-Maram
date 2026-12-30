from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models


class Inspection(models.Model):
    application = models.ForeignKey(
        "cases.Application",
        on_delete=models.CASCADE,
        related_name="inspections",
    )
    officer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inspections",
    )
    visited_at = models.DateTimeField()
    advice = models.TextField(blank=True, default="")
    idempotency_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-visited_at", "-id"]

    def __str__(self):
        return f"Inspection {self.application.ref} by {self.officer_id}"


class Photo(models.Model):
    class Kind(models.TextChoices):
        STANDING = "standing", "Standing"
        STUMP = "stump", "Stump"
        SAPLING = "sapling", "Sapling"

    tree = models.ForeignKey(
        "cases.Tree",
        on_delete=models.CASCADE,
        related_name="photos",
    )
    kind = models.CharField(max_length=30, choices=Kind.choices)
    file = models.ImageField(upload_to="photos/%Y/%m/")
    point = gis_models.PointField(srid=4326, null=True, blank=True)
    taken_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    sha256 = models.CharField(max_length=64, db_index=True)
    phash = models.CharField(max_length=64, blank=True, default="", db_index=True)
    idempotency_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_photos",
    )

    def __str__(self):
        return f"{self.kind} photo for {self.tree_id}"


class Flag(models.Model):
    class State(models.TextChoices):
        OPEN = "open", "Open"
        CONFIRMED = "confirmed", "Confirmed"
        DISMISSED = "dismissed", "Dismissed"

    photo = models.ForeignKey(
        Photo,
        on_delete=models.CASCADE,
        related_name="flags",
    )
    type = models.CharField(max_length=64)
    reason = models.TextField()
    state = models.CharField(max_length=30, choices=State.choices, default=State.OPEN)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reviewed_flags",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.type} ({self.state})"


class Sapling(models.Model):
    tree = models.ForeignKey(
        "cases.Tree",
        on_delete=models.CASCADE,
        related_name="saplings",
    )
    species = models.CharField(max_length=120)
    planted_on = models.DateField()

    def __str__(self):
        return f"Sapling {self.species} for tree {self.tree_id}"


class SaplingCheck(models.Model):
    sapling = models.ForeignKey(
        Sapling,
        on_delete=models.CASCADE,
        related_name="checks",
    )
    month_interval = models.PositiveSmallIntegerField(
        choices=[(3, "3 months"), (6, "6 months"), (12, "12 months")]
    )
    due_on = models.DateField()
    checked_on = models.DateField(null=True, blank=True)
    alive = models.BooleanField(null=True, blank=True)
    photo = models.ForeignKey(
        Photo,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sapling_checks",
    )

    class Meta:
        ordering = ["due_on", "id"]

    def __str__(self):
        return f"{self.month_interval}m check for sapling {self.sapling_id}"
