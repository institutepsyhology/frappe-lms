"""Run in a dedicated bench session. All test records are rolled back, including on failure."""

import base64
from io import BytesIO
import json
from secrets import token_hex
from unittest.mock import patch

import frappe
from pypdf import PdfReader
from werkzeug.wrappers import Request

if "cert" not in globals():
    from lms.lms import mv_certificates as cert


STAMP = "2020-02-29 23:59:58"
SERIAL = "00129"


def check(value, reason):
    if not value:
        raise AssertionError(reason)


def call(method, *, expect=None, **kwargs):
    """Do not echo Frappe messages, query strings, payloads or recipients."""
    frappe.local.response_headers = {}
    frappe.local.response = frappe._dict()
    try:
        result = method(**kwargs)
    except Exception as exc:
        if expect and isinstance(exc, expect):
            return
        raise AssertionError(method.__name__ + " raised " + type(exc).__name__) from None
    check(expect is None, method.__name__ + " accepted a forbidden operation")
    return result


def save(method, payload, expect=None):
    return call(method, payload=json.dumps(payload, ensure_ascii=False), expect=expect)


def recipients():
    # Only reference existing active accounts. Never edit User, Contact, or their imported awards.
    result = {}
    for row in frappe.get_all(cert.ISSUE, fields=["member", "source_contact_id", "certificate_template"],
                              order_by="name asc", limit_page_length=0):
        if not row.member or row.member in result or not row.source_contact_id:
            continue
        account = frappe.db.get_value("User", row.member, ["enabled", "user_type"], as_dict=True)
        if not account or not account.enabled or account.user_type != "Website User":
            continue
        if "System Manager" in frappe.get_roles(row.member):
            continue
        result[row.member] = row
        if len(result) == 2:
            return list(result.values())
    raise AssertionError("Need two distinct active MV learners")


def denied_methods(template, issue, owner):
    denied = frappe.PermissionError
    call(cert.template_detail, template=template["id"], expect=denied)
    call(cert.search_students, query=owner.source_contact_id, expect=denied)
    call(cert.preview, template=template["id"], expect=denied)
    save(cert.save_template, template, denied)
    save(cert.save_issue, issue, denied)
    call(cert.delete_issue, issue=issue["id"], modified=issue["modified"], expect=denied)


def access_checks(template, issue, owner, other):
    try:
        for user in ("Guest", owner.member, other.member):
            frappe.set_user(user)
            denied_methods(template, issue, owner)
            if user != owner.member:
                call(cert.pdf, issue=issue["id"], expect=frappe.PermissionError)
        frappe.set_user("Administrator")
        for request in (Request.from_values(query_string={"personalLearning": "1"}),
                        Request.from_values(headers={"X-LMS-Personal-Learning": "1"})):
            with patch.object(frappe.local, "request", request, create=True):
                denied_methods(template, issue, owner)
                call(cert.pdf, issue=issue["id"], expect=frappe.PermissionError)
    finally:
        frappe.set_user("Administrator")


def student_copy(owner, other, issue):
    try:
        frappe.set_user(other.member)
        call(cert.pdf, issue=issue["id"], expect=frappe.PermissionError)
        frappe.set_user(owner.member)
        mine = call(cert.my_issues, profile=owner.source_contact_id)
        check([i["issued_at"] for i in mine if i["id"] == issue["id"]] == [STAMP], "Wrong owner or date")
        for download, mode in (("0", "inline"), ("1", "attachment")):
            call(cert.pdf, issue=issue["id"], download=download)
            check(frappe.local.response.display_content_as == mode, "Wrong disposition")
            check("no-store" in frappe.local.response_headers.get("Cache-Control", ""), "PDF cache policy")
            pdf = PdfReader(BytesIO(frappe.local.response.filecontent))
            check(len(pdf.pages) == 1, "Wrong PDF page count")
            text = "".join(pdf.pages[0].extract_text().split())
            check("29.02.2020" in text and SERIAL in text, "PDF lost original date or serial")
    finally:
        frappe.set_user("Administrator")


def check_automatic(issue, expected):
    result = call(cert.registry)
    item = next(r for r in result["issues"] if r["id"] == issue["id"])
    check(item["number"] == expected and item["number_override"] == "", "Wrong automatic number")
    check(item["issued_at"] == STAMP and item["modified"] == issue["modified"], "Changed issue")
    for mode in ("0", "1"):
        call(cert.pdf, issue=issue["id"], download=mode)
        reader = PdfReader(BytesIO(frappe.local.response.filecontent))
        text = "".join(reader.pages[0].extract_text().split())
        check(expected in text and "29.02.2020" in text, "Automatic PDF number or issue date changed")


