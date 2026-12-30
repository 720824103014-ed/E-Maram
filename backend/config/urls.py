from django.contrib import admin
from django.urls import include, path

from accounts.views import (
    AdminAuditLogListView,
    AdminSettingListView,
    AdminSettingUpdateView,
    AdminUserDetailView,
    AdminUserListCreateView,
)
from .views import HealthView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", HealthView.as_view(), name="api-health"),
    path("api/auth/", include("accounts.urls")),
    path("api/admin/users/", AdminUserListCreateView.as_view(), name="api-admin-users"),
    path("api/admin/users/<int:user_id>/", AdminUserDetailView.as_view(), name="api-admin-user-detail"),
    path("api/admin/settings/", AdminSettingListView.as_view(), name="api-admin-settings"),
    path("api/admin/settings/<str:key>/", AdminSettingUpdateView.as_view(), name="api-admin-setting-update"),
    path("api/admin/audit-logs/", AdminAuditLogListView.as_view(), name="api-admin-audit-logs"),
    path("api/", include("cases.urls")),
    path("api/", include("inspections.urls")),
    path("api/", include("permits.urls")),
    path("api/", include("reports.urls")),
]
