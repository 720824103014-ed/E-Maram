from django.contrib.gis.geos import Point
from django.db import transaction
from rest_framework import serializers

from accounts.models import AuditLog, Setting
from config.timeutils import format_ist
from inspections.models import Flag, Inspection, Photo, Sapling, SaplingCheck
from permits.models import Decision, Permit
from .models import Application, Document, LandParcel, Tree, TreeBlock


DEFAULT_REQUIRED_DOCUMENTS = ["ownership_patta", "chitta_adangal", "id_proof"]
DEFAULT_MAX_UPLOAD_MB = 5
DEFAULT_LAND_CATEGORIES = [
    "private_patta_placeholder",
    "hill_area_placeholder",
    "private_forest_placeholder",
    "plantation_placeholder",
    "government_poramboke_placeholder",
]
DEFAULT_REPLANTING_RATIO = 10


def suggest_land_category(parcel: LandParcel) -> str:
    """Return existing suggestion or derive a placeholder suggestion from sample parcel text."""
    if parcel.suggested_category:
        return parcel.suggested_category
    text = f"{parcel.village} {parcel.survey_no}".lower()
    if "hill" in text or "pechiparai" in text or "kodayar" in text:
        return "hill_area_placeholder"
    if "forest" in text:
        return "private_forest_placeholder"
    if "rubber" in text or "estate" in text or "plantation" in text:
        return "plantation_placeholder"
    return "private_patta_placeholder"


def get_placeholder_setting(key: str, default):
    setting = Setting.objects.filter(key=key).first()
    return setting.value if setting is not None else default


def _point_to_lat_lng(point):
    if not point:
        return None, None
    return round(point.y, 6), round(point.x, 6)


def _make_point(lat, lng):
    if lat is None or lng is None or lat == "" or lng == "":
        return None
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        raise serializers.ValidationError("Latitude and longitude must be valid numbers.")
    if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lng_f <= 180.0):
        raise serializers.ValidationError("Coordinates are out of valid range.")
    return Point(lng_f, lat_f, srid=4326)


class LandParcelSerializer(serializers.ModelSerializer):
    lat = serializers.SerializerMethodField()
    lng = serializers.SerializerMethodField()
    suggested_category = serializers.SerializerMethodField()
    category_confirmed_by_name = serializers.SerializerMethodField()
    category_confirmed_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = LandParcel
        fields = [
            "id",
            "village",
            "survey_no",
            "lat",
            "lng",
            "suggested_category",
            "category",
            "category_reason",
            "category_confirmed_by_name",
            "category_confirmed_at",
            "category_confirmed_at_ist",
            "source",
        ]

    def get_lat(self, obj):
        lat, _ = _point_to_lat_lng(obj.location)
        return lat

    def get_lng(self, obj):
        _, lng = _point_to_lat_lng(obj.location)
        return lng

    def get_suggested_category(self, obj):
        return suggest_land_category(obj)

    def get_category_confirmed_by_name(self, obj):
        return obj.category_confirmed_by.name if obj.category_confirmed_by else None

    def get_category_confirmed_at_ist(self, obj):
        return format_ist(obj.category_confirmed_at)


class FlagSerializer(serializers.ModelSerializer):
    reviewed_by_name = serializers.SerializerMethodField()
    reviewed_at_ist = serializers.SerializerMethodField()
    created_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = Flag
        fields = [
            "id",
            "type",
            "reason",
            "state",
            "reviewed_by_name",
            "reviewed_at_ist",
            "created_at_ist",
        ]

    def get_reviewed_by_name(self, obj):
        return obj.reviewed_by.name if obj.reviewed_by else None

    def get_reviewed_at_ist(self, obj):
        return format_ist(obj.reviewed_at)

    def get_created_at_ist(self, obj):
        return format_ist(obj.created_at)


class PhotoSummarySerializer(serializers.ModelSerializer):
    lat = serializers.SerializerMethodField()
    lng = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()
    taken_at_ist = serializers.SerializerMethodField()
    received_at_ist = serializers.SerializerMethodField()
    flags = FlagSerializer(many=True, read_only=True)
    stump_detection = serializers.SerializerMethodField()

    class Meta:
        model = Photo
        fields = [
            "id",
            "tree",
            "kind",
            "lat",
            "lng",
            "taken_at",
            "taken_at_ist",
            "received_at",
            "received_at_ist",
            "sha256",
            "phash",
            "download_url",
            "stump_detection",
            "flags",
        ]

    def get_lat(self, obj):
        lat, _ = _point_to_lat_lng(obj.point)
        return lat

    def get_lng(self, obj):
        _, lng = _point_to_lat_lng(obj.point)
        return lng

    def get_download_url(self, obj):
        return f"/api/trees/{obj.tree_id}/photos/{obj.id}/download/"

    def get_taken_at_ist(self, obj):
        return format_ist(obj.taken_at)

    def get_received_at_ist(self, obj):
        return format_ist(obj.received_at)

    def get_stump_detection(self, obj):
        if obj.kind == Photo.Kind.STUMP:
            return "stump detection: not checked"
        return None


