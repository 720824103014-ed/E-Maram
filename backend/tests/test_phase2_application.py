from io import BytesIO
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import Setting, User
from cases.models import Application
from cases.services import change_status


def make_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (20, 20), color=(20, 120, 40)).save(buf, format="PNG")
    return buf.getvalue()


def make_pdf_bytes() -> bytes:
    return b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"


@pytest.fixture
def phase2_users(db):
    applicant_a = User.objects.create_user(
        mobile="9700000001", name="Applicant A", password="pass-a-123", role=User.Role.APPLICANT
    )
    applicant_b = User.objects.create_user(
        mobile="9700000002", name="Applicant B", password="pass-b-123", role=User.Role.APPLICANT
    )
    officer = User.objects.create_user(
        mobile="9700000003", name="Officer 1", password="pass-o-123", role=User.Role.OFFICER
    )
    admin = User.objects.create_user(
        mobile="9700000005", name="Admin 1", password="pass-ad-123", role=User.Role.ADMIN
    )
    Setting.objects.update_or_create(
        key="required_documents",
        defaults={"value": ["ownership_patta", "id_proof"], "is_placeholder": True},
    )
    Setting.objects.update_or_create(
        key="max_upload_size_mb",
        defaults={"value": 1, "is_placeholder": True},
    )
    return {
        "applicant_a": applicant_a,
        "applicant_b": applicant_b,
        "officer": officer,
        "admin": admin,
    }


@pytest.mark.django_db
def test_draft_save_reopen_and_blank_submit_errors(phase2_users):
    client = APIClient()
    client.force_authenticate(user=phase2_users["applicant_a"])

    create_res = client.post(
        "/api/applications/",
        {"parcel": {"village": "Nagercoil"}, "reason": ""},
        format="json",
    )
    assert create_res.status_code == 201
    app_id = create_res.json()["id"]
    assert create_res.json()["status"] == "draft"
    assert create_res.json()["parcel"]["village"] == "Nagercoil"

    # Reopen draft unchanged
    get_res = client.get(f"/api/applications/{app_id}/")
    assert get_res.status_code == 200
    assert get_res.json()["parcel"]["village"] == "Nagercoil"

    # Submitting with blank required fields returns clear errors
    submit_res = client.post(f"/api/applications/{app_id}/submit/", {}, format="json")
    assert submit_res.status_code == 400
    errors = submit_res.json()["errors"]
    assert "survey_no" in errors
    assert "location" in errors
    assert "reason" in errors
    assert "trees" in errors
    assert "documents" in errors


@pytest.mark.django_db
def test_document_upload_type_size_and_private_download(phase2_users):
    client = APIClient()
    client.force_authenticate(user=phase2_users["applicant_a"])
    app_id = client.post("/api/applications/", {}, format="json").json()["id"]

    # Fake image (text bytes with .jpg extension) must be refused
    fake_jpg = SimpleUploadedFile("fake.jpg", b"not-a-real-jpeg", content_type="image/jpeg")
    bad_type_res = client.post(
        f"/api/applications/{app_id}/documents/",
        {"type": "ownership_patta", "file": fake_jpg},
        format="multipart",
    )
    assert bad_type_res.status_code == 400

    # Oversized file (> 1 MB placeholder limit) must be refused
    too_big = SimpleUploadedFile(
        "big.pdf",
        b"%PDF-1.4\n" + (b"0" * (1024 * 1024 + 50)),
        content_type="application/pdf",
    )
    big_res = client.post(
        f"/api/applications/{app_id}/documents/",
        {"type": "ownership_patta", "file": too_big},
        format="multipart",
    )
    assert big_res.status_code == 400

    # Valid PNG and PDF succeed
    real_png = SimpleUploadedFile("id.png", make_png_bytes(), content_type="image/png")
    ok_png = client.post(
        f"/api/applications/{app_id}/documents/",
        {"type": "id_proof", "file": real_png},
        format="multipart",
    )
    assert ok_png.status_code == 201
    doc_id = ok_png.json()["id"]

    # Owner can download
    dl_owner = client.get(f"/api/applications/{app_id}/documents/{doc_id}/download/")
    assert dl_owner.status_code == 200

    # Another applicant gets 404
    client.force_authenticate(user=phase2_users["applicant_b"])
    assert client.get(f"/api/applications/{app_id}/documents/{doc_id}/download/").status_code == 404

    # Admin gets 404 on private ownership documents
    client.force_authenticate(user=phase2_users["admin"])
    assert client.get(f"/api/applications/{app_id}/documents/{doc_id}/download/").status_code == 404


