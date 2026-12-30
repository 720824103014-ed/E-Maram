from datetime import timedelta
from io import BytesIO
import json
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image, ImageDraw
from rest_framework.test import APIClient

from accounts.models import Setting, User
from inspections.models import Flag, Photo


def make_patterned_jpeg(seed_offset: int = 0, quality: int = 92) -> bytes:
    """Create a deterministic non-uniform image so pHash is meaningful."""
    img = Image.new("RGB", (96, 96), color=(240, 240, 235))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10 + seed_offset, 15, 45 + seed_offset, 80], fill=(35, 95, 40))
    draw.ellipse([52, 20 + seed_offset, 86, 75], fill=(120, 75, 35))
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def make_pdf_bytes() -> bytes:
    return b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"


@pytest.fixture
def phase4_users(db):
    applicant_1 = User.objects.create_user(
        mobile="9910000001", name="Demo Applicant 1", password="pass-a-123", role=User.Role.APPLICANT
    )
    applicant_2 = User.objects.create_user(
        mobile="9910000002", name="Demo Applicant 2", password="pass-b-123", role=User.Role.APPLICANT
    )
    officer = User.objects.create_user(
        mobile="9910000003", name="Demo Officer", password="pass-o-123", role=User.Role.OFFICER
    )
    committee = User.objects.create_user(
        mobile="9910000004", name="Demo Committee", password="pass-c-123", role=User.Role.COMMITTEE
    )
    Setting.objects.update_or_create(
        key="required_documents",
        defaults={"value": ["ownership_patta"], "is_placeholder": True},
    )
    Setting.objects.update_or_create(
        key="max_photo_distance_metres",
        defaults={"value": 100, "is_placeholder": True},
    )
    Setting.objects.update_or_create(
        key="phash_max_distance",
        defaults={"value": 6, "is_placeholder": True},
    )
    return {
        "applicant_1": applicant_1,
        "applicant_2": applicant_2,
        "officer": officer,
        "committee": committee,
    }


def _drive_case_to_approved(applicant, officer, committee, tag_no: str, lat: float, lng: float):
    client = APIClient()
    client.force_authenticate(user=applicant)
    app_id = client.post(
        "/api/applications/",
        {
            "parcel": {"village": "SAMPLE Nagercoil", "survey_no": f"S-{tag_no}", "lat": lat, "lng": lng},
            "reason": "SAMPLE dead tree",
            "trees": [{"species": "Teak", "girth_cm": 110}],
        },
        format="json",
    ).json()["id"]

    assert (
        client.post(
            f"/api/applications/{app_id}/documents/",
            {
                "type": "ownership_patta",
                "file": SimpleUploadedFile("patta.pdf", make_pdf_bytes(), content_type="application/pdf"),
            },
            format="multipart",
        ).status_code
        == 201
    )
    app_data = client.post(f"/api/applications/{app_id}/submit/", {}, format="json").json()
    tree_id = app_data["trees"][0]["id"]

    client.force_authenticate(user=officer)
    assert (
        client.post(
            f"/api/applications/{app_id}/land/",
            {"category": "private_patta_placeholder", "reason": "Verified"},
            format="json",
        ).status_code
        == 200
    )
    standing_time = (timezone.now() - timedelta(hours=2)).isoformat()
    assert (
        client.post(
            f"/api/applications/{app_id}/inspection/",
            {
                "visited_at": standing_time,
                "advice": "Inspected",
                "trees": json.dumps([
                    {"id": tree_id, "tag_no": tag_no, "species": "Teak", "girth_cm": 115, "lat": lat, "lng": lng}
                ]),
                "photo_0": SimpleUploadedFile(
                    f"standing-{tag_no}.jpg", make_patterned_jpeg(seed_offset=10), content_type="image/jpeg"
                ),
            },
            format="multipart",
        ).status_code
        == 200
    )

    client.force_authenticate(user=committee)
    approved = client.post(
        f"/api/applications/{app_id}/decision/",
        {"result": "approved", "reason": "Approved for cutting", "conditions": {"replacement_count": 10}},
        format="json",
    )
    assert approved.status_code == 200
    return app_id, tree_id


