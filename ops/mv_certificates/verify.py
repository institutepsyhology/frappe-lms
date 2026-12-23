"""Read-only bench checks. No login cookies, mail, database writes or saved PDF output."""
from collections import Counter, defaultdict
from io import BytesIO
import json
from unittest.mock import patch

import frappe
from pypdf import PdfReader

if "cert" not in globals():
    from lms.lms import mv_certificates as cert


def check(value, reason):
    if not value:
        raise AssertionError(reason)


def denied(method, **kwargs):
    try:
        method(**kwargs)
    except frappe.PermissionError:
        return
    raise AssertionError("Expected a permission error")


def pdf_text(blob):
    pdf = PdfReader(BytesIO(blob))
    check(len(pdf.pages) == 1, "Bad page count")
    return " ".join(pdf.pages[0].extract_text().split())


def verify():
    check(frappe.local.site == cert.SITE, "Wrong site")
    rows = frappe.get_all(cert.ISSUE, fields=["name", "source_contact_id", "member", "contact",
                           "issued_at", "certificate_template", "modified"], limit_page_length=0)
    check(len(rows) == 175 and frappe.db.count(cert.TEMPLATE) == 29, "Incomplete migration")
    files = frappe.db.count("File", {"attached_to_doctype": ["in", [cert.ISSUE, cert.TEMPLATE]]})
    before = {r.name: (r.modified, r.issued_at) for r in rows}
    grouped = defaultdict(list)
    for row in rows:
        if row.member:
            grouped[row.member].append(row)
    frappe.set_user("Guest")
    frappe.local.response_headers = {}
    denied(cert.pdf, issue=rows[0].name)
    denied(cert.my_issues, profile=rows[0].source_contact_id)
    denied(cert.my_middle_name)
    status = Counter()
    picked = {}
    for member, items in grouped.items():
        frappe.set_user(member)
        frappe.local.response_headers = {}
        own = items[0].source_contact_id
        actual = cert.my_issues(profile=own)
        if not frappe.db.get_value("User", member, "enabled"):
            check(not actual, "Disabled user")
            status["disabled"] += len(items)
            continue
        check(cert.my_middle_name() == (frappe.db.get_value("User", member, "middle_name") or ""),
              "Wrong middle name")
        check({r["id"]: r["issued_at"] for r in actual} ==
              {r.name: str(r.issued_at) for r in items}, "Wrong list")
        check("no-store" in frappe.local.response_headers["Cache-Control"], "List cache policy")
        status["listed"] += len(items)
        for row in items:
            picked.setdefault(row.certificate_template, row)
    check(status["listed"] == 169 and status["disabled"] == 4, "Unexpected account status")
    sample = next(row for row in picked.values() if "System Manager" not in frappe.get_roles(row.member))
    frappe.set_user(sample.member)
    frappe.local.response_headers = {}
    check(not frappe.has_permission(cert.ISSUE, "read"), "Raw registry visible")
    check(not frappe.has_permission(cert.TEMPLATE, "read"), "Template registry visible")
    wrong = next(r for r in rows if r.member and r.member != sample.member)
    check(not cert.my_issues(profile=wrong.source_contact_id), "Other profile")
    denied(cert.pdf, issue=wrong.name)
    denied(cert.pdf, issue="../1")
    denied(cert.preview, template=sample.certificate_template)
    with patch.object(frappe.local, "site", "other.invalid"):
        denied(cert.pdf, issue=sample.name)
    profile = cert._user()
    dates = []
    for name, mode in (("Семён", "0"), ("Сергей", "1")):
        # Replace only the read result for this call. No change to any real User.
        fake = frappe._dict(profile)
        fake.update(first_name=name, middle_name="Тестович", last_name="Образцов")
        with patch.object(cert, "_user", return_value=fake):
            frappe.local.response = frappe._dict()
            cert.pdf(issue=sample.name, download=mode)
        check(frappe.local.response.display_content_as == ("inline" if mode == "0" else "attachment"),
              "Wrong disposition")
        check("no-store" in frappe.local.response_headers["Cache-Control"], "PDF cache policy")
        text = pdf_text(frappe.local.response.filecontent)
        check("Образцов " + name + " Тестович" in text, "Wrong name")
        date = sample.issued_at.strftime("%d.%m.%Y")
        check(date in text, "Date changed")
        dates.append(date)
    check(dates[0] == dates[1], "Issue date not stable")
    art = cert._template(sample.certificate_template)
    art.number_block = json.dumps(dict(visible=True, x=310, y=70, align="right", color="000000",
                                       size=14, font="arial", max_width=140, prefix="N-"))
    art.date_block = art.name_block = json.dumps({"visible": False})
    check(pdf_text(cert.render(art, {}, None, "00129")) == "N-00129", "Independent blocks")
    frappe.set_user("Administrator")
    frappe.local.response_headers = {}
    # Confirm the current user/contact fields and original issue date on each design used.
    for key in {r.certificate_template for r in rows}:
        row = next(r for r in rows if r.certificate_template == key)
        frappe.local.response = frappe._dict()
        cert.pdf(issue=row.name)
        text = pdf_text(frappe.local.response.filecontent)
        check(row.issued_at.strftime("%d.%m.%Y") in text, "Date missing")
        status["designs"] += 1
    for row in rows:
        if row.contact:
            frappe.local.response = frappe._dict()
            cert.pdf(issue=row.name)
            check(row.issued_at.strftime("%d.%m.%Y") in pdf_text(frappe.local.response.filecontent),
                  "Contact issue")
            status["contact"] += 1
    after = frappe.get_all(cert.ISSUE, fields=["name", "modified", "issued_at"], limit_page_length=0)
    check(before == {r.name: (r.modified, r.issued_at) for r in after}, "Issue changed")
    check(files == 0 == frappe.db.count("File", {"attached_to_doctype": ["in", [cert.ISSUE, cert.TEMPLATE]]}),
          "Unexpected attachment")
    print("Passed", dict(status), "live names, dates, permissions, dispositions, zero attachments")


if __name__ == "__main__":
    if not getattr(frappe.local, "site", None):
        frappe.init(site=cert.SITE)
        frappe.connect()
    try:
        verify()
    finally:
        frappe.db.rollback()