def series_value():
    rows = frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE `name`=%s", (cert._ISSUE_SERIES,))
    return rows[0][0] if rows else None


def exercise(created):
    validation = frappe.ValidationError
    stale = frappe.TimestampMismatchError
    owner, other = recipients()
    # Validate every existing design as an editor input, without writing to it.
    for key in created["before_templates"]:
        current = call(cert.template_detail, template=key)
        raw, width, height = cert._artwork(current["artwork"], True)
        check(raw.startswith(b"\xff\xd8") and width and height, "Invalid blank")
        design = current["design_width"]
        for field in cert.BLOCKS:
            normalized = cert._block(field, current[field], design, design * height / width)
            check(normalized == current[field], "Original layout would change in the editor")
    hits = call(cert.search_students, query=owner.source_contact_id)
    check(any(item["member"] == owner.member and item["contact_id"] == owner.source_contact_id
              and isinstance(item["label"], str) for item in hits), "Student search by contact ID failed")
    original = call(cert.template_detail, template=owner.certificate_template)
    check(original["date_block"]["visible"] and original["date_block"]["format"] == "%d.%m.%Y",
          "Expected an existing date-bearing design")
    check(base64.b64decode(original["artwork"], validate=True).startswith(b"\xff\xd8"), "Not a JPEG")
    # Deliberately exclude the original ID, version and count from every write.
    template = {k: original[k] for k in ("design_width", "artwork", *cert.BLOCKS)}
    template.update(title="Проверка МВ " + token_hex(6), number_block={"visible": False})
    save(cert.save_template, dict(template, artwork="invalid"), validation)
    save(cert.save_template, dict(template, title=""), validation)
    saved = save(cert.save_template, template)
    check(saved["id"] not in created["before_templates"], "Template creation did not allocate a fresh ID")
    created["template"] = saved["id"]
    template.update(saved)
    template.pop("artwork")
    detail = call(cert.template_detail, template=saved["id"])
    created_artwork = detail["artwork"]
    check(detail["count"] == 0 and detail["title"] == template["title"] and
          detail["modified"] == saved["modified"], "Incorrect new template")
    save(cert.save_template, {k: v for k, v in template.items() if k != "modified"}, (validation, stale))
    save(cert.save_template, dict(template, date_block=dict(template["date_block"], x=-10)), validation)

    # Use a complete, valid number block on the opposite side of the date.
    date = template["date_block"]
    width = float(template["design_width"])
    serial = {key: date[key] for key in ("font", "size", "color", "visible", "y")}
    serial.update(x=round(width * (0.66 if date["x"] < width / 2 else 0.1), 2),
                  align="left", max_width=round(width * 0.23, 2), pattern="MV-{year}-{month}{day}-{0000}")
    numbered = dict(template, title=template["title"] + " 2", number_block=serial)
    new_issue = dict(template=template["id"], member=owner.member, issued_at=STAMP, number="")
    save(cert.save_issue, dict(new_issue, issued_at="2020-02-31 00:00:00"), validation)
    blank = save(cert.save_issue, new_issue)
    check(blank["id"] not in created["before_issues"], "Issue creation did not allocate a fresh ID")
    created["issues"].add(blank["id"])
    first_number = max(created["series"] or 0, cert._IMPORT_END) + 1
    check(int(blank["id"]) == first_number, "Wrong first number after migration")
    for bad in ("{bad}", "ABC", "{000}-{00}", "{0000}/{day}", "{0}" * 50):
        save(cert.save_template, dict(numbered, number_block=dict(serial, pattern=bad)), validation)
    detail = call(cert.template_detail, template=template["id"])
    check(detail["count"] == 1 and not detail["number_block"]["visible"]
          and detail["modified"] == template["modified"], "Rejected change affected template")
    updated = save(cert.save_template, numbered)
    check(updated["id"] == saved["id"] and updated["modified"] != saved["modified"], "No template update")
    save(cert.save_template, template, stale)
    numbered.update(updated)
    detail = call(cert.template_detail, template=updated["id"])
    check(detail["number_block"]["visible"] and detail["count"] == 1
          and detail["title"] == numbered["title"] and detail["artwork"] == created_artwork,
          "Incorrect template after update")

    check_automatic(blank, f"MV-2020-0229-{first_number:04d}")
    check(series_value() == first_number, "Reading a PDF advanced the counter")
    check(call(cert.delete_issue, issue=blank["id"], modified=blank["modified"])["id"] == blank["id"],
          "Blank issue deletion failed")

    # A different template, mask and recipient still use the next school-wide ID.
    second = dict(template, title="Проверка МВ " + token_hex(6), artwork=created_artwork,
                  number_block=dict(serial, pattern="B-{000000}"))
    for key in ("id", "modified"):
        second.pop(key)
    created["other_template"] = save(cert.save_template, second)["id"]
    another = save(cert.save_issue, dict(new_issue, template=created["other_template"], member=other.member))
    created["issues"].add(another["id"])
    check(int(another["id"]) == first_number + 1, "Deleted number reused or sequence reset")
    check_automatic(another, f"B-{first_number + 1:06d}")
    check(cert._certificate_number({"visible": True, "pattern": "{0}"}, STAMP, "123", "") == "123",
          "Number was truncated")
    new_issue["number"] = "00128"
    issued = save(cert.save_issue, new_issue)
    check(int(issued["id"]) == first_number + 2, "Manual override changed the sequence")
    check(issued["id"] not in created["before_issues"], "Refusing to touch existing issue")
    created["issues"].add(issued["id"])
    first = dict(new_issue, **issued)
    access_checks(numbered, first, owner, other)
    save(cert.save_issue, {k: v for k, v in first.items() if k != "modified"}, (validation, stale))
    edit = dict(first, number=SERIAL)
    edit.pop("member")
    changed = save(cert.save_issue, edit)
    check(changed["id"] == issued["id"] and changed["modified"] != issued["modified"], "No issue update")
    save(cert.save_issue, first, stale)
    call(cert.delete_issue, issue=issued["id"], modified=issued["modified"], expect=stale)
    edit.update(changed)
    student_copy(owner, other, edit)
    reassigned = save(cert.save_issue, dict(edit, member=other.member))
    check(reassigned["id"] == issued["id"] and reassigned["modified"] != changed["modified"],
          "Issue reassignment failed")
    student_copy(other, owner, reassigned)
    registry = call(cert.registry)
    check(registry["can_manage"] is True, "Administrator controls disabled")
    items = [r for r in registry["issues"] if r["id"] == issued["id"]]
    check(len(items) == 1 and items[0]["modified"] == reassigned["modified"]
          and items[0]["issued_at"] == STAMP and items[0]["number"] == SERIAL
          and items[0]["number_override"] == SERIAL
          and items[0]["contact_id"] == other.source_contact_id, "Wrong registry entry after download")
    restored = save(cert.save_issue, dict(edit, **reassigned, number="  "))
    check_automatic(restored, f"MV-2020-0229-{first_number + 2:04d}")
    check(series_value() == first_number + 2, "Editing changed the sequence")
    removed = call(cert.delete_issue, issue=issued["id"], modified=restored["modified"])
    check(removed["id"] == issued["id"] and not frappe.db.exists(cert.ISSUE, issued["id"]), "Deletion failed")
    check(call(cert.template_detail, template=template["id"])["count"] == 0, "Wrong final issue count")


