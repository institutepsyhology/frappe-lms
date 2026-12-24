"""Exercise the staff workflow on temporary rows inside a rollback-only bench connection."""

from io import BytesIO
import json
from unittest.mock import patch

import frappe
from PIL import Image
from pypdf import PdfReader
from lms.lms import contact_workspace

if "cert" not in globals():
    from lms.lms import mv_certificates as cert


def check(ok, reason):
    if not ok:
        raise AssertionError(reason)


def call(fn, **params):
    frappe.local.response = frappe._dict()
    frappe.local.response_headers = {}
    result = fn(**params)
    check("no-store" in frappe.local.response_headers.get("Cache-Control", ""), "Unsafe cache settings")
    return result


def save(fn, **fields):
    return call(fn, payload=json.dumps(fields, ensure_ascii=False))


def snapshot(school):
    return (frappe.db.count(school.issue), frappe.db.count(school.template),
            frappe.db.sql("SELECT current FROM tabSeries WHERE name=%s", (school.issue_series,)),
            frappe.db.count("File", {"attached_to_doctype": school.issue}))


def links(school, data):
    ids = {item["contact_id"] for item in data["issues"] if item["contact_id"]}
    check(ids and all(item["contact_url"] == "/lms/settings/contacts/" + item["contact_id"]
                      for item in data["issues"] if item["contact_id"]), "Contact link mismatch")
    filters = {"custom_avo_account": school.account, "custom_avo_contact_id": ["in", list(ids)]}
    matches = {}
    for dt in ("User", "Contact"):
        cols = ["custom_avo_contact_id", "name"] + (["user"] if dt == "Contact" else [])
        for item in frappe.get_all(dt, filters=filters, fields=cols, limit_page_length=0):
            by_type = matches.setdefault(item.custom_avo_contact_id, {})
            check(dt not in by_type, "Ambiguous contact")
            by_type[dt] = item
    check(matches.keys() == ids, "Missing contact")
    examples = set()
    for key, pair in matches.items():
        if len(pair) == 2:
            check(pair["User"].name == pair["Contact"].user, "Ambiguous linked profile")
        kind = "User" if "User" in pair else "Contact"
        if kind not in examples:
            resolved = contact_workspace.resolve_source_id(key)
            check(resolved["kind"] == kind and resolved["name"] == pair[kind].name, "Wrong contact card")
            examples.add(kind)
    print(school.account, "contact IDs", len(ids), "awards", len(data["issues"]),
          "template links", sum(len(t["usage"]) for t in data["templates"]), flush=True)


