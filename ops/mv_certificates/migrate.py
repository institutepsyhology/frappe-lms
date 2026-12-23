"""Run inside the pinned Frappe bench with JSON on stdin. No per-user files."""
import json
import sys
from collections import Counter, defaultdict

import frappe
if "cert" not in globals():
    from lms.lms import mv_certificates as cert


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def field(key, label, kind="Data", **values):
    return dict(fieldname=key, label=label, fieldtype=kind, read_only=1, **values)


SCHEMAS = {
    cert.TEMPLATE: [
        field("title", "Название шаблона", in_list_view=1),
        field("preview_url", "Образец PDF", options="URL"),
        field("name_block", "ФИО", "Small Text"),
        field("date_block", "Дата", "Small Text"),
        field("number_block", "Номер", "Small Text"),
        field("design_width", "Ширина макета", "Float", precision="3"),
        field("artwork_sha256", "SHA-256"),
        field("artwork", "Фон JPEG", "Long Text", hidden=1, print_hide=1),
    ],
    cert.ISSUE: [
        field("certificate_template", "Шаблон", "Link", options=cert.TEMPLATE, in_list_view=1),
        field("issued_at", "Дата выдачи", "Datetime", in_list_view=1),
        field("certificate_number", "Номер на бланке"),
        field("member", "Ученик", "Link", options="User", in_list_view=1),
        field("contact", "Контакт", "Link", options="Contact"),
        field("source_contact_id", "ID контакта АВО", search_index=1, in_list_view=1),
        field("preview_url", "Открыть PDF", options="URL"),
    ],
}
API = "https://" + cert.SITE + "/api/method/lms.lms.mv_certificates."
DENY = ("write", "create", "delete", "share", "submit", "cancel", "amend",
        "print", "email", "report", "export", "import")


def schema(kind, apply, *, schemas=SCHEMAS, template=cert.TEMPLATE):
    if not frappe.db.exists("DocType", kind):
        require(not frappe.db.table_exists(kind), "Unexpected existing table")
        if not apply:
            return False
        spec = dict(doctype="DocType", name=kind, custom=1, module="LMS", autoname="Prompt",
                    fields=schemas[kind], permissions=[dict(role="System Manager", read=1,
                                                            **dict.fromkeys(DENY, 0))],
                    allow_rename=0, track_changes=0, allow_import=0, sort_field="creation")
        if kind == template:
            spec.update(title_field="title", show_title_field_in_link=1, search_fields="title")
        else:
            spec.update(sort_field="issued_at", search_fields="source_contact_id,member,certificate_template")
        frappe.get_doc(spec).insert(ignore_permissions=True)
        frappe.clear_cache(doctype=kind)
    meta = frappe.get_doc("DocType", kind)
    require(meta.custom and meta.module == "LMS" and not meta.allow_rename, "Incompatible DocType")
    require([(f.fieldname, f.fieldtype) for f in meta.fields] ==
            [(f["fieldname"], f["fieldtype"]) for f in schemas[kind]], "Schema mismatch")
    if (apply and not frappe.db.count(kind) and len(meta.permissions) == 1
            and meta.permissions[0].role == "System Manager"
            and any(meta.permissions[0].get(k) for k in DENY)):
        # Frappe's new DocPerm defaults include write / sharing. Only tighten
        # the new, still empty, dedicated registry if resuming initial setup.
        meta.permissions[0].update(dict.fromkeys(DENY, 0))
        meta.save(ignore_permissions=True)
        frappe.clear_cache(doctype=kind)
    roles = frappe.get_meta(kind).permissions
    require(len(roles) == 1 and roles[0].role == "System Manager" and roles[0].read
            and not any(roles[0].get(k) for k in DENY), "Check permissions")
    return True


