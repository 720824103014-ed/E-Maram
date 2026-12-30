from django.urls import path
from .views import (
    FlagReviewView,
    SaplingCheckRecordView,
    TreePhotoDownloadView,
    TreePhotoUploadView,
    TreeSaplingCreateView,
)

urlpatterns = [
    path("trees/<int:tree_id>/photos/", TreePhotoUploadView.as_view(), name="tree-photo-upload"),
    path(
        "trees/<int:tree_id>/photos/<int:photo_id>/download/",
        TreePhotoDownloadView.as_view(),
        name="tree-photo-download",
    ),
    path("trees/<int:tree_id>/saplings/", TreeSaplingCreateView.as_view(), name="tree-sapling-create"),
    path("flags/<int:flag_id>/review/", FlagReviewView.as_view(), name="flag-review"),
    path(
        "sapling-checks/<int:check_id>/record/",
        SaplingCheckRecordView.as_view(),
        name="sapling-check-record",
    ),
]
