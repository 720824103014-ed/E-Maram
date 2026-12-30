from datetime import date, timedelta
from io import BytesIO
import json
import pytest
from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import User
from cases.models import Application, LandParcel, Tree
from inspections.models import Flag, Inspection, Photo, Sapling, SaplingCheck
from permits.models import Decision


def make_jpeg_bytes(color=(35, 110, 45)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (32, 32), color=color).save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture(autouse=True)
def clear_throttle_cache():
    cache.clear()


@pytest.fixture
def phase5_users(db):
    applicant = User.objects.create_user(
        mobile="9950000001", name="Private Applicant Name", password="pass-a-123", role=User.Role.APPLICANT
    )
    officer = User.objects.create_user(
        mobile="9950000003", name="Officer P5", password="pass-o-123", role=User.Role.OFFICER
    )
    committee = User.objects.create_user(
        mobile="9950000004", name="Committee P5", password="pass-c-123", role=User.Role.COMMITTEE
    )
    return {"applicant": applicant, "officer": officer, "committee": committee}


@pytest.mark.django_db
def test_offline_inspection_idempotent_retry_after_timeout(phase5_users):
    parcel = LandParcel.objects.create(
        village="SAMPLE Offline Village",
        survey_no="77/1",
        location=Point(77.4, 8.2, srid=4326),
        category="private_patta_placeholder",
    )
    app = Application.objects.create(
        ref="SAMPLE-OFF-001",
        applicant=phase5_users["applicant"],
        parcel=parcel,
        reason="Leaning tree",
        status=Application.Status.LAND_CONFIRMED,
        is_sample=True,
    )
    app.assigned_users.add(phase5_users["officer"], phase5_users["committee"])
    tree = Tree.objects.create(application=app, species="Teak")

    client = APIClient()
    client.force_authenticate(user=phase5_users["officer"])

    payload_args = dict(
        path=f"/api/applications/{app.id}/inspection/",
        data={
            "advice": "Visited offline",
            "trees": json.dumps([
                {"id": tree.id, "tag_no": "KK-OFF-1", "species": "Teak", "girth_cm": 98, "lat": 8.2, "lng": 77.4}
            ]),
            "photo_0": SimpleUploadedFile("stand.jpg", make_jpeg_bytes(), content_type="image/jpeg"),
        },
        format="multipart",
        HTTP_IDEMPOTENCY_KEY="offline-insp-uuid-123",
    )

    first = client.post(**payload_args)
    assert first.status_code == 200
    assert first.json()["status"] == "inspected"
    assert first.json()["deduplicated"] is False

    # Simulate client retry after a network timeout (server had already saved & changed status)
    payload_args["data"]["photo_0"] = SimpleUploadedFile(
        "stand.jpg", make_jpeg_bytes(), content_type="image/jpeg"
    )
    retry = client.post(**payload_args)
    assert retry.status_code == 200
    assert retry.json()["deduplicated"] is True
    assert Inspection.objects.filter(application=app).count() == 1
    assert Photo.objects.filter(tree=tree, kind=Photo.Kind.STANDING).count() == 1


@pytest.mark.django_db
def test_public_report_rate_limit_moderation_and_privacy(phase5_users):
    public_client = APIClient()

    # Submit valid report with optional photo (includes extra ignored PII fields)
    create_res = public_client.post(
        "/api/reports/",
        {
            "lat": 8.18,
            "lng": 77.43,
            "details": "Suspected unmarked tree felling near road.",
            "photo": SimpleUploadedFile("cut.jpg", make_jpeg_bytes((80, 50, 30)), content_type="image/jpeg"),
        },
        format="multipart",
    )
    assert create_res.status_code == 201
    ref = create_res.json()["ref"]
    assert create_res.json()["status"] == "pending_review"

    # Must NOT be published before review
    pub_before = public_client.get("/api/reports/public/")
    assert pub_before.status_code == 200
    assert [r["ref"] for r in pub_before.json()["results"]] == []

    # Rate limit blocks repeated submissions from one device (5/hour)
    for idx in range(4):
        ok_more = public_client.post(
            "/api/reports/",
            {"lat": 8.18, "lng": 77.43, "details": f"Report {idx}"},
            format="json",
        )
        assert ok_more.status_code == 201

    throttled = public_client.post(
        "/api/reports/",
        {"lat": 8.18, "lng": 77.43, "details": "Too many"},
        format="json",
    )
    assert throttled.status_code == 429

    # Applicant cannot see staff reports
    app_client = APIClient()
    app_client.force_authenticate(user=phase5_users["applicant"])
    assert app_client.get("/api/reports/staff/").status_code == 403

    # Officer reviews & verifies the first report
    staff_client = APIClient()
    staff_client.force_authenticate(user=phase5_users["officer"])
    staff_list = staff_client.get("/api/reports/staff/").json()["results"]
    target = next(r for r in staff_list if r["ref"] == ref)

    verify_res = staff_client.post(
        f"/api/reports/{target['id']}/handle/",
        {"status": "verified", "action_notes": "Site inspected by beat officer."},
        format="json",
    )
    assert verify_res.status_code == 200

    pub_after = public_client.get("/api/reports/public/").json()["results"]
    assert [r["ref"] for r in pub_after] == [ref]
    assert set(pub_after[0].keys()) == {"ref", "lat", "lng", "details", "status", "created_at_ist"}