def resolve(issues):
    ids = {r["source_contact_id"] for r in issues.values()}
    require(all(cert._valid(i) for i in ids), "Invalid source contact")
    targets = defaultdict(list)
    for kind in ["User", "Contact"]:
        fields = ["name", *cert.CUSTOMER_FIELDS, "enabled" if kind == "User" else "user"]
        for doc in frappe.get_all(kind, filters={"custom_avo_account": cert.ACCOUNT,
                                  "custom_avo_contact_id": ["in", sorted(ids)]},
                                  fields=fields, limit_page_length=0):
            targets[doc.custom_avo_contact_id].append((kind, doc))
    require(all(len(targets[i]) == 1 for i in ids), "Missing or ambiguous contact")
    counts = Counter()
    for key, row in issues.items():
        kind, person = targets[row["source_contact_id"]][0]
        require(cert._matches(person, row["source_contact_id"]), "Account mismatch")
        require(kind == "User" or not person.user, "Review linked Contact")
        row["member" if kind == "User" else "contact"] = person.name
        row["contact" if kind == "User" else "member"] = None
        row["preview_url"] = API + "pdf?issue=" + key
        counts["active" if person.get("enabled") else ("disabled" if kind == "User" else "contact")] += 1
    print("Unique recipients", len(ids), "issues by profile status", dict(counts))


def reconcile(kind, rows, apply, must_exist=False):
    if not schema(kind, apply):
        require(not must_exist, "Schema missing")
        return len(rows)
    existing = set(frappe.get_all(kind, pluck="name", limit_page_length=0))
    require(not existing.difference(rows), "Unrecognised extra records")
    missing = 0
    for key, row in rows.items():
        if key not in existing:
            require(not must_exist, "Missing record")
            missing += 1
            if not apply:
                continue
            # Validated historical rows only. Skip standard issuance and all notifications.
            doc = frappe.get_doc({"doctype": kind, "name": key, **row})
            doc.db_insert()
        saved = frappe.db.get_value(kind, key, list(row), as_dict=True)
        require(saved, "Failed readback")
        for fieldname, value in row.items():
            actual = saved[fieldname]
            if fieldname == "design_width":
                equal = float(value) == float(actual)
            else:
                equal = str(value or "") == str(actual or "")
            require(equal, "Conflicting " + kind + " " + key + " field " + fieldname)
    return missing


def run(data, action):
    require(action in ("check", "apply", "live"), "Unknown action")
    require(frappe.local.site == cert.SITE and frappe.session.user == "Administrator", "Incorrect site")
    templates, issues = data["templates"], data["issues"]
    require(len(templates) == 29 and len(issues) == 175, "Unexpected size")
    require(all(cert._valid(i) for i in [*templates, *issues]), "Invalid keys")
    from datetime import datetime
    for row in issues.values():
        require(row["certificate_template"] in templates and
                str(datetime.fromisoformat(row["issued_at"])) == row["issued_at"], "Broken issue")
    resolve(issues)
    for key, t in templates.items():
        t["preview_url"] = API + "preview?template=" + key
        require(cert.render(t, dict(first_name="Test"), "2001-02-03", "123").startswith(b"%PDF-"),
                "Invalid template")
    if action == "apply":
        # MariaDB schema changes commit implicitly. Complete both before any inserts.
        for kind in SCHEMAS:
            schema(kind, True)
    for kind, records in [(cert.TEMPLATE, templates), (cert.ISSUE, issues)]:
        count = reconcile(kind, records, action == "apply", action == "live")
        print(kind, "total", len(records), "new", count)
    if action == "apply":
        # Compare every field again before committing the complete data set.
        for kind, records in [(cert.TEMPLATE, templates), (cert.ISSUE, issues)]:
            reconcile(kind, records, False, True)
        frappe.db.commit()
        print("Committed")
    print("Dates", min(r["issued_at"] for r in issues.values()), max(r["issued_at"] for r in issues.values()))
    print("Templates in use", dict(Counter(r["certificate_template"] for r in issues.values())))


if __name__ == "__main__":
    if "action" not in globals():
        frappe.init(site=cert.SITE)
        frappe.connect()
        action, data = sys.argv[1], json.load(sys.stdin)
    try:
        run(data, action)
    finally:
        frappe.db.rollback()
