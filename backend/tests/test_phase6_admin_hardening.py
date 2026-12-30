import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import AuditLog, Setting, User


@pytest.fixture(autouse=True)
def reset_cache():
    cache.clear()


@pytest.fixture
def phase6_users(db):
    admin = User.objects.create_user(
        mobile="9960000005", name="Admin P6", password="AdminPassword!123", role=User.Role.ADMIN
    )
    officer = User.objects.create_user(
        mobile="9960000003", name="Officer P6", password="OfficerPassword!123", role=User.Role.OFFICER
    )
    Setting.objects.update_or_create(
        key="permit_validity_days",
        defaults={"value": 30, "description": "Placeholder validity", "is_placeholder": True},
    )
    return {"admin": admin, "officer": officer}


@pytest.mark.django_db
def test_login_rate_limit_blocks_repeated_failures(phase6_users):
    client = APIClient()
    for _ in range(5):
        res = client.post(
            "/api/auth/login/",
            {"mobile": "9960000003", "password": "wrong-password"},
            format="json",
        )
        assert res.status_code == 401

    locked = client.post(
        "/api/auth/login/",
        {"mobile": "9960000003", "password": "OfficerPassword!123"},
        format="json",
    )
    assert locked.status_code == 429


@pytest.mark.django_db
def test_admin_users_and_settings_require_admin_and_write_audit_log(phase6_users):
    client = APIClient()
    client.force_authenticate(user=phase6_users["officer"])
    assert client.get("/api/admin/users/").status_code == 403
    assert client.get("/api/admin/settings/").status_code == 403

    client.force_authenticate(user=phase6_users["admin"])
    create_res = client.post(
        "/api/admin/users/",
        {
            "name": "New Applicant",
            "mobile": "9960000099",
            "role": "applicant",
            "password": "StrongNewPass!123",
            "active": True,
        },
        format="json",
    )
    assert create_res.status_code == 201
    new_uid = create_res.json()["id"]

    patch_user = client.patch(
        f"/api/admin/users/{new_uid}/",
        {"active": False, "role": "officer"},
        format="json",
    )
    assert patch_user.status_code == 200
    assert patch_user.json()["active"] is False
    assert patch_user.json()["role"] == "officer"

    patch_setting = client.patch(
        "/api/admin/settings/permit_validity_days/",
        {"value": 45},
        format="json",
    )
    assert patch_setting.status_code == 200
    assert patch_setting.json()["value"] == 45
    assert AuditLog.objects.filter(record="SETTING:permit_validity_days").exists()
