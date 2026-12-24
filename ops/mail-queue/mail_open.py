"""Per-recipient open events and the authorised list projection for Email Queue."""
from email import policy
from email.parser import HeaderParser
from hashlib import sha256
import quopri
import re
import secrets

import frappe
from frappe.utils import get_imaginary_pixel_response, now_datetime
from werkzeug.wrappers import Response

EXPIRED = "Reset link expired while outbound email was muted. Do not retry. Request a new link."
PIXEL = "/api/method/lms.lms.mail_open.pixel"


def tracking_html(ctx, recipient):
    ctx._mq_mark = None
    doc = ctx.queue_doc
    account = ctx.email_account_doc
    host = frappe.conf.get("host_name", "").rstrip("/")
    if (not account or not account.track_email_status or not doc.name
            or not recipient or host != "https://" + frappe.local.site
            or ctx.message_placeholder("tracker") not in doc.message):
        return ""
    token = secrets.token_urlsafe(24)
    ctx._mq_mark = (recipient, sha256(token.encode("ascii")).hexdigest())
    # Encode in the same way as the framework's quoted-printable HTML template.
    image = f'<img src="{host}{PIXEL}?t={token}" width="1" height="1" alt="" style="border:0">'
    return quopri.encodestring(image.encode("ascii")).decode("ascii")


def record_open(digest):
    # First request wins. Do not move the recipient's modified (dispatch) time.
    frappe.db.sql("""
        UPDATE `tabEmail Queue Recipient`
           SET custom_mq_opened_at=%s
         WHERE custom_mq_token_hash=%s AND custom_mq_opened_at IS NULL
           AND status='Sent' AND parenttype='Email Queue'
         LIMIT 1
    """, (now_datetime(), digest))


@frappe.whitelist(allow_guest=True, methods=["GET"])
def pixel(t: str = ""):
    """An opaque capability marks only its own recipient, never returns event data."""
    from frappe.core.doctype.communication.email import commit_after_response

    if (frappe.conf.get("mail_open_tracking") == 1
            and frappe.request.method == "GET" and re.fullmatch("[A-Za-z0-9_-]{32}", t or "")):
        digest = sha256(t.encode("ascii")).hexdigest()
        commit_after_response(lambda: record_open(digest))
    return Response(get_imaginary_pixel_response()["filecontent"], mimetype="image/png", headers={
        "Cache-Control": "private, no-store, max-age=0", "X-Content-Type-Options": "nosniff"
    })


def subject(headers):
    try:
        header = HeaderParser(policy=policy.default).parsestr(headers or "").get("Subject")
        value = str(header or "")
    except (ValueError, TypeError, IndexError, UnicodeError, LookupError):
        value = ""
    return re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]+", " ", value).strip()[:512] or "Без темы"


@frappe.whitelist(methods=["POST"])
@frappe.read_only()
def summary(queue_ids: str):
    if (frappe.conf.get("mail_open_tracking") != 1
            or not frappe.has_permission("Email Queue", "read")):
        raise frappe.PermissionError
    queue_ids = frappe.parse_json(queue_ids)
    if not isinstance(queue_ids,list) or len(queue_ids) > 200 or not all(
        isinstance(x,str) and 0 < len(x) <= 140 for x in queue_ids
    ):
        raise frappe.ValidationError
    if not queue_ids:
        return []
    # Resolve each page through the native permission filter before accessing raw headers.
    visible = frappe.get_list("Email Queue", filters={"name":["in",queue_ids]},
                              fields=["name"], limit_page_length=200, pluck="name")
    if not visible:
        return []
    records = frappe.db.sql("""
        SELECT name, creation, status, communication,
               SUBSTRING_INDEX(REPLACE(LEFT(message,32768),CHAR(13),''), CHAR(10,10), 1) AS headers,
               (status='Error' AND redact_message_after_send=1 AND error=%s) AS expired
        FROM `tabEmail Queue` WHERE name IN %s
    """, (EXPIRED, visible), as_dict=True)
    stats = {r.parent:r for r in frappe.db.sql("""
        SELECT parent,COUNT(*) AS total,SUM(status='Sent') AS sent,
               MAX(IF(status='Sent', modified, NULL)) AS last_sent,
               SUM(status='Sent' AND COALESCE(custom_mq_token_hash,'')!='') AS tracked,
               SUM(status='Sent' AND custom_mq_opened_at IS NOT NULL) AS opens,
               MIN(IF(status='Sent',custom_mq_opened_at,NULL)) AS opened_at
        FROM `tabEmail Queue Recipient`
        WHERE parent IN %s AND parenttype='Email Queue' GROUP BY parent
    """, (visible,), as_dict=True)}
    refs = list({r.communication for r in records if r.communication})
    communications = {}
    if refs and frappe.has_permission("Communication","read"):
        unique = frappe.db.sql_list("""
            SELECT communication FROM `tabEmail Queue`
            WHERE communication IN %s GROUP BY communication HAVING COUNT(*)=1
        """, (refs,))
        if unique:
            communications = {c.name:c for c in frappe.get_list("Communication", filters={
                "name":["in",unique], "sent_or_received":"Sent", "communication_medium":"Email"},
                fields=["name","read_by_recipient","read_by_recipient_on","delivery_status"],
                limit_page_length=200)}
    return [project(r,stats.get(r.name) or {},communications.get(r.communication) or {}) for r in records]


def project(row, counts, comm):
    total, sent, tracked, opens = [int(counts.get(k) or 0) for k in ("total","sent","tracked","opens")]
    legacy = bool(comm.get("read_by_recipient") or comm.get("delivery_status") in ("Opened","Read"))
    return dict(queue_id=row.name, created_at=row.creation, queue_status=row.status,
                subject=subject(row.headers), expired_reset=bool(row.expired),
                recipient_count=total, sent_count=sent, last_sent=counts.get("last_sent"),
                tracked_count=tracked, open_count=opens, has_open=legacy,
                opened_at=counts.get("opened_at") or comm.get("read_by_recipient_on"),
                has_complaint=comm.get("delivery_status")=="Marked As Spam")
