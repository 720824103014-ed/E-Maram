from datetime import timedelta
from io import BytesIO
import json
import pytest
from django.contrib.gis.geos import Point
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import Setting, User
from cases.models import Application, Document, LandParcel, Tree
from permits.models import Decision, Permit


def make_jpeg_bytes(color=(30, 110, 45)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (32, 32), color=color).save(buf, format="JPEG")
    return buf.getvalue()


def make_pdf_bytes() -> bytes:
    return b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"


@pytest.fixture
def phase3_setup(db):
    applicant = User.objects.create_user(
        mobile="9800000001", name="Applicant P3", password="pass-a-123", role=User.Role.APPLICANT
    )
    other_applicant = User.objects.create_user(
        mobile="9800000002", name="Other Applicant", password="pass-b-123", role=User.Role.APPLICANT
    )
    officer = User.objects.create_user(
        mobile="9800000003", name="Officer P3", password="pass-o-123", role=User.Role.OFFICER
    )
    committee = User.objects.create_user(
        mobile="9800000004", name="Committee P3", password="pass-c-123", role=User.Role.COMMITTEE
    )
    Setting.objects.update_or_create(
        key="required_documents",
        defaults={"value": ["ownership_patta"], "is_placeholder": True},
    )
    Setting.objects.update_or_create(
        key="permit_validity_days",
        defaults={"value": 30, "is_placeholder": True},
    )
    Setting.objects.update_or_create(
        key="replanting_ratio",
        defaults={"value": 10, "is_placeholder": True},
    )

    parcel = LandParcel.objects.create(
        village="SAMPLE Pechiparai Hills",
        survey_no="45/2A",
        location=Point(77.31, 8.44, srid=4326),
        suggested_category="hill_area_placeholder",
        source="sample_lookup",
    )
    app = Application.objects.create(
        ref="SAMPLE-P3-0001",
        applicant=applicant,
        parcel=parcel,
        reason="Dead trees near boundary.",
        status=Application.Status.SUBMITTED,
        is_sample=True,
    )
    app.assigned_users.add(officer, committee)
    tree = Tree.objects.create(application=app, species="Teak")
    Document.objects.create(
        application=app,
        type="ownership_patta",
        file=SimpleUploadedFile("patta.pdf", make_pdf_bytes(), content_type="application/pdf"),
        uploaded_by=applicant,
    )
    return {
        "applicant": applicant,
        "other_applicant": other_applicant,
        "officer": officer,
        "committee": committee,
        "app": app,
        "tree": tree,
    }


@pytest.mark.django_db
def test_cannot_skip_steps_or_cross_roles(phase3_setup):
    app = phase3_setup["app"]
    tree = phase3_setup["tree"]
    client = APIClient()

    # Officer cannot inspect before land category is confirmed
    client.force_authenticate(user=phase3_setup["officer"])
    skip_inspect = client.post(
        f"/api/applications/{app.id}/inspection/",
        {
            "trees": json.dumps([
                {"id": tree.id, "tag_no": "KK-101", "species": "Teak", "girth_cm": 95, "lat": 8.44, "lng": 77.31}
            ]),
            "photo_0": SimpleUploadedFile("t1.jpg", make_jpeg_bytes(), content_type="image/jpeg"),
        },
        format="multipart",
    )
    assert skip_inspect.status_code == 400

    # Committee cannot decide before inspection
    client.force_authenticate(user=phase3_setup["committee"])
    skip_decide = client.post(
        f"/api/applications/{app.id}/decision/",
        {"result": "approved", "reason": "Looks good"},
        format="json",
    )
    assert skip_decide.status_code == 400

    # Applicant cannot confirm land
    client.force_authenticate(user=phase3_setup["applicant"])
    assert (
        client.post(
            f"/api/applications/{app.id}/land/",
            {"category": "hill_area_placeholder"},
            format="json",
        ).status_code
        == 403
    )

    # Committee cannot confirm land
    client.force_authenticate(user=phase3_setup["committee"])
    assert (
        client.post(
            f"/api/applications/{app.id}/land/",
            {"category": "hill_area_placeholder"},
            format="json",
        ).status_code
        == 403
    )


@pytest.mark.django_db
def test_land_change_keeps_both_values_and_reason(phase3_setup):
    app = phase3_setup["app"]
    client = APIClient()
    client.force_authenticate(user=phase3_setup["officer"])

    # Changing suggested category without reason fails
    no_reason = client.post(
        f"/api/applications/{app.id}/land/",
        {"category": "private_patta_placeholder", "reason": ""},
        format="json",
    )
    assert no_reason.status_code == 400

    # Changing with reason succeeds and keeps both suggested & confirmed values
    ok_res = client.post(
        f"/api/applications/{app.id}/land/",
        {
            "category": "private_patta_placeholder",
            "reason": "Survey boundary falls outside notified hill area.",
        },
        format="json",
    )
    assert ok_res.status_code == 200
    data = ok_res.json()
    assert data["status"] == "land_confirmed"
    assert data["parcel"]["suggested_category"] == "hill_area_placeholder"
    assert data["parcel"]["category"] == "private_patta_placeholder"
    assert "outside notified hill area" in data["parcel"]["category_reason"]


