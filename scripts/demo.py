"""
End-to-end E-Maram SAMPLE demo script (runs inside backend container or on host against API).
Demonstrates:
  1) Clean SAMPLE case: application -> land confirm -> inspection -> QR permit -> clean stump photo
  2) Flagged SAMPLE case: wrong tag and reused photo raise visible Flag records
"""

from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import urllib.error
import urllib.request
import http.cookiejar
import uuid
from PIL import Image, ImageDraw


def load_env_if_present():
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def make_jpeg(offset: int = 0) -> bytes:
    img = Image.new("RGB", (96, 96), color=(235, 240, 232))
    draw = ImageDraw.Draw(img)
    draw.rectangle([12 + offset, 14, 48 + offset, 82], fill=(28, 94, 32))
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def make_pdf() -> bytes:
    return b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"


class ApiClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))

    def _csrf(self) -> str:
        for c in self.cj:
            if c.name == "csrftoken":
                return c.value
        return ""

    def json_req(self, method: str, path: str, body=None, headers=None):
        req_headers = dict(headers or {})
        if method != "GET":
            if not self._csrf():
                self.opener.open(f"{self.base_url}/api/auth/csrf/").read()
            req_headers["X-CSRFToken"] = self._csrf()
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            req_headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=req_headers, method=method)
        with self.opener.open(req) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def multipart_req(self, path: str, fields: dict, files: dict, headers=None):
        if not self._csrf():
            self.opener.open(f"{self.base_url}/api/auth/csrf/").read()
        boundary = f"----emaram{uuid.uuid4().hex}"
        chunks = []
        for k, v in fields.items():
            chunks.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
        for k, (fname, fbytes, ctype) in files.items():
            chunks.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fname}\"\r\nContent-Type: {ctype}\r\n\r\n".encode()
                + fbytes
                + b"\r\n"
            )
        chunks.append(f"--{boundary}--\r\n".encode())
        body = b"".join(chunks)
        req_headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-CSRFToken": self._csrf(),
            **(headers or {}),
        }
        req = urllib.request.Request(f"{self.base_url}{path}", data=body, headers=req_headers, method="POST")
        with self.opener.open(req) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def login(self, mobile: str, password: str):
        self.json_req("GET", "/api/auth/csrf/")
        return self.json_req("POST", "/api/auth/login/", {"mobile": mobile, "password": password})


def run_demo(base_url: str):
    load_env_if_present()
    app1_pw = os.environ["DEMO_APPLICANT_PASSWORD"]
    app2_pw = os.environ["DEMO_APPLICANT2_PASSWORD"]
    off_pw = os.environ["DEMO_OFFICER_PASSWORD"]
    com_pw = os.environ["DEMO_COMMITTEE_PASSWORD"]

    suffix = uuid.uuid4().hex[:4].upper()
    clean_tag = f"DEMO-OK-{suffix}"
    bad_tag = f"DEMO-BAD-{suffix}"
    stump_bytes = make_jpeg(offset=0)

    def create_and_approve(mobile, pw, tag):
        c_app = ApiClient(base_url)
        c_app.login(mobile, pw)
        created = c_app.json_req(
            "POST",
            "/api/applications/",
            {
                "parcel": {"village": "SAMPLE Demo Village", "survey_no": f"S-{tag}", "lat": 8.1783, "lng": 77.4344},
                "reason": "SAMPLE demo case",
                "trees": [{"species": "Teak", "girth_cm": 110}],
            },
        )
        aid = created["id"]
        for doc_type in ["ownership_patta", "chitta_adangal", "id_proof"]:
            c_app.multipart_req(
                f"/api/applications/{aid}/documents/",
                {"type": doc_type},
                {"file": (f"{doc_type}.pdf", make_pdf(), "application/pdf")},
            )
        submitted = c_app.json_req("POST", f"/api/applications/{aid}/submit/", {})
        tid = submitted["trees"][0]["id"]

        c_off = ApiClient(base_url)
        c_off.login("9000000003", off_pw)
        c_off.json_req(
            "POST",
            f"/api/applications/{aid}/land/",
            {"category": "private_patta_placeholder", "reason": "SAMPLE verified"},
        )
        visited = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        c_off.multipart_req(
            f"/api/applications/{aid}/inspection/",
            {
                "visited_at": visited,
                "advice": "SAMPLE inspection ok",
                "trees": json.dumps([
                    {"id": tid, "tag_no": tag, "species": "Teak", "girth_cm": 115, "lat": 8.1783, "lng": 77.4344}
                ]),
            },
            {"photo_0": ("standing.jpg", make_jpeg(offset=12), "image/jpeg")},
        )

        c_com = ApiClient(base_url)
        c_com.login("9000000004", com_pw)
        approved = c_com.json_req(
            "POST",
            f"/api/applications/{aid}/decision/",
            {"result": "approved", "reason": "SAMPLE demo approval", "conditions": {"replacement_count": 10}},
        )
        return c_app, aid, tid, approved["permit"]["token"]

    print("1) Running clean SAMPLE case...")
    c1, app1_id, tree1_id, token1 = create_and_approve("9000000001", app1_pw, clean_tag)
    proof1 = c1.multipart_req(
        f"/api/trees/{tree1_id}/photos/",
        {
            "kind": "stump",
            "claimed_tag_no": clean_tag,
            "lat": "8.1783",
            "lng": "77.4344",
            "taken_at": datetime.now(timezone.utc).isoformat(),
        },
        {"file": ("stump_ok.jpg", stump_bytes, "image/jpeg")},
        headers={"Idempotency-Key": f"demo-{suffix}-ok"},
    )
    print(f"   Case {app1_id} -> Permit /verify/{token1} | {proof1['stump_detection']} | flags={len(proof1['flags'])}")

    print("2) Running flagged SAMPLE case (wrong tag + reused photo)...")
    c2, app2_id, tree2_id, token2 = create_and_approve("9000000002", app2_pw, bad_tag)
    proof2 = c2.multipart_req(
        f"/api/trees/{tree2_id}/photos/",
        {
            "kind": "stump",
            "claimed_tag_no": "WRONG-TAG-999",
            "lat": "8.1783",
            "lng": "77.4344",
            "taken_at": datetime.now(timezone.utc).isoformat(),
        },
        {"file": ("stump_reused.jpg", stump_bytes, "image/jpeg")},
        headers={"Idempotency-Key": f"demo-{suffix}-bad"},
    )
    print(f"   Case {app2_id} -> Permit /verify/{token2} | flags={[f['type'] for f in proof2['flags']]}")


if __name__ == "__main__":
    target = os.environ.get("EMARAM_API_URL", "http://127.0.0.1:8000")
    run_demo(target)
