"""Execute once in a clean, connected IOMP bench session after migration.

exec(compile(source, "verify_iomp.py", "exec"), {"cert": cert, "frappe": frappe})
The supplied cert module is the complete overlay. Never save PDFs or log recipients.
"""

from collections import Counter
from io import BytesIO
import json
from secrets import token_hex
from unittest.mock import patch

from pypdf import PdfReader
from werkzeug.wrappers import Request


STAMP = "2020-02-29 23:59:58"
DATE = "29.02.2020"
AUTO = "IOMP-20200229-06743"
MANUAL = "TEST-00042"


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def call(method, *, denied=False, **kwargs):
    frappe.local.response = frappe._dict()
    frappe.local.response_headers = {}
    try:
        value = method(**kwargs)
    except frappe.PermissionError:
        if denied:
            check(not frappe.local.response.get("filecontent"), "Denied request returned a document")
            return
        raise AssertionError(method.__name__ + " unexpectedly denied") from None
    except Exception as exc:
        raise AssertionError(method.__name__ + " raised " + type(exc).__name__) from None
    check(not denied, method.__name__ + " allowed forbidden access")
    policy = frappe.local.response_headers.get("Cache-Control", "")
    check("private" in policy and "no-store" in policy, "Unsafe response cache policy")
    return value


def save(method, data, *, denied=False):
    return call(method, payload=json.dumps(data, ensure_ascii=False), denied=denied)


def document(issue, download="0"):
    call(cert.pdf, issue=issue, download=download)
    response = frappe.local.response
    check(response.content_type == "application/pdf" and
          response.display_content_as == ("attachment" if download == "1" else "inline"), "Bad PDF response")
    reader = PdfReader(BytesIO(response.filecontent))
    check(len(reader.pages) == 1, "Unexpected page count")
    text = "".join(reader.pages[0].extract_text().split())
    check(text, "Empty PDF")
    return text


def series(school):
    rows = frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE `name`=%s", (school.issue_series,))
    return rows[0][0] if rows else None


def snapshot(school):
    designs = frappe.get_all(school.template, fields=["name", "title", "modified", "design_width",
                             "artwork_sha256", *cert.BLOCKS], limit_page_length=0)
    rows = frappe.get_all(school.issue, fields=["name", "member", "contact", "source_contact_id",
                          "issued_at", "modified", "certificate_template", "certificate_number",
                          *school.override_fields], limit_page_length=0)
    return {row.name: row for row in designs}, {row.name: row for row in rows}, series(school)


def no_artifacts(school):
    kinds = ["in", [school.template, school.issue]]
    check(not frappe.db.count("File", {"attached_to_doctype": kinds}), "Unexpected certificate attachment")
    check(not frappe.db.count("Email Queue", {"reference_doctype": kinds}), "Unexpected certificate mail")


def imported(designs, rows):
    check(len(designs) == 80 and len(rows) == 6594 and max(map(int, rows)) == 6742, "Incomplete IOMP import")
    contacts = [r for r in rows.values() if r.contact]
    check(len(contacts) == 7 and len({r.contact for r in contacts}) == 6, "Wrong Contact bindings")
    check(all(bool(r.member) != bool(r.contact) and r.source_contact_id for r in rows.values()),
          "Missing or ambiguous recipient")
    data = call(cert.registry)
    check(data["mode"] == "staff" and data["can_manage"] is True, "Missing administrator access")
    counts = Counter(r.certificate_template for r in rows.values())
    check(len(data["templates"]) == 80 and {d["id"]: (d["title"], d["count"]) for d in data["templates"]} ==
          {key: (d.title, counts[key]) for key, d in designs.items()}, "Wrong template counts or titles")
    check(len(data["issues"]) == 6594 and {i["id"] for i in data["issues"]} == rows.keys(),
          "Missing or duplicate registry issues")
    for item in data["issues"]:
        r = rows[item["id"]]
        check(item["available"] and item["contact_id"] == r.source_contact_id and
              item["template"] == r.certificate_template and item["title"] == designs[r.certificate_template].title
              and item["issued_at"] == str(r.issued_at) and item["modified"] == str(r.modified)
              and item["number_override"] == (r.certificate_number or ""), "Wrong registry binding or metadata")
        check("@" not in item["recipient"] and not {"member", "contact", "email", "artwork"} & item.keys(),
              "Private profile data in registry")
        for field in ("name_override", "date_override"):
            check(field not in item and item["has_" + field] == bool((r[field] or "").strip()),
                  "Wrong print override visibility")
    for row in contacts:
        document(row.name)
    for field in ("name_override", "date_override"):
        row = next((r for r in rows.values() if (r[field] or "").strip()), None)
        if row:
            detail = call(cert.issue_detail, issue=row.name)
            check(detail[field] == row[field] and detail["modified"] == str(row.modified),
                  "Lost imported print override")


