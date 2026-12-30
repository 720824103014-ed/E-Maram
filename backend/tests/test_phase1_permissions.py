import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.core.management.base import CommandError
from rest_framework.test import APIClient

from accounts.models import AuditLog, Setting, User
from cases.models import Application, LandParcel
from cases.services import change_status


@pytest.fixture
def users(db):
    applicant_a = User.objects.create_user(
        mobile="9111111111", name="Applicant A", password="pass-a-123", role=User.Role.APPLICANT
    )
    applicant_b = User.objects.create_user(
        mobile="9222222222", name="Applicant B", password="pass-b-123", role=User.Role.APPLICANT
    )
    officer_1 = User.objects.create_user(
        mobile="9333333333", name="Officer 1", password="pass-o-123", role=User.Role.OFFICER
    )
    officer_2 = User.objects.create_user(
        mobile="9444444444", name="Officer 2", password="pass-o2-123", role=User.Role.OFFICER
    )
    committee_1 = User.objects.create_user(
        mobile="9555555555", name="Committee 1", password="pass-c-123", role=User.Role.COMMITTEE
    )
    admin_1 = User.objects.create_user(
        mobile="9666666666", name="Admin 1", password="pass-ad-123", role=User.Role.ADMIN
    )
    return {
        "applicant_a": applicant_a,
        "applicant_b": applicant_b,
        "officer_1": officer_1,
        "officer_2": officer_2,
        "committee_1": committee_1,
        "admin_1": admin_1,
    }


@pytest.fixture
def sample_cases(db, users):
    parcel_a = LandParcel.objects.create(
        village="SAMPLE Village A",
        survey_no="10/1",
        location=Point(77.43, 8.18, srid=4326),
        source="test",
    )
    parcel_b = LandParcel.objects.create(
        village="SAMPLE Village B",
        survey_no="20/2",
        location=Point(77.20, 8.31, srid=4326),
        source="test",
    )
    case_a = Application.objects.create(
        ref="SAMPLE-TEST-A",
        applicant=users["applicant_a"],
        parcel=parcel_a,
        reason="Dead tree",
        status=Application.Status.SUBMITTED,
        is_sample=True,
    )
    case_a.assigned_users.add(users["officer_1"], users["committee_1"])

    case_b = Application.objects.create(
        ref="SAMPLE-TEST-B",
        applicant=users["applicant_b"],
        parcel=parcel_b,
        reason="Leaning branch",
        status=Application.Status.DRAFT,
        is_sample=True,
    )
    return {"case_a": case_a, "case_b": case_b}


@pytest.mark.django_db
def test_health_endpoint_ok():
    client = APIClient()
    response = client.get("/api/health/")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.django_db
def test_unauthenticated_returns_401():
    client = APIClient()
    assert client.get("/api/applications/").status_code == 401
    assert client.get("/api/auth/me/").status_code == 401


@pytest.mark.django_db
def test_session_login_with_csrf(users):
    client = APIClient(enforce_csrf_checks=True)
    csrf_res = client.get("/api/auth/csrf/")
    assert csrf_res.status_code == 200
    csrf_token = csrf_res.cookies["csrftoken"].value

    bad_login = client.post(
        "/api/auth/login/",
        {"mobile": "9111111111", "password": "wrong"},
        format="json",
        HTTP_X_CSRFTOKEN=csrf_token,
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/auth/login/",
        {"mobile": "9111111111", "password": "pass-a-123"},
        format="json",
        HTTP_X_CSRFTOKEN=csrf_token,
    )
    assert good_login.status_code == 200
    assert good_login.json()["user"]["role"] == "applicant"


@pytest.mark.django_db
def test_applicant_cannot_list_or_read_other_case(users, sample_cases):
    client = APIClient()
    client.force_authenticate(user=users["applicant_a"])

    list_res = client.get("/api/applications/")
    assert list_res.status_code == 200
    refs = [item["ref"] for item in list_res.json()["results"]]
    assert refs == ["SAMPLE-TEST-A"]

    detail_other = client.get(f"/api/applications/{sample_cases['case_b'].id}/")
    assert detail_other.status_code == 404


@pytest.mark.django_db
def test_officer_sees_only_assigned_cases_and_not_own(users, sample_cases):
    client = APIClient()
    client.force_authenticate(user=users["officer_1"])

    assert client.get(f"/api/applications/{sample_cases['case_a'].id}/").status_code == 200
    assert client.get(f"/api/applications/{sample_cases['case_b'].id}/").status_code == 404

    client.force_authenticate(user=users["officer_2"])
    assert client.get(f"/api/applications/{sample_cases['case_a'].id}/").status_code == 404

    # Even if assigned, an officer cannot access or act on their own application
    own_parcel = LandParcel.objects.create(village="Own", survey_no="99/1", source="test")
    own_case = Application.objects.create(
        ref="SAMPLE-OWN-OFF",
        applicant=users["officer_1"],
        parcel=own_parcel,
        status=Application.Status.SUBMITTED,
    )
    own_case.assigned_users.add(users["officer_1"])

    client.force_authenticate(user=users["officer_1"])
    assert client.get(f"/api/applications/{own_case.id}/").status_code == 404
    with pytest.raises(PermissionError):
        change_status(own_case.id, Application.Status.LAND_CONFIRMED, users["officer_1"])


@pytest.mark.django_db
def test_status_rules_and_append_only_audit_log(users, sample_cases):
    case_a = sample_cases["case_a"]

    # Cannot skip directly from submitted to approved
    with pytest.raises(ValueError):
        change_status(case_a.id, Application.Status.APPROVED, users["committee_1"])

    # Send-back requires a reason
    with pytest.raises(ValueError):
        change_status(case_a.id, Application.Status.SENT_BACK, users["officer_1"], reason="   ")

    # Applicant cannot confirm land
    with pytest.raises(PermissionError):
        change_status(case_a.id, Application.Status.LAND_CONFIRMED, users["applicant_a"])

    # Valid officer confirmation writes AuditLog
    updated = change_status(case_a.id, Application.Status.LAND_CONFIRMED, users["officer_1"])
    assert updated.status == Application.Status.LAND_CONFIRMED

    log = AuditLog.objects.filter(record=case_a.ref).first()
    assert log is not None
    assert log.before == {"status": "submitted"}
    assert log.after == {"status": "land_confirmed"}

    with pytest.raises(ValueError):
        log.reason = "tampered"
        log.save()
    with pytest.raises(ValueError):
        log.delete()


@pytest.mark.django_db
def test_seed_command_reads_env_and_creates_sample_data(monkeypatch):
    monkeypatch.delenv("DEMO_APPLICANT_PASSWORD", raising=False)
    with pytest.raises(CommandError):
        call_command("seed_sample_data")

    monkeypatch.setenv("DEMO_APPLICANT_PASSWORD", "DemoPass1!")
    monkeypatch.setenv("DEMO_APPLICANT2_PASSWORD", "DemoPass2!")
    monkeypatch.setenv("DEMO_OFFICER_PASSWORD", "DemoPass3!")
    monkeypatch.setenv("DEMO_COMMITTEE_PASSWORD", "DemoPass4!")
    monkeypatch.setenv("DEMO_ADMIN_PASSWORD", "DemoPass5!")

    call_command("seed_sample_data")
    assert User.objects.filter(mobile="9000000001", role=User.Role.APPLICANT).exists()
    assert User.objects.filter(mobile="9000000005", role=User.Role.ADMIN).exists()
    assert Application.objects.filter(ref="SAMPLE-APP-0001", is_sample=True).exists()
    assert Setting.objects.filter(key="permit_validity_days", is_placeholder=True).exists()
