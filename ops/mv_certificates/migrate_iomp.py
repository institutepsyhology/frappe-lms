"""One-shot IOMP migration. Executed in a connected bench with migrate.py.

The 'observe' action accepts an incomplete set of render observations. It
only reports issue IDs requiring a direct review of their original AVO forms.
All other actions insist on complete coverage and an exact identity match.
"""
from collections import Counter, defaultdict
from datetime import datetime
import json
import sys

import frappe
if "cert" not in globals():
    from lms.lms import mv_certificates as cert
    import migrate as common


def check(ok, message):
    if not ok:
        raise ValueError(message)


def schema_specs(school):
    issues = [dict(f) for f in common.SCHEMAS[cert.ISSUE]]
    for item in issues:
        if item["fieldname"] == "certificate_template":
            item["options"] = school.template
    issues.extend((common.field("name_override", "ФИО на бланке"),
                   common.field("date_override", "Дата на бланке")))
    return {school.template: common.SCHEMAS[cert.TEMPLATE], school.issue: issues}


def norm(text):
    return " ".join((text or "").split())


def recipients(ids, contacts, school, partial):
    by_source = defaultdict(list)
    for kind in ("User", "Contact"):
        for item in frappe.get_all(kind, filters={"custom_avo_account": school.account,
                                  "custom_avo_contact_id": ["in", sorted(ids)]},
                                  fields=["name", *cert.CUSTOMER_FIELDS, "user" if kind == "Contact" else "enabled"],
                                  limit_page_length=0):
            by_source[item.custom_avo_contact_id].append((kind, item))
    if not partial:
        check(len(ids) == 4617 and len(contacts) == 6 and contacts.keys() <= ids, "Check source IDs")
    people, missing = {}, {}
    for key in ids:
        matches = by_source[key]
        if not matches:
            check(key in contacts and set(contacts[key]) == set(cert.NAME_FIELDS), "Check missing contact")
            person = frappe._dict({f: cert._line(contacts[key][f], 140, f, f == "first_name")
                                   for f in cert.NAME_FIELDS})
            person.update(custom_avo_account=school.account, custom_avo_contact_id=key)
            missing[key] = person
            matches = [("Contact", person)]
        check(len(matches) == 1, "Ambiguous identity")
        kind, person = matches[0]
        check(cert._matches(person, key) and (kind == "User" or not person.user), "Review identity")
        if key in contacts:
            check(kind == "Contact" and all(norm(person[k]) == norm(contacts[key][k]) for k in cert.NAME_FIELDS),
                  "Contact changed")
        people[key] = (kind, person)
    return people, missing


def compare(row, key, person, layout):
    """Keep the blank override for every automatic field, including declined names."""
    observed = row.pop("observed")
    overrides = row.pop("overrides")
    check(observed or (overrides and set(overrides) == {"name_override", "date_override", "number_override"}),
          "Missing original issue form")
    manual = overrides or {}
    at = row["issued_at"]
    n, d, p = (json.loads(layout[b]) for b in cert.BLOCKS)
    expected = (cert._printed_name(n, person, manual.get("name_override")),
                cert._printed_date(d, at, manual.get("date_override")) if d["visible"] else "",
                cert._certificate_number(p, at, key, manual.get("number_override")) if p["visible"] else "")
    check(norm(expected[0]), "Missing printable name")
    mismatches = "".join(k for k, v, o in zip("NDI", expected, observed or ()) if norm(v) != norm(o))
    for field in ("name_override", "date_override", "number_override"):
        row["certificate_number" if field == "number_override" else field] = cert._line(
            manual.get(field, ""), 140, field)
    if observed is None:
        return "form"
    # The original form explicitly uses the live profile. Do not turn a
    # spelling difference between profiles into a permanent print override.
    if mismatches == "N" and overrides and not row["name_override"] and norm(expected[0]):
        return "profile"
    return ("reviewed-" if overrides else "") + mismatches if mismatches else ""