def learners(designs, rows):
    """Find two unrelated enabled learners with dated, dynamic dative awards."""
    suitable = set()
    for key, design in designs.items():
        name, date, number = (json.loads(design[field]) for field in cert.BLOCKS)
        if (name["visible"] and name.get("decline") and name.get("pattern") == "{last_name} {name} {middle_name}"
                and date["visible"] and date["format"] == "%d.%m.%Y" and number["visible"]):
            suitable.add(key)
    selected = []
    for row in rows.values():
        if (not row.member or row.certificate_template not in suitable or row.name_override or row.date_override
                or any(row.member == s.member or row.source_contact_id == s.source_contact_id for s in selected)):
            continue
        user = frappe.db.get_value("User", row.member, ["enabled", "user_type"], as_dict=True)
        if (user and user.enabled and user.user_type == "Website User"
                and "System Manager" not in frappe.get_roles(row.member)):
            selected.append(row)
            if len(selected) == 2:
                return selected
    raise AssertionError("Need two enabled IOMP learners with dated, dynamic awards")


def personal(school, designs, rows, owner, other):
    for student, foreign in ((owner, other), (other, owner)):
        frappe.set_user(student.member)
        expected = {r.name: (designs[r.certificate_template].title, str(r.issued_at))
                    for r in rows.values() if r.member == student.member}
        data = call(cert.registry)
        check(set(data) == {"mode", "issues"} and data["mode"] == "own", "Wrong learner scope")
        mine = call(cert.my_issues, profile=student.source_contact_id)
        check(data["issues"] == mine and len(mine) == len(expected)
              and all(set(i) == {"id", "title", "issued_at"} for i in mine)
              and {i["id"]: (i["title"], i["issued_at"]) for i in mine} == expected, "Wrong personal issues")
        check(not call(cert.my_issues, profile=foreign.source_contact_id), "Foreign profile visible")
        check(not frappe.has_permission(school.issue, "read") and not frappe.has_permission(school.template, "read"),
              "Learner can read the raw ledger")
        call(cert.pdf, issue=foreign.name, denied=True)
        call(cert.pdf, issue=next(r.name for r in rows.values() if r.contact), denied=True)
        call(cert.preview, template=student.certificate_template, denied=True)
        profile = cert._user()
        check(call(cert.my_middle_name) == (profile.middle_name or ""), "Wrong middle name")
        # Substitute a copy of the read result only. No writes to User or Contact.
        for mode, given, expected_name in (("0", "Анна", "ТестовойАннеИвановне"),
                                            ("1", "Мария", "ТестовойМарииИвановне")):
            person = frappe._dict(profile)
            person.update(first_name=given, last_name="Тестова", middle_name="Ивановна")
            with patch.object(cert, "_user", return_value=person):
                text = document(student.name, mode)
            check(expected_name in text and student.issued_at.strftime("%d.%m.%Y") in text,
                  "Dynamic name, declension or imported date mismatch")
        check(cert._user() == profile, "Profile changed")
    frappe.set_user("Administrator")


def forbidden(owner, template, issue):
    call(cert.template_detail, template=template["id"], denied=True)
    call(cert.issue_detail, issue=issue["id"], denied=True)
    call(cert.search_students, query=owner.source_contact_id, denied=True)
    save(cert.save_template, template, denied=True)
    save(cert.save_issue, issue, denied=True)
    call(cert.delete_issue, issue=issue["id"], modified=issue["modified"], denied=True)


