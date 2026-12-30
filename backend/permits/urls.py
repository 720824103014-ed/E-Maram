from django.urls import path
from .views import PublicPermitVerifyView

urlpatterns = [
    path("verify/<str:token>/", PublicPermitVerifyView.as_view(), name="public-permit-verify"),
]
