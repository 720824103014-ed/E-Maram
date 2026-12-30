from django.contrib import admin
from .models import Decision, Permit


@admin.register(Decision)
class DecisionAdmin(admin.ModelAdmin):
    list_display = ["application", "result", "by", "at"]
    readonly_fields = ["application", "result", "reason", "conditions", "by", "at"]

    def has_change_permission(self, request, obj=None):
        return False


admin.site.register(Permit)