def write_and_read(kind, expected, action):
    """Read all fields including the template digest and original JPEG."""
    fields = list(next(iter(expected.values())))
    actual = {r.name: r for r in frappe.get_all(kind, fields=["name", *fields], limit_page_length=0)}
    check(not (actual.keys() - expected.keys()), "Unrecognised records in " + kind)
    missing = expected.keys() - actual.keys()
    if missing and action == "apply":
        for key in sorted(missing, key=int):
            doc = frappe.get_doc({"doctype": kind, "name": key, **expected[key]})
            doc.db_insert()
        return write_and_read(kind, expected, "live")
    check(action != "live" or not missing, "Missing " + kind)
    for key, row in actual.items():
        for field, source in expected[key].items():
            value = row[field]
            ok = float(source) == float(value) if field == "design_width" else str(source or "") == str(value or "")
            check(ok, "Conflict in " + kind + " " + key + " " + field)
    print(kind, "verified", len(actual), "new", len(missing))


def migrate_iomp(data, action):
    school = cert.current_config()
    check(frappe.local.site == cert.IOMP_SITE and school.account == "iomp"
          and frappe.session.user == "Administrator", "Wrong school or user")
    check(action in ("check", "observe", "apply", "live"), "Unknown action")
    partial = action == "observe"
    templates, issues = data["templates"], data["issues"]
    check(len(templates) == 80 and all(cert._valid(x) for x in [*templates, *issues]), "Check keys")
    if not partial:
        check(len(issues) == 6594 and min(map(int, issues)) == 1 and max(map(int, issues)) == school.import_end,
              "Check ledger size and sequence")
        check(len({r["certificate_template"] for r in issues.values()}) == 55, "Check number of templates in use")
    ids = {r["source_contact_id"] for r in issues.values()}
    check(all(cert._valid(k) for k in ids), "Invalid contact")
    people, missing = recipients(ids, data["contacts"], school, partial)
    review, stats = defaultdict(list), Counter()
    for key, row in issues.items():
        tid = row["certificate_template"]
        check(tid in templates and str(datetime.fromisoformat(row["issued_at"])) == row["issued_at"], "Bad issue")
        kind, person = people[row["source_contact_id"]]
        status = compare(row, key, person, templates[tid])
        if status == "form":
            stats["source form only"] += 1
        elif status == "profile":
            stats["profile name differs"] += 1
        elif status:
            review[status].append(key)
        for field in ("name_override", "date_override", "certificate_number"):
            stats[field] += bool(row[field])
        row.update(member=person.name if kind == "User" else None, contact=person.name if kind == "Contact" else None,
                   preview_url=school.preview_base + "pdf?issue=" + key)
        stats[kind] += 1
    print("Observed", len(issues), "new contacts", len(missing), "links and exceptions", dict(stats))
    print("Check fields", {k: len(v) for k, v in review.items()})
    if partial:
        print("REVIEW", json.dumps(review))
        return
    check(not review, "Inspect original AVO forms before importing")
    for key, item in templates.items():
        item["preview_url"] = school.preview_base + "preview?template=" + key
        check(cert.render(item, dict(first_name="Иван", middle_name="Иванович", last_name="Иванов"),
                          "2024-02-03", None, serial_id="1").startswith(b"%PDF"), "Invalid artwork")
    schemas = schema_specs(school)
    for kind in schemas:
        exists = common.schema(kind, action == "apply", schemas=schemas, template=school.template)
        check(exists or action == "check", "Schema is missing")
        if exists and kind == school.issue:
            check(frappe.get_meta(kind).get_field("certificate_template").options == school.template,
                  "Wrong template link")
    # No DDL below this point. Import contacts and their awards in one transaction.
    if action == "apply":
        for key, profile in missing.items():
            doc = frappe.get_doc({"doctype": "Contact", **profile})
            doc.flags.no_welcome_mail = True
            doc.insert(ignore_permissions=True)
            check(not doc.user and cert._matches(doc, key), "Unexpected linked contact")
            for row in issues.values():
                if row["source_contact_id"] == key:
                    row["contact"] = doc.name
    if action == "live":
        check(not missing, "Missing contacts")
    for kind, records in ((school.template, templates), (school.issue, issues)):
        if action != "check" or frappe.db.exists("DocType", kind):
            write_and_read(kind, records, action)
    if action == "apply":
        frappe.db.commit()
        print("Committed IOMP import")


if __name__ == "__main__":
    if "action" not in globals():
        frappe.init(site=cert.IOMP_SITE)
        frappe.connect()
        action, data = sys.argv[1], json.load(sys.stdin)
    try:
        migrate_iomp(data, action)
    finally:
        frappe.db.rollback()