def exercise(school):
    data = call(cert.registry)
    check(data["mode"] == "staff" and data["can_manage"], "Staff mode")
    links(school, data)
    for item in data["issues"]:
        if int(item["id"]) <= school.import_end:
            check(item["issue_source"] == "import" and not item["issued_by"] and
                  item["created_at"] == item["issued_at"][:19], "Wrong imported metadata")
    rows = frappe.get_all(school.issue, fields=["member", "name"], filters={"member": ["is", "set"]}, limit=60)
    student = next(r.member for r in rows if frappe.db.get_value("User", r.member, "enabled") and
                   frappe.db.get_value("User", r.member, "user_type") == "Website User")
    sample = next(t for t in data["templates"] if "Дата" in t["fields"] and "ФИО" in t["fields"] and t["count"])
    original = call(cert.template_detail, template=sample["id"])
    source = {k: original[k] for k in ("artwork", "design_width", *cert.BLOCKS)}
    source["number_block"] = dict(source["date_block"], x=100, y=50, pattern="№ {0000}-{year}", prefix="")
    usage = []
    for dt, kind in (("LMS Course", "course"), ("Course Lesson", "lesson")):
        ref = frappe.get_all(dt, filters={"custom_avo_account": school.account},
                             fields=["name", "custom_lms_id"], limit=1)[0]
        result = call(cert.search_usage, query=ref.custom_lms_id)
        hit = next(item for item in result if item["kind"] == kind and item["id"] == ref.name)
        check(hit["url"].startswith("/lms/courses/avo/") and hit["title"], "Unusable course or lesson URL")
        usage.append(dict(kind=kind, id=ref.name))
    design = save(cert.save_template, **source, title="Проверка полей", usage=usage)
    detail = call(cert.template_detail, template=design["id"])
    check([u["id"] for u in detail["usage"]] == [u["id"] for u in usage], "Missing usage references")
    name = globals().get("sample_name", "Анна Примерова\nAnna Primerova")
    payload = dict(template=design["id"], member=student, date_override="14.03.2020",
                   name_override=name, number="TEST-2020", issued_by="Guest", issue_source="auto",
                   issued_at="2020-03-14 00:00:00")
    saved = save(cert.save_issue, **payload)
    key = saved["id"]
    first = call(cert.registry)["issues"][0]
    check(first["id"] == key and first["printed_date"] == "14.03.2020" and first["number"] == "TEST-2020"
          and first["created_at"][:10] == str(frappe.utils.now_datetime())[:10]
          and first["issue_source"] == "manual" and first["issued_by"], "Wrong sorting, actor or print date")
    info = call(cert.issue_detail, issue=key)
    check(info["name_override"] == name.replace("\n", "\\n"), "Lost line break")
    audit = ["creation", "issued_at", "issued_by", "issue_source"]
    initial = frappe.db.get_value(school.issue, key, audit)
    check(initial[2] == frappe.session.user and str(initial[1])[:10] == first["created_at"][:10], "Issuer mismatch")
    frappe.set_user(student)
    try:
        own = next(item for item in call(cert.registry)["issues"] if item["id"] == key)
        check(set(own) == {"id", "title", "issued_at"}, "Private issue fields in personal account")
        for method, args in ((cert.search_usage, {"query": "пример"}), (cert.issue_detail, {"issue": key}),
                             (cert.open_contact, {"issue": key})):
            try:
                call(method, **args)
            except frappe.PermissionError:
                continue
            raise AssertionError("Unexpected staff access")
        call(cert.pdf, issue=key, download="1")
        with BytesIO(frappe.local.response.filecontent) as stream:
            text = PdfReader(stream).pages[0].extract_text()
            check(all(line in text for line in name.splitlines()) and "14.03.2020" in text and "TEST-2020" in text
                  and ":" not in text, "Wrong bilingual PDF")
        call(cert.pdf, issue=key, download="1", format="png")
        png = frappe.local.response.filecontent
        with Image.open(BytesIO(png)) as image:
            check(image.format == "PNG", "Wrong image")
            image.verify()
    finally:
        frappe.set_user("Administrator")
    saved = save(cert.save_issue, **saved, template=design["id"], date_override="", name_override="", number="")
    changed = call(cert.registry)["issues"][0]
    check(changed["id"] == key and not changed["has_name_override"] and not changed["has_date_override"]
          and changed["number"] == "№ " + key.zfill(4) + "-" + first["issued_at"][:4]
          and changed["printed_date"] != first["printed_date"], "Automatic values did not return")
    check(initial == frappe.db.get_value(school.issue, key, audit), "Edited audit fields")
    call(cert.pdf, issue=key, download="1", format="png")
    check(png != frappe.local.response.filecontent, "No PNG change after restoring defaults")


def run():
    for site in (cert.SITE, cert.IOMP_SITE):
        frappe.init(site=site)
        frappe.connect()
        try:
            frappe.set_user("Administrator")
            school = cert.current_config()
            db = frappe.local.db
            check(not db.transaction_writes, "Clean connection required")
            with patch.object(db, "commit", side_effect=AssertionError("No commits allowed")), \
                    patch.object(frappe, "sendmail", side_effect=AssertionError("No mail allowed")), \
                    patch.object(frappe, "enqueue", side_effect=AssertionError("No background jobs")):
                db.begin()
                before = snapshot(school)
                exercise(school)
                db.rollback()
                check(snapshot(school) == before, "Unexpected persistence")
                print(school.account, "manual issue, PDF, PNG, actor, visibility, ordering, usage, rollback OK", flush=True)
        finally:
            frappe.db.rollback()
            frappe.destroy()


if __name__ == "__main__":
    run()