@pytest.mark.django_db
def test_demo_case_clean_stump_retry_sapling_and_close(phase4_users):
    app_id, tree_id = _drive_case_to_approved(
        phase4_users["applicant_1"],
        phase4_users["officer"],
        phase4_users["committee"],
        tag_no="KK-DEMO-1",
        lat=8.1783,
        lng=77.4344,
    )

    client = APIClient()
    client.force_authenticate(user=phase4_users["applicant_1"])
    stump_bytes = make_patterned_jpeg(seed_offset=0, quality=94)
    stump_taken = timezone.now().isoformat()

    # Upload clean stump photo with Idempotency-Key
    res = client.post(
        f"/api/trees/{tree_id}/photos/",
        {
            "kind": "stump",
            "claimed_tag_no": "KK-DEMO-1",
            "lat": 8.17835,
            "lng": 77.43445,
            "taken_at": stump_taken,
            "file": SimpleUploadedFile("stump1.jpg", stump_bytes, content_type="image/jpeg"),
        },
        format="multipart",
        HTTP_IDEMPOTENCY_KEY="idem-stump-001",
    )
    assert res.status_code == 201
    body = res.json()
    assert body["stump_detection"] == "stump detection: not checked"
    assert body["flags"] == []
    assert body["deduplicated"] is False

    # Retried upload with same Idempotency-Key must NOT flag as reuse of itself
    retry_res = client.post(
        f"/api/trees/{tree_id}/photos/",
        {
            "kind": "stump",
            "claimed_tag_no": "KK-DEMO-1",
            "lat": 8.17835,
            "lng": 77.43445,
            "taken_at": stump_taken,
            "file": SimpleUploadedFile("stump1.jpg", stump_bytes, content_type="image/jpeg"),
        },
        format="multipart",
        HTTP_IDEMPOTENCY_KEY="idem-stump-001",
    )
    assert retry_res.status_code == 200
    assert retry_res.json()["deduplicated"] is True
    assert retry_res.json()["flags"] == []
    assert Photo.objects.filter(tree_id=tree_id, kind=Photo.Kind.STUMP).count() == 1

    # Application moved to proof_received
    app_data = client.get(f"/api/applications/{app_id}/").json()
    assert app_data["status"] == "proof_received"

    # Record replacement sapling -> creates 3, 6, 12 month checks
    sapling_res = client.post(
        f"/api/trees/{tree_id}/saplings/",
        {"species": "Neem", "planted_on": "2026-12-27"},
        format="json",
    )
    assert sapling_res.status_code == 201
    checks = sapling_res.json()["checks"]
    assert [c["month_interval"] for c in checks] == [3, 6, 12]

    # Officer transitions to replanting, completes 3/6/12 checks, and closes
    client.force_authenticate(user=phase4_users["officer"])
    assert client.post(f"/api/applications/{app_id}/replanting/", {}, format="json").status_code == 200

    # Cannot close while checks are incomplete
    assert client.post(f"/api/applications/{app_id}/close/", {}, format="json").status_code == 400

    for idx, chk in enumerate(checks):
        chk_res = client.post(
            f"/api/sapling-checks/{chk['id']}/record/",
            {
                "alive": "true",
                "checked_on": chk["due_on"],
                "lat": 8.1783,
                "lng": 77.4344,
                "taken_at": timezone.now().isoformat(),
                "file": SimpleUploadedFile(
                    f"sapling-{idx}.jpg",
                    make_patterned_jpeg(seed_offset=20 + idx * 5),
                    content_type="image/jpeg",
                ),
            },
            format="multipart",
        )
        assert chk_res.status_code == 200
        assert chk_res.json()["alive"] is True

    close_res = client.post(f"/api/applications/{app_id}/close/", {}, format="json")
    assert close_res.status_code == 200
    assert close_res.json()["status"] == "closed"


