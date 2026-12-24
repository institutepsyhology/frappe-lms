"""Read-only check in a dedicated bench process. Only aggregate counts leave the process."""

from collections import Counter
from contextlib import closing
from io import BytesIO
import json
import os
import time

import frappe
from pypdf import PdfReader

from lms.lms import mv_certificates as cert


def compact(text):
    return "".join(text.split())


def expected_fields(template, row, person):
    name, date, number = (json.loads(template[key]) for key in cert.BLOCKS)
    if name["visible"]:
        yield "name", cert._printed_name(name, person, row.get("name_override"))
    if date["visible"]:
        yield "date", cert._printed_date(date, row.issued_at, row.get("date_override"))
    if number["visible"]:
        value = cert._certificate_number(number, row.issued_at, row.name, row.certificate_number)
        yield "number", value if row.certificate_number else (number.get("prefix", "") + value if value else "")


def check_issue(template, row, person, overrides):
    if not person or not cert._recipient_matches(person, row):
        raise ValueError("Recipient mismatch")
    data = cert.render(template, person, row.issued_at, row.certificate_number,
                       serial_id=row.name, **{key: row.get(key) for key in overrides})
    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        raise ValueError("Incomplete PDF")
    with BytesIO(data) as stream, closing(PdfReader(stream)) as reader:
        if len(reader.pages) != 1:
            raise ValueError("Unexpected page count")
        text = compact(reader.pages[0].extract_text())
    expected = {key: compact(value) for key, value in expected_fields(template, row, person)}
    if not all(expected.values()) or text != "".join(expected.values()):
        raise ValueError("Unexpected printed text")
    return expected.keys()


def verify():
    school = cert.current_config()
    rows = frappe.get_all(
        school.issue, limit_page_length=0,
        fields=["name", "member", "contact", "source_contact_id", "certificate_template",
                "issued_at", "certificate_number", *school.override_fields],
    )
    users = cert._recipients(rows, "User", "member")
    contacts = cert._recipients(rows, "Contact", "contact")
    templates = {t.name: t for t in frappe.get_all(
        school.template, limit_page_length=0,
        fields=["name", *cert.BLOCKS, "design_width", "artwork", "artwork_sha256"],
    )}
    attachments = frappe.db.count("File", {"attached_to_doctype": school.issue})
    frappe.db.rollback()  # Release the read transaction before rendering.
    stats = Counter(templates=len(templates), issues=len(rows), attachments=attachments)
    for index, row in enumerate(rows, 1):
        try:
            person = users.get(row.member) if row.member else contacts.get(row.contact)
            fields = check_issue(templates[row.certificate_template], row, person, school.override_fields)
            stats.update(fields)
            stats["valid"] += 1
        except Exception as error:
            # Do not log exception messages. They can contain a name or a document ID.
            stats["error_" + type(error).__name__] += 1
        if index % 400 == 0:
            print(school.account, index, "checked", stats["valid"], "valid", flush=True)
            time.sleep(0.15)
    print(school.account, dict(stats), flush=True)
    if not rows or stats["valid"] != len(rows) or attachments:
        raise RuntimeError("Certificate audit failed")


if __name__ == "__main__":
    os.nice(12)
    for site in (cert.SITE, cert.IOMP_SITE):
        frappe.init(site=site)
        frappe.connect()
        try:
            verify()
        finally:
            frappe.db.rollback()
            frappe.destroy()