@pytest.mark.django_db
def test_dashboard_matches_hand_count_and_safe_csv_export(phase5_users):
    now = timezone.now()
    # 2 pending cases
    for idx, st in enumerate([Application.Status.SUBMITTED, Application.Status.INSPECTED]):
        p = LandParcel.objects.create(
            village=f"SAMPLE Village {idx}",
            survey_no=f"SECRET-SURVEY-{idx}",
            location=Point(77.4, 8.2, srid=4326),
        )
        Application.objects.create(
            ref=f"SAMPLE-PEND-{idx}",
            applicant=phase5_users["applicant"],
            parcel=p,
            status=st,
            is_sample=True,
            submitted_at=now - timedelta(days=1),
        )

    # 2 decided cases: durations 2 days and 6 days -> median = 4.0 days
    decided_apps = []
    for idx, days_taken in enumerate([2, 6]):
        p = LandParcel.objects.create(
            village="SAMPLE Decided Village",
            survey_no=f"SECRET-DEC-{idx}",
            location=Point(77.4, 8.2, srid=4326),
            category="private_patta_placeholder",
        )
        a = Application.objects.create(
            ref=f"SAMPLE-DEC-{idx}",
            applicant=phase5_users["applicant"],
            parcel=p,
            status=Application.Status.APPROVED,
            is_sample=True,
            submitted_at=now - timedelta(days=10),
        )
        d = Decision.objects.create(
            application=a,
            result=Decision.Result.APPROVED,
            reason="Approved",
            conditions={"replacement_count": 10},
            by=phase5_users["committee"],
        )
        Decision.objects.filter(pk=d.pk).update(at=a.submitted_at + timedelta(days=days_taken))
        decided_apps.append(a)

    # Trees, photos, flags (1 open, 1 dismissed), saplings & checks (2 due, 2 checked with 1 alive -> 50%)
    tree = Tree.objects.create(application=decided_apps[0], tag_no="KK-DASH-1", species="Teak")
    photo = Photo.objects.create(
        tree=tree,
        kind=Photo.Kind.STUMP,
        file="photos/sample.jpg",
        sha256="a" * 64,
        uploaded_by=phase5_users["applicant"],
    )
    Flag.objects.create(photo=photo, type="tag_mismatch", reason="Mismatch", state=Flag.State.OPEN)
    Flag.objects.create(photo=photo, type="near_reuse", reason="Dismissed", state=Flag.State.DISMISSED)

    sap = Sapling.objects.create(tree=tree, species="Neem", planted_on=date(2026, 1, 1))
    # 2 checked (1 alive, 1 not alive)
    SaplingCheck.objects.create(
        sapling=sap, month_interval=3, due_on=date(2026, 4, 1), checked_on=date(2026, 4, 2), alive=True
    )
    SaplingCheck.objects.create(
        sapling=sap, month_interval=6, due_on=date(2026, 7, 1), checked_on=date(2026, 7, 2), alive=False
    )
    # 2 due unchecked (due_on <= today)
    SaplingCheck.objects.create(sapling=sap, month_interval=12, due_on=date(2026, 12, 1))
    SaplingCheck.objects.create(sapling=sap, month_interval=12, due_on=date(2026, 12, 20))

    # Applicant blocked from dashboard and export
    app_client = APIClient()
    app_client.force_authenticate(user=phase5_users["applicant"])
    assert app_client.get("/api/dashboard/").status_code == 403
    assert app_client.get("/api/dashboard/export/").status_code == 403

    # Officer checks exact hand count
    staff_client = APIClient()
    staff_client.force_authenticate(user=phase5_users["officer"])
    dash = staff_client.get("/api/dashboard/")
    assert dash.status_code == 200
    djson = dash.json()

    assert djson["total_cases"] == 4
    assert djson["pending_cases"] == 2
    assert djson["median_decision_days"] == 4.0
    assert djson["open_flags"] == 1
    assert djson["sapling_checks_due"] == 2
    assert djson["sapling_survival"] == {"checked": 2, "alive": 1, "percentage": 50.0}

    # Export contains permitted fields only (no applicant name, mobile, or survey_no)
    exp = staff_client.get("/api/dashboard/export/")
    assert exp.status_code == 200
    csv_text = exp.content.decode("utf-8")
    header = csv_text.splitlines()[0]
    assert header == "ref,status,village,land_category,total_trees_count,submitted_at_ist,decision_result,is_sample"
    assert "Private Applicant Name" not in csv_text
    assert "9950000001" not in csv_text
    assert "SECRET-SURVEY" not in csv_text
    assert "SECRET-DEC" not in csv_text
