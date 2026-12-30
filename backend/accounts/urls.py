from django.urls import path
from .views import (
    AdminAuditLogListView,
    AdminSettingListView,
    AdminSettingUpdateView,
    AdminUserDetailView,
    AdminUserListCreateView,
    CsrfCookieView,
    LoginView,
    LogoutView,
    MeView,
)

urlpatterns = [
    path("csrf/", CsrfCookieView.as_view(), name="auth-csrf"),
    path("login/", LoginView.as_view(), name="auth-login"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="auth-me"),
    path("admin/users/", AdminUserListCreateView.as_view(), name="admin-users"),
    path("admin/users/<int:user_id>/", AdminUserDetailView.as_view(), name="admin-user-detail"),
    path("admin/settings/", AdminSettingListView.as_view(), name="admin-settings"),
    path("admin/settings/<str:key>/", AdminSettingUpdateView.as_view(), name="admin-setting-update"),
    path("admin/audit-logs/", AdminAuditLogListView.as_view(), name="admin-audit-logs"),
]