def exercise(school, designs, rows, owner, other):
    original = call(cert.template_detail, template=owner.certificate_template)
    # Never pass an imported ID or its version to a write endpoint.
    clone = {k: original[k] for k in ("artwork", "design_width", *cert.BLOCKS)}
    clone.update(title="Проверка ИОМП " + token_hex(6), name_block=dict(clone["name_block"], decline=False))
    saved = save(cert.save_template, clone)
    check(saved["id"] not in designs, "No fresh template ID")
    clone.pop("artwork")
    clone.update(saved)
    issue = dict(template=saved["id"], member=owner.member, issued_at=STAMP, number="")
    auto = save(cert.save_issue, issue)
    check(auto["id"] == "6743" and auto["id"] not in rows, "Unexpected first IOMP number")
    clone.update(title=clone["title"] + " 2", name_block=dict(clone["name_block"], decline=True),
                 number_block=dict(clone["number_block"], prefix="", pattern="№ IOMP-{year}{month}{day}-{00000}"))
    changed = save(cert.save_template, clone)
    check(changed["id"] == saved["id"] and changed["modified"] != saved["modified"], "Template update failed")
    clone.update(changed)
    detail = call(cert.template_detail, template=changed["id"])
    check(detail["count"] == 1 and detail["title"] == clone["title"] and detail["name_block"]["decline"]
          and detail["number_block"]["pattern"] == clone["number_block"]["pattern"], "Wrong template after edit")
    manual = dict(issue, number=MANUAL, name_override="Проверка", date_override="01.03.2020")
    manual.update(save(cert.save_issue, manual))
    check(manual["id"] == "6744" and manual["id"] not in rows, "Unexpected second IOMP number")
    text = document(manual["id"])
    check(MANUAL in text and "Проверка" in text and "01.03.2020" in text, "Missing manual print fields")
    manual.update(name_override="", date_override="")
    manual.update(save(cert.save_issue, manual))
    data = call(cert.registry)
    items = {item["id"]: item for item in data["issues"]}
    for record, number, override in ((auto, "№ " + AUTO, ""), (manual, MANUAL, MANUAL)):
        item = items[record["id"]]
        check(item["number"] == number and item["number_override"] == override and item["issued_at"] == STAMP
              and item["modified"] == record["modified"], "Wrong number or timestamp after edit")
    for user in ("Guest", other.member, owner.member):
        frappe.set_user(user)
        forbidden(owner, clone, manual)
        if user == "Guest":
            call(cert.registry, denied=True)
            call(cert.my_middle_name, denied=True)
            call(cert.my_issues, profile=owner.source_contact_id, denied=True)
            call(cert.pdf, issue=owner.name, denied=True)
        for record, number in ((auto, AUTO), (manual, MANUAL)):
            if user != owner.member:
                call(cert.pdf, issue=record["id"], download="1", denied=True)
                continue
            for mode in ("0", "1"):
                text = document(record["id"], mode)
                check(number in text and DATE in text, "Download changed the issue number or date")
    frappe.set_user("Administrator")
    with patch.object(frappe.local, "request", Request.from_values(headers={"X-LMS-Personal-Learning": "1"}),
                      create=True):
        forbidden(owner, clone, manual)
        call(cert.pdf, issue=manual["id"], denied=True)
    removed = call(cert.delete_issue, issue=manual["id"], modified=manual["modified"])
    check(removed["id"] == "6744" and not frappe.db.exists(school.issue, "6744")
          and call(cert.template_detail, template=clone["id"])["count"] == 1 and series(school) == 6744,
          "Wrong test issue deletion or sequence")


def suppress_cleanup(method, **kwargs):
    # Frappe schedules link cleanup after delete_doc. Never actually enqueue it.
    check(method == "frappe.model.delete_doc.delete_dynamic_links" and kwargs.get("enqueue_after_commit"),
          "Unexpected background job")


def verify():
    check(frappe.local.site == "my-lk.iomp.ru", "Wrong site")
    school = cert.current_config()
    check(school.site == frappe.local.site and school.account == "iomp" and school.import_end == 6742
          and school.template == "IOMP Certificate Template" and school.issue == "IOMP Certificate Issue"
          and school.issue_series == "IOMP Certificate:iomp:issue", "Wrong certificate scope")
    db = frappe.local.db
    check(not db.transaction_writes, "Use a clean, dedicated bench session")
    previous = frappe.session.user
    with patch.object(db, "commit", side_effect=AssertionError("Unexpected commit")) as commit, \
            patch.object(frappe, "sendmail", side_effect=AssertionError("Unexpected mail")) as mail, \
            patch.object(frappe, "enqueue", side_effect=suppress_cleanup):
        try:
            frappe.set_user("Administrator")
            db.begin()
            before = snapshot(school)
            designs, rows, counter = before
            check(counter is None or counter <= 6742, "IOMP numbering already in use")
            no_artifacts(school)
            imported(designs, rows)
            owner, other = learners(designs, rows)
            personal(school, designs, rows, owner, other)
            check(series(school) == counter, "Reading imported PDFs advanced the sequence")
            exercise(school, designs, rows, owner, other)
            no_artifacts(school)
            db.rollback()
            check(snapshot(school) == before, "Registry or sequence changed after rollback")
            no_artifacts(school)
            check(not mail.called and not commit.called, "Mail or commit attempted")
        finally:
            db.rollback()
            frappe.local.response = frappe._dict()
            frappe.local.response_headers = {}
            frappe.set_user(previous)
    print("IOMP passed: 80 templates, 6594 issues, 6587 User and 7 Contact issues (6 contacts), "
          "staff, owners, foreign access, guest, dynamic names, fixed dates, 6743/6744, "
          "template edit, manual fields, test deletion, no mail, rollback")


verify()
