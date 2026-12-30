from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ApplicationConfigView, ApplicationViewSet

router = DefaultRouter()
router.register("applications", ApplicationViewSet, basename="application")

urlpatterns = [
    path("applications/config/", ApplicationConfigView.as_view(), name="application-config"),
    path("", include(router.urls)),
]