class SaplingCheckSerializer(serializers.ModelSerializer):
    photo = PhotoSummarySerializer(read_only=True)

    class Meta:
        model = SaplingCheck
        fields = ["id", "month_interval", "due_on", "checked_on", "alive", "photo"]


class SaplingSerializer(serializers.ModelSerializer):
    checks = SaplingCheckSerializer(many=True, read_only=True)

    class Meta:
        model = Sapling
        fields = ["id", "tree", "species", "planted_on", "checks"]


class TreeSerializer(serializers.ModelSerializer):
    lat = serializers.SerializerMethodField()
    lng = serializers.SerializerMethodField()
    photos = PhotoSummarySerializer(many=True, read_only=True)
    saplings = SaplingSerializer(many=True, read_only=True)

    class Meta:
        model = Tree
        fields = ["id", "tag_no", "species", "girth_cm", "lat", "lng", "photos", "saplings"]

    def get_lat(self, obj):
        lat, _ = _point_to_lat_lng(obj.point)
        return lat

    def get_lng(self, obj):
        _, lng = _point_to_lat_lng(obj.point)
        return lng


class TreeBlockSerializer(serializers.ModelSerializer):
    class Meta:
        model = TreeBlock
        fields = ["id", "species", "count", "area"]


class DocumentSerializer(serializers.ModelSerializer):
    filename = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()
    uploaded_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = ["id", "type", "filename", "download_url", "uploaded_at", "uploaded_at_ist"]

    def get_filename(self, obj):
        return obj.file.name.split("/")[-1] if obj.file else ""

    def get_download_url(self, obj):
        return f"/api/applications/{obj.application_id}/documents/{obj.id}/download/"

    def get_uploaded_at_ist(self, obj):
        return format_ist(obj.uploaded_at)


class AuditTimelineSerializer(serializers.ModelSerializer):
    at_ist = serializers.SerializerMethodField()
    actor_role = serializers.SerializerMethodField()
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = ["id", "action", "before", "after", "reason", "at", "at_ist", "actor_role", "actor_name"]

    def get_at_ist(self, obj):
        return format_ist(obj.at)

    def get_actor_role(self, obj):
        return obj.actor.role if obj.actor else None

    def get_actor_name(self, obj):
        return obj.actor.name if obj.actor else None


class InspectionSerializer(serializers.ModelSerializer):
    officer_name = serializers.SerializerMethodField()
    visited_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = Inspection
        fields = ["id", "officer", "officer_name", "visited_at", "visited_at_ist", "advice"]

    def get_officer_name(self, obj):
        return obj.officer.name if obj.officer else None

    def get_visited_at_ist(self, obj):
        return format_ist(obj.visited_at)


class DecisionSerializer(serializers.ModelSerializer):
    by_name = serializers.SerializerMethodField()
    at_ist = serializers.SerializerMethodField()

    class Meta:
        model = Decision
        fields = ["id", "result", "reason", "conditions", "by", "by_name", "at", "at_ist"]

    def get_by_name(self, obj):
        return obj.by.name if obj.by else None

    def get_at_ist(self, obj):
        return format_ist(obj.at)


class PermitSummarySerializer(serializers.ModelSerializer):
    valid_until_ist = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()
    verify_path = serializers.SerializerMethodField()

    class Meta:
        model = Permit
        fields = [
            "id",
            "number",
            "token",
            "status",
            "valid_until",
            "valid_until_ist",
            "download_url",
            "verify_path",
        ]

    def get_valid_until_ist(self, obj):
        return format_ist(obj.valid_until)

    def get_download_url(self, obj):
        return f"/api/applications/{obj.application_id}/permit/"

    def get_verify_path(self, obj):
        return f"/verify/{obj.token}"


class ApplicationSerializer(serializers.ModelSerializer):
    applicant_name = serializers.SerializerMethodField()
    parcel = LandParcelSerializer(read_only=True)
    trees = TreeSerializer(many=True, read_only=True)
    tree_blocks = TreeBlockSerializer(many=True, read_only=True)
    documents = DocumentSerializer(many=True, read_only=True)
    inspections = InspectionSerializer(many=True, read_only=True)
    decisions = DecisionSerializer(many=True, read_only=True)
    permit = PermitSummarySerializer(read_only=True)
    total_trees_count = serializers.SerializerMethodField()
    timeline = serializers.SerializerMethodField()
    created_at_ist = serializers.SerializerMethodField()
    updated_at_ist = serializers.SerializerMethodField()
    submitted_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = Application
        fields = [
            "id",
            "ref",
            "applicant",
            "applicant_name",
            "parcel",
            "reason",
            "status",
            "is_sample",
            "trees",
            "tree_blocks",
            "documents",
            "inspections",
            "decisions",
            "permit",
            "total_trees_count",
            "timeline",
            "created_at",
            "created_at_ist",
            "updated_at",
            "updated_at_ist",
            "submitted_at",
            "submitted_at_ist",
        ]
        read_only_fields = fields

    def get_applicant_name(self, obj):
        return obj.applicant.name if obj.applicant else None

    def get_total_trees_count(self, obj):
        single = obj.trees.count()
        blocks = sum(b.count for b in obj.tree_blocks.all())
        return single + blocks

    def get_timeline(self, obj):
        logs = AuditLog.objects.filter(record=obj.ref).select_related("actor").order_by("at", "id")
        return AuditTimelineSerializer(logs, many=True).data

    def get_created_at_ist(self, obj):
        return format_ist(obj.created_at)

    def get_updated_at_ist(self, obj):
        return format_ist(obj.updated_at)

    def get_submitted_at_ist(self, obj):
        return format_ist(obj.submitted_at)


