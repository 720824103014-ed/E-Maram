from django.contrib import admin
from .models import AuditLog, Setting, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ["mobile", "name", "role", "active", "created_at"]
    list_filter = ["role", "active"]
    search_fields = ["mobile", "name"]


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ["at", "actor", "action", "record"]
    readonly_fields = ["actor", "action", "record", "before", "after", "reason", "at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Setting)
class SettingAdmin(admin.ModelAdmin):
    list_display = ["key", "is_placeholder", "updated_at"]
    list_filter = ["is_placeholder"]
    search_fields = ["key"]