@pytest.mark.django_db
def test_full_inspection_decision_pdf_and_all_verify_states(phase3_setup):
    app = phase3_setup["app"]
    tree = phase3_setup["tree"]
    client = APIClient()

    # 1. Officer confirms land
    client.force_authenticate(user=phase3_setup["officer"])
    assert (
        client.post(
            f"/api/applications/{app.id}/land/",
            {"category": "hill_area_placeholder", "reason": "Matches sample hill record."},
            format="json",
        ).status_code
        == 200
    )

    # 2. Officer inspection: missing photo is rejected
    missing_photo = client.post(
        f"/api/applications/{app.id}/inspection/",
        {
            "advice": "Recommend approval.",
            "trees": json.dumps([
                {"id": tree.id, "tag_no": "KK-201", "species": "Teak", "girth_cm": 110, "lat": 8.44, "lng": 77.31}
            ]),
        },
        format="multipart",
    )
    assert missing_photo.status_code == 400

    # Valid inspection with unique tag, girth, GPS, and standing photo
    ok_inspect = client.post(
        f"/api/applications/{app.id}/inspection/",
        {
            "advice": "Old tree verified on site.",
            "trees": json.dumps([
                {"id": tree.id, "tag_no": "KK-201", "species": "Teak", "girth_cm": 110, "lat": 8.44, "lng": 77.31}
            ]),
            "photo_0": SimpleUploadedFile("standing.jpg", make_jpeg_bytes(), content_type="image/jpeg"),
        },
        format="multipart",
    )
    assert ok_inspect.status_code == 200
    assert ok_inspect.json()["status"] == "inspected"
    assert ok_inspect.json()["trees"][0]["tag_no"] == "KK-201"
    assert len(ok_inspect.json()["trees"][0]["photos"]) == 1

    # Tag reuse must fail across another application
    other_parcel = LandParcel.objects.create(village="V2", survey_no="9/1", location=Point(77.4, 8.2, srid=4326))
    other_app = Application.objects.create(
        ref="SAMPLE-P3-0002",
        applicant=phase3_setup["other_applicant"],
        parcel=other_parcel,
        status=Application.Status.LAND_CONFIRMED,
    )
    other_app.assigned_users.add(phase3_setup["officer"])
    reuse_tag = client.post(
        f"/api/applications/{other_app.id}/inspection/",
        {
            "trees": json.dumps([
                {"tag_no": "KK-201", "species": "Teak", "girth_cm": 80, "lat": 8.2, "lng": 77.4}
            ]),
            "photo_0": SimpleUploadedFile("standing2.jpg", make_jpeg_bytes((40, 90, 50)), content_type="image/jpeg"),
        },
        format="multipart",
    )
    assert reuse_tag.status_code == 400

    # 3. Committee decision: blank reason fails; officer cannot decide
    assert (
        client.post(
            f"/api/applications/{app.id}/decision/",
            {"result": "approved", "reason": "Officer trying"},
            format="json",
        ).status_code
        == 403
    )

    client.force_authenticate(user=phase3_setup["committee"])
    blank_reason = client.post(
        f"/api/applications/{app.id}/decision/",
        {"result": "approved", "reason": ""},
        format="json",
    )
    assert blank_reason.status_code == 400

    approve_res = client.post(
        f"/api/applications/{app.id}/decision/",
        {
            "result": "approved",
            "reason": "Dead tree confirmed by field inspection.",
            "conditions": {"replacement_count": 10, "notes": "Plant native species."},
        },
        format="json",
    )
    assert approve_res.status_code == 200
    approved_data = approve_res.json()
    assert approved_data["status"] == "approved"
    token = approved_data["permit"]["token"]

    # Decision record is immutable
    decision_obj = Decision.objects.get(application=app)
    with pytest.raises(ValueError):
        decision_obj.reason = "Altered"
        decision_obj.save()

    # Owner can download PDF permit; unrelated applicant gets 404
    client.force_authenticate(user=phase3_setup["applicant"])
    pdf_res = client.get(f"/api/applications/{app.id}/permit/")
    assert pdf_res.status_code == 200
    assert pdf_res["Content-Type"] == "application/pdf"
    pdf_bytes = b"".join(pdf_res.streaming_content)
    assert pdf_bytes.startswith(b"%PDF-")

    client.force_authenticate(user=phase3_setup["other_applicant"])
    assert client.get(f"/api/applications/{app.id}/permit/").status_code == 404

    # 4. Public verify states (no login): valid, expired, cancelled, unknown
    public_client = APIClient()

    # VALID
    v_valid = public_client.get(f"/api/verify/{token}/")
    assert v_valid.status_code == 200
    valid_json = v_valid.json()
    assert valid_json["status"] == "valid"
    assert valid_json["village"] == "SAMPLE Pechiparai Hills"
    assert valid_json["tree_count"] == 1
    assert "applicant" not in valid_json
    assert "survey_no" not in valid_json
    assert "mobile" not in valid_json

    # EXPIRED
    permit = Permit.objects.get(token=token)
    permit.valid_until = timezone.now() - timedelta(days=1)
    permit.save(update_fields=["valid_until"])
    v_expired = public_client.get(f"/api/verify/{token}/")
    assert v_expired.status_code == 200
    assert v_expired.json()["status"] == "expired"

    # Restore valid_until and CANCEL via committee
    permit.valid_until = timezone.now() + timedelta(days=15)
    permit.save(update_fields=["valid_until"])
    client.force_authenticate(user=phase3_setup["committee"])
    cancel_res = client.post(
        f"/api/applications/{app.id}/permit/cancel/",
        {"reason": "Cancelled during sample audit test."},
        format="json",
    )
    assert cancel_res.status_code == 200
    v_cancelled = public_client.get(f"/api/verify/{token}/")
    assert v_cancelled.status_code == 200
    assert v_cancelled.json()["status"] == "cancelled"

    # UNKNOWN
    v_unknown = public_client.get("/api/verify/nonexistent-random-token-123/")
    assert v_unknown.status_code == 404
    assert v_unknown.json()["status"] == "unknown"