class ApplicationAdminLimitedSerializer(serializers.ModelSerializer):
    created_at_ist = serializers.SerializerMethodField()
    submitted_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = Application
        fields = [
            "id",
            "ref",
            "status",
            "is_sample",
            "created_at",
            "created_at_ist",
            "submitted_at",
            "submitted_at_ist",
        ]
        read_only_fields = fields

    def get_created_at_ist(self, obj):
        return format_ist(obj.created_at)

    def get_submitted_at_ist(self, obj):
        return format_ist(obj.submitted_at)


class ParcelInputSerializer(serializers.Serializer):
    village = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    survey_no = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    lat = serializers.FloatField(required=False, allow_null=True)
    lng = serializers.FloatField(required=False, allow_null=True)


class TreeInputSerializer(serializers.Serializer):
    species = serializers.CharField(max_length=120)
    girth_cm = serializers.DecimalField(max_digits=7, decimal_places=2, required=False, allow_null=True)
    lat = serializers.FloatField(required=False, allow_null=True)
    lng = serializers.FloatField(required=False, allow_null=True)

    def validate_species(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Species is required.")
        return cleaned

    def validate_girth_cm(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError("Girth must be greater than 0.")
        return value


class TreeBlockInputSerializer(serializers.Serializer):
    species = serializers.CharField(max_length=120)
    count = serializers.IntegerField(min_value=1)
    area = serializers.DecimalField(max_digits=10, decimal_places=2)

    def validate_species(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Species is required.")
        return cleaned

    def validate_area(self, value):
        if value <= 0:
            raise serializers.ValidationError("Area must be greater than 0.")
        return value


class ApplicationWriteSerializer(serializers.Serializer):
    parcel = ParcelInputSerializer(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    trees = TreeInputSerializer(many=True, required=False)
    tree_blocks = TreeBlockInputSerializer(many=True, required=False)

    def validate(self, attrs):
        parcel = attrs.get("parcel")
        if parcel is not None:
            lat = parcel.get("lat")
            lng = parcel.get("lng")
            if (lat is None) ^ (lng is None):
                raise serializers.ValidationError(
                    {"parcel": "Both latitude and longitude are required when setting a map pin."}
                )
            if lat is not None and lng is not None:
                _make_point(lat, lng)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        user = self.context["request"].user
        parcel_data = validated_data.get("parcel") or {}
        point = _make_point(parcel_data.get("lat"), parcel_data.get("lng"))
        parcel = LandParcel.objects.create(
            village=parcel_data.get("village", "").strip(),
            survey_no=parcel_data.get("survey_no", "").strip(),
            location=point,
            source="applicant_input",
        )
        application = Application.objects.create(
            applicant=user,
            parcel=parcel,
            reason=validated_data.get("reason", "").strip(),
            status=Application.Status.DRAFT,
        )
        self._replace_trees_and_blocks(application, validated_data)
        AuditLog.objects.create(
            actor=user,
            action="draft_created",
            record=application.ref,
            before=None,
            after={"status": application.status},
        )
        return application

    @transaction.atomic
    def update(self, instance, validated_data):
        if "parcel" in validated_data:
            parcel_data = validated_data["parcel"]
            parcel = instance.parcel
            if "village" in parcel_data:
                parcel.village = parcel_data["village"].strip()
            if "survey_no" in parcel_data:
                parcel.survey_no = parcel_data["survey_no"].strip()
            if "lat" in parcel_data or "lng" in parcel_data:
                parcel.location = _make_point(parcel_data.get("lat"), parcel_data.get("lng"))
            parcel.save()

        if "reason" in validated_data:
            instance.reason = validated_data["reason"].strip()
            instance.save(update_fields=["reason", "updated_at"])

        self._replace_trees_and_blocks(instance, validated_data)
        return instance

    def _replace_trees_and_blocks(self, application, validated_data):
        if "trees" in validated_data:
            application.trees.all().delete()
            for item in validated_data["trees"]:
                Tree.objects.create(
                    application=application,
                    species=item["species"].strip(),
                    girth_cm=item.get("girth_cm"),
                    point=_make_point(item.get("lat"), item.get("lng")),
                )

        if "tree_blocks" in validated_data:
            application.tree_blocks.all().delete()
            for item in validated_data["tree_blocks"]:
                TreeBlock.objects.create(
                    application=application,
                    species=item["species"].strip(),
                    count=item["count"],
                    area=item["area"],
                )