@pytest.mark.django_db
def test_demo_case_2_all_flags_and_officer_review(phase4_users):
    # First case uploads an original stump photo
    _, tree_1 = _drive_case_to_approved(
        phase4_users["applicant_1"],
        phase4_users["officer"],
        phase4_users["committee"],
        tag_no="KK-ORIG-1",
        lat=8.1783,
        lng=77.4344,
    )
    client = APIClient()
    client.force_authenticate(user=phase4_users["applicant_1"])
    original_bytes = make_patterned_jpeg(seed_offset=0, quality=95)
    assert (
        client.post(
            f"/api/trees/{tree_1}/photos/",
            {
                "kind": "stump",
                "claimed_tag_no": "KK-ORIG-1",
                "lat": 8.1783,
                "lng": 77.4344,
                "taken_at": timezone.now().isoformat(),
                "file": SimpleUploadedFile("orig.jpg", original_bytes, content_type="image/jpeg"),
            },
            format="multipart",
        ).status_code
        == 201
    )

    # Second sample case triggers flags
    _, tree_2 = _drive_case_to_approved(
        phase4_users["applicant_2"],
        phase4_users["officer"],
        phase4_users["committee"],
        tag_no="KK-DEMO-2",
        lat=8.3160,
        lng=77.1960,
    )
    client.force_authenticate(user=phase4_users["applicant_2"])

    # 1. Wrong tag + missing location + time out of order (earlier than standing photo)
    earlier_time = (timezone.now() - timedelta(days=2)).isoformat()
    bad_1 = client.post(
        f"/api/trees/{tree_2}/photos/",
        {
            "kind": "stump",
            "claimed_tag_no": "KK-WRONG-TAG",
            "taken_at": earlier_time,
            "file": SimpleUploadedFile(
                "bad1.jpg", make_patterned_jpeg(seed_offset=30, quality=90), content_type="image/jpeg"
            ),
        },
        format="multipart",
    )
    assert bad_1.status_code == 201
    flag_types_1 = {f["type"] for f in bad_1.json()["flags"]}
    assert {"tag_mismatch", "missing_location", "time_out_of_order"} <= flag_types_1

    # 2. Far location (>100m) + exact reuse (SHA-256 of original_bytes)
    bad_2 = client.post(
        f"/api/trees/{tree_2}/photos/",
        {
            "kind": "stump",
            "claimed_tag_no": "KK-DEMO-2",
            "lat": 8.3600,
            "lng": 77.2500,
            "taken_at": timezone.now().isoformat(),
            "file": SimpleUploadedFile("reused.jpg", original_bytes, content_type="image/jpeg"),
        },
        format="multipart",
    )
    assert bad_2.status_code == 201
    flag_types_2 = {f["type"] for f in bad_2.json()["flags"]}
    assert {"location_too_far", "exact_reuse"} <= flag_types_2

    # 3. Near reuse (different JPEG quality -> different SHA-256, matching pHash)
    recompressed_bytes = make_patterned_jpeg(seed_offset=0, quality=65)
    assert recompressed_bytes != original_bytes
    bad_3 = client.post(
        f"/api/trees/{tree_2}/photos/",
        {
            "kind": "stump",
            "claimed_tag_no": "KK-DEMO-2",
            "lat": 8.3160,
            "lng": 77.1960,
            "taken_at": timezone.now().isoformat(),
            "file": SimpleUploadedFile("near.jpg", recompressed_bytes, content_type="image/jpeg"),
        },
        format="multipart",
    )
    assert bad_3.status_code == 201
    flag_types_3 = {f["type"] for f in bad_3.json()["flags"]}
    assert "near_reuse" in flag_types_3

    # Applicant cannot review flags (returns 404); Officer can confirm/dismiss
    flag_id = bad_1.json()["flags"][0]["id"]
    assert client.post(f"/api/flags/{flag_id}/review/", {"state": "dismissed"}, format="json").status_code == 404

    client.force_authenticate(user=phase4_users["officer"])
    rev_res = client.post(
        f"/api/flags/{flag_id}/review/",
        {"state": "confirmed", "reason": "Tag does not match field inspection."},
        format="json",
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["state"] == "confirmed"
    assert Flag.objects.get(pk=flag_id).reviewed_by == phase4_users["officer"]