def suppress_cleanup(method, **kwargs):
    # delete_doc schedules framework housekeeping after commit. Nothing is
    # committed here. Never enqueue work, and fail on unrelated background jobs.
    check(method == "frappe.model.delete_doc.delete_dynamic_links"
          and kwargs.get("enqueue_after_commit"), "Unexpected job")


def verify():
    check(frappe.local.site == cert.SITE, "Wrong site")
    db = frappe.local.db
    check(not db.transaction_writes, "A clean bench session is required")
    previous = frappe.session.user
    created = {"issues": set(), "series": series_value()}
    try:
        frappe.set_user("Administrator")
        db.begin()
        created["before_templates"] = set(frappe.get_all(cert.TEMPLATE, pluck="name", limit_page_length=0))
        created["before_issues"] = set(frappe.get_all(cert.ISSUE, pluck="name", limit_page_length=0))
        with patch.object(db, "commit", side_effect=AssertionError("Unexpected commit")), \
                patch.object(frappe, "sendmail", side_effect=AssertionError("Unexpected mail")), \
                patch.object(frappe, "enqueue", side_effect=suppress_cleanup):
            exercise(created)
    finally:
        db.rollback()
        frappe.local.response = frappe._dict()
        frappe.set_user(previous)
    check(not db.exists(cert.TEMPLATE, created["template"]), "Test template survived rollback")
    check(not db.exists(cert.TEMPLATE, created["other_template"]), "Other test template survived rollback")
    check(series_value() == created["series"], "Sequence survived rollback")
    check(all(not db.exists(cert.ISSUE, key) for key in created["issues"]), "Test issue survived rollback")
    print("Passed admin CRUD, shared sequence, masks, overrides, date, stale writes, access and series rollback")


if __name__ == "__main__":
    if not getattr(frappe.local, "site", None):
        frappe.init(site=cert.SITE)
        frappe.connect()
    try:
        verify()
    finally:
        frappe.db.rollback()