@pytest.mark.django_db
def test_full_submission_trees_blocks_and_sent_back_history(phase2_users):
    client = APIClient()
    client.force_authenticate(user=phase2_users["applicant_a"])

    app_id = client.post(
        "/api/applications/",
        {
            "parcel": {
                "village": "SAMPLE Kuzhithurai",
                "survey_no": "112/4B",
                "lat": 8.316,
                "lng": 77.196,
            },
            "reason": "Replanting old rubber block and removing one leaning teak tree.",
            "trees": [{"species": "Teak", "girth_cm": "120.50"}],
            "tree_blocks": [{"species": "Rubber", "count": 25, "area": "1.50"}],
        },
        format="json",
    ).json()["id"]

    # Upload required documents
    for doc_type, filename, payload, ctype in [
        ("ownership_patta", "patta.pdf", make_pdf_bytes(), "application/pdf"),
        ("id_proof", "id.png", make_png_bytes(), "image/png"),
    ]:
        res = client.post(
            f"/api/applications/{app_id}/documents/",
            {"type": doc_type, "file": SimpleUploadedFile(filename, payload, content_type=ctype)},
            format="multipart",
        )
        assert res.status_code == 201

    submit_res = client.post(f"/api/applications/{app_id}/submit/", {}, format="json")
    assert submit_res.status_code == 200
    data = submit_res.json()
    assert data["status"] == "submitted"
    assert data["ref"].startswith("EM-")
    assert data["total_trees_count"] == 26
    assert data["submitted_at_ist"] is not None
    assert len(data["timeline"]) >= 4

    # Submitted case cannot be edited directly
    patch_locked = client.patch(
        f"/api/applications/{app_id}/",
        {"reason": "Changed"},
        format="json",
    )
    assert patch_locked.status_code == 400

    # Officer sends case back with reason
    app_obj = Application.objects.get(pk=app_id)
    app_obj.assigned_users.add(phase2_users["officer"])
    change_status(
        app_id,
        Application.Status.SENT_BACK,
        phase2_users["officer"],
        reason="Please clarify survey sub-division.",
    )

    # Applicant edits and resubmits; old timeline entries stay in history
    res_patch = client.patch(
        f"/api/applications/{app_id}/",
        {"parcel": {"village": "SAMPLE Kuzhithurai", "survey_no": "112/4B-2", "lat": 8.316, "lng": 77.196}},
        format="json",
    )
    assert res_patch.status_code == 200

    resubmit_res = client.post(
        f"/api/applications/{app_id}/submit/",
        {"note": "Updated survey sub-division."},
        format="json",
    )
    assert resubmit_res.status_code == 200
    timeline = resubmit_res.json()["timeline"]
    statuses = [entry["after"]["status"] for entry in timeline if entry["action"] == "status_change"]
    assert statuses == ["submitted", "sent_back", "submitted"]


@pytest.mark.django_db
def test_applicant_cannot_modify_or_submit_other_case(phase2_users):
    client = APIClient()
    client.force_authenticate(user=phase2_users["applicant_a"])
    app_id = client.post("/api/applications/", {}, format="json").json()["id"]

    client.force_authenticate(user=phase2_users["applicant_b"])
    assert client.patch(f"/api/applications/{app_id}/", {"reason": "x"}, format="json").status_code == 404
    assert client.post(f"/api/applications/{app_id}/submit/", {}, format="json").status_code == 404
    fake_png = SimpleUploadedFile("id.png", make_png_bytes(), content_type="image/png")
    assert (
        client.post(
            f"/api/applications/{app_id}/documents/",
            {"type": "id_proof", "file": fake_png},
            format="multipart",
        ).status_code
        == 404
    )
