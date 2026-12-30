from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .models import AuditLog, Setting, User
from .serializers import (
    AdminAuditLogSerializer,
    AdminUserCreateSerializer,
    AdminUserSerializer,
    AdminUserUpdateSerializer,
    LoginSerializer,
    SettingSerializer,
    UserSerializer,
)

MAX_FAILED_LOGINS = 5
LOGIN_LOCKOUT_SECONDS = 900


class LoginRateThrottle(AnonRateThrottle):
    scope = "login"


class IsAdminRole(permissions.BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.active and u.role == User.Role.ADMIN)


class CsrfCookieView(APIView):
    permission_classes = [permissions.AllowAny]

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({"detail": "CSRF cookie set"}, status=status.HTTP_200_OK)


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [LoginRateThrottle]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"detail": "Mobile and password are required.", "errors": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mobile = serializer.validated_data["mobile"].strip()
        password = serializer.validated_data["password"]
        fail_key = f"login_fail:{mobile}"
        failures = cache.get(fail_key, 0)
        if failures >= MAX_FAILED_LOGINS:
            return Response(
                {"detail": "Too many failed login attempts. Please wait and try again."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        user = authenticate(request, username=mobile, password=password)
        if user is None or not user.active:
            cache.set(fail_key, failures + 1, timeout=LOGIN_LOCKOUT_SECONDS)
            return Response(
                {"detail": "Invalid credentials or inactive account."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        cache.delete(fail_key)
        login(request, user)
        return Response({"user": UserSerializer(user).data}, status=status.HTTP_200_OK)


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response({"detail": "Logged out."}, status=status.HTTP_200_OK)


class MeView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response({"user": UserSerializer(request.user).data}, status=status.HTTP_200_OK)


class AdminUserListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        users = User.objects.all().order_by("id")
        return Response(
            {"results": AdminUserSerializer(users, many=True).data},
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = AdminUserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            user = User.objects.create_user(
                mobile=data["mobile"],
                name=data["name"],
                password=data["password"],
                role=data["role"],
                active=data["active"],
                is_staff=(data["role"] == User.Role.ADMIN),
            )
            AuditLog.objects.create(
                actor=request.user,
                action="admin_user_created",
                record=f"USER:{user.id}",
                after={"mobile": user.mobile, "role": user.role, "active": user.active},
            )
        return Response(AdminUserSerializer(user).data, status=status.HTTP_201_CREATED)


class AdminUserDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def patch(self, request, user_id: int):
        target = get_object_or_404(User, pk=user_id)
        serializer = AdminUserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if target.id == request.user.id and (
            data.get("active") is False or (data.get("role") and data["role"] != User.Role.ADMIN)
        ):
            return Response(
                {"detail": "You cannot deactivate or demote your own admin account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        before = {"name": target.name, "role": target.role, "active": target.active}
        with transaction.atomic():
            if "name" in data:
                target.name = data["name"].strip()
            if "role" in data:
                target.role = data["role"]
                target.is_staff = data["role"] == User.Role.ADMIN
            if "active" in data:
                target.active = data["active"]
            if "password" in data:
                target.set_password(data["password"])
            target.save()

            after = {"name": target.name, "role": target.role, "active": target.active}
            AuditLog.objects.create(
                actor=request.user,
                action="admin_user_updated",
                record=f"USER:{target.id}",
                before=before,
                after=after,
            )

        return Response(AdminUserSerializer(target).data, status=status.HTTP_200_OK)


class AdminSettingListView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        settings_qs = Setting.objects.all().order_by("key")
        return Response(
            {"results": SettingSerializer(settings_qs, many=True).data},
            status=status.HTTP_200_OK,
        )


class AdminSettingUpdateView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def patch(self, request, key: str):
        setting = get_object_or_404(Setting, key=key)
        if "value" not in request.data:
            return Response(
                {"detail": "Setting value is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        before = {"value": setting.value, "description": setting.description}
        with transaction.atomic():
            setting.value = request.data["value"]
            if "description" in request.data:
                setting.description = str(request.data["description"])
            setting.save()
            AuditLog.objects.create(
                actor=request.user,
                action="admin_setting_updated",
                record=f"SETTING:{setting.key}",
                before=before,
                after={"value": setting.value, "description": setting.description},
            )
        return Response(SettingSerializer(setting).data, status=status.HTTP_200_OK)


class AdminAuditLogListView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        logs = AuditLog.objects.select_related("actor").all()[:100]
        return Response(
            {"results": AdminAuditLogSerializer(logs, many=True).data},
            status=status.HTTP_200_OK,
        )
