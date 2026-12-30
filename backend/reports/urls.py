from django.urls import path
from .views import (
    DashboardExportView,
    DashboardView,
    PublicReportCreateView,
    PublicVerifiedReportListView,
    StaffReportHandleView,
    StaffReportListView,
    StaffReportPhotoView,
)

urlpatterns = [
    path("reports/", PublicReportCreateView.as_view(), name="public-report-create"),
    path("reports/public/", PublicVerifiedReportListView.as_view(), name="public-report-list"),
    path("reports/staff/", StaffReportListView.as_view(), name="staff-report-list"),
    path("reports/<int:report_id>/photo/", StaffReportPhotoView.as_view(), name="staff-report-photo"),
    path("reports/<int:report_id>/handle/", StaffReportHandleView.as_view(), name="staff-report-handle"),
    path("dashboard/", DashboardView.as_view(), name="staff-dashboard"),
    path("dashboard/export/", DashboardExportView.as_view(), name="staff-dashboard-export"),
]
