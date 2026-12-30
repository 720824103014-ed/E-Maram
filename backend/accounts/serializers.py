from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from config.timeutils import format_ist
from .models import AuditLog, Setting, User


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "name", "mobile", "role", "active"]
        read_only_fields = fields


class LoginSerializer(serializers.Serializer):
    mobile = serializers.CharField(max_length=20)
    password = serializers.CharField(write_only=True)


class AdminUserSerializer(serializers.ModelSerializer):
    created_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "name", "mobile", "role", "active", "created_at_ist"]
        read_only_fields = ["id", "created_at_ist"]

    def get_created_at_ist(self, obj):
        return format_ist(obj.created_at)


class AdminUserCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    mobile = serializers.CharField(max_length=20)
    role = serializers.ChoiceField(choices=User.Role.choices)
    password = serializers.CharField(write_only=True, min_length=8)
    active = serializers.BooleanField(default=True)

    def validate_mobile(self, value):
        cleaned = value.strip()
        if User.objects.filter(mobile=cleaned).exists():
            raise serializers.ValidationError("A user with this mobile number already exists.")
        return cleaned

    def validate_password(self, value):
        validate_password(value)
        return value


class AdminUserUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False)
    role = serializers.ChoiceField(choices=User.Role.choices, required=False)
    active = serializers.BooleanField(required=False)
    password = serializers.CharField(write_only=True, min_length=8, required=False, allow_blank=False)

    def validate_password(self, value):
        validate_password(value)
        return value


class SettingSerializer(serializers.ModelSerializer):
    updated_at_ist = serializers.SerializerMethodField()

    class Meta:
        model = Setting
        fields = ["id", "key", "value", "description", "is_placeholder", "updated_at_ist"]
        read_only_fields = ["id", "key", "is_placeholder", "updated_at_ist"]

    def get_updated_at_ist(self, obj):
        return format_ist(obj.updated_at)


class AdminAuditLogSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()
    actor_role = serializers.SerializerMethodField()
    at_ist = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = ["id", "actor_name", "actor_role", "action", "record", "before", "after", "reason", "at_ist"]

    def get_actor_name(self, obj):
        return obj.actor.name if obj.actor else None

    def get_actor_role(self, obj):
        return obj.actor.role if obj.actor else None

    def get_at_ist(self, obj):
        return format_ist(obj.at)
