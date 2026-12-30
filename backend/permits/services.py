import base64
from datetime import timedelta
from html import escape
from io import BytesIO
import secrets
import uuid

from django.core.files.base import ContentFile
from django.utils import timezone
import qrcode
from weasyprint import HTML

from accounts.models import Setting
from config.timeutils import to_ist
from .models import Decision, Permit


def next_permit_number() -> str:
    """Generate a unique, never-reused permit number."""
    return f"EM-PRM-{timezone.now().year}-{uuid.uuid4().hex[:8].upper()}"


def get_permit_validity_days() -> int:
    setting = Setting.objects.filter(key="permit_validity_days").first()
    try:
        days = int(setting.value) if setting is not None else 30
        return max(1, days)
    except (TypeError, ValueError):
        return 30


def render_permit_pdf(permit: Permit, decision: Decision, verify_url: str) -> bytes:
    """Render an official QR permit PDF with WeasyPrint."""
    app = permit.application
    parcel = app.parcel
    trees = list(app.trees.all().order_by("id"))
    blocks = list(app.tree_blocks.all().order_by("id"))

    qr_img = qrcode.make(verify_url)
    qr_buf = BytesIO()
    qr_img.save(qr_buf, format="PNG")
    qr_b64 = base64.b64encode(qr_buf.getvalue()).decode("ascii")

    valid_ist = to_ist(permit.valid_until).strftime("%d %b %Y %H:%M IST")
    decided_ist = to_ist(decision.at).strftime("%d %b %Y %H:%M IST")

    tree_rows = "".join(
        f"<tr><td>{escape(t.tag_no or '-')}</td><td>{escape(t.species)}</td><td>{escape(str(t.girth_cm or '-'))} cm</td></tr>"
        for t in trees
    )
    block_rows = "".join(
        f"<li>{escape(b.species)}: {b.count} trees ({escape(str(b.area))} acres)</li>"
        for b in blocks
    )
    replacement_count = decision.conditions.get("replacement_count", "-")
    cond_notes = decision.conditions.get("notes", "")

    sample_banner = (
        '<div style="background:#fff3cd;padding:8px;border:1px solid #d39e00;margin-bottom:12px;">'
        "<strong>SAMPLE PERMIT:</strong> Generated from placeholder pilot rules."
        "</div>"
        if app.is_sample
        else ""
    )

    html = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  body {{ font-family: sans-serif; color: #142216; margin: 28px; font-size: 13px; }}
  h1 {{ color: #1b5e20; margin: 0 0 4px; font-size: 20px; }}
  .box {{ border: 1px solid #b8d0bb; padding: 12px; border-radius: 6px; margin-bottom: 12px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 8px; }}
  th, td {{ border: 1px solid #c9dacb; padding: 6px 8px; text-align: left; }}
  th {{ background: #e8f1e9; }}
</style>
</head>
<body>
  <h1>E-Maram Tree-Cutting Permit</h1>
  <p>Kanniyakumari District | Reference: {escape(app.ref)}</p>
  {sample_banner}
  <div class="box">
    <table style="border:none;">
      <tr>
        <td style="border:none;vertical-align:top;">
          <p><strong>Permit Number:</strong> {escape(permit.number)}</p>
          <p><strong>Status:</strong> {escape(permit.status.upper())}</p>
          <p><strong>Village:</strong> {escape(parcel.village)}</p>
          <p><strong>Survey Number:</strong> {escape(parcel.survey_no)}</p>
          <p><strong>Land Category:</strong> {escape(parcel.category or '-')}</p>
          <p><strong>Valid Until:</strong> {escape(valid_ist)}</p>
          <p><strong>Approved By:</strong> {escape(decision.by.name)} ({escape(decided_ist)})</p>
        </td>
        <td style="border:none;width:150px;text-align:center;vertical-align:top;">
          <img src="data:image/png;base64,{qr_b64}" width="135" height="135" alt="Permit QR" />
          <div style="font-size:10px;word-break:break-all;">Scan to verify</div>
        </td>
      </tr>
    </table>
  </div>

  <div class="box">
    <strong>Approved Trees ({len(trees)} tagged)</strong>
    <table>
      <thead><tr><th>Tag No</th><th>Species</th><th>Girth</th></tr></thead>
      <tbody>{tree_rows or '<tr><td colspan="3">None</td></tr>'}</tbody>
    </table>
    {f'<p><strong>Plantation Blocks:</strong></p><ul>{block_rows}</ul>' if block_rows else ''}
  </div>

  <div class="box">
    <strong>Conditions &amp; Replanting</strong>
    <p><strong>Reason / Decision Note:</strong> {escape(decision.reason)}</p>
    <p><strong>Required Replacement Saplings:</strong> {escape(str(replacement_count))}</p>
    {f'<p><strong>Additional Conditions:</strong> {escape(str(cond_notes))}</p>' if cond_notes else ''}
  </div>

  <p style="font-size:11px;color:#445;">
    Note: The online verification page ({escape(verify_url)}) always shows the current live permit status.
  </p>
</body>
</html>"""
    return HTML(string=html).write_pdf()


def create_permit_for_application(app, decision: Decision, base_url: str) -> Permit:
    """Create a Permit with random token, QR code, and WeasyPrint PDF in private storage."""
    token = secrets.token_urlsafe(24)
    number = next_permit_number()
    valid_until = timezone.now() + timedelta(days=get_permit_validity_days())

    permit = Permit.objects.create(
        application=app,
        number=number,
        token=token,
        valid_until=valid_until,
        status=Permit.Status.VALID,
    )
    verify_url = f"{base_url.rstrip('/')}/verify/{token}"
    pdf_bytes = render_permit_pdf(permit, decision, verify_url)
    permit.pdf_file.save(f"permit-{permit.number}.pdf", ContentFile(pdf_bytes), save=True)
    return permit
