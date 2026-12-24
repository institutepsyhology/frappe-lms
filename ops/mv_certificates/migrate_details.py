"""Add nullable staff fields to the two deployed custom registries. No issue rewrites."""

import sys

import frappe
from lms.lms import mv_certificates as cert


def check(ok, why):
    if not ok:
        raise RuntimeError(why)


def definitions(school):
    return {
        school.template: [("usage_refs", "Курсы и уроки", "Long Text", None)],
        school.issue: [("name_override", "ФИО на бланке", "Data", None),
                       ("date_override", "Дата на бланке", "Data", None),
                       ("issue_source", "Способ выдачи", "Data", None),
                       ("issued_by", "Выдал сотрудник", "Link", "User")],
    }


def preflight(kind, fields, school):
    doc = frappe.get_doc("DocType", kind)
    check(doc.custom and doc.module == "LMS" and not doc.allow_rename, "Unexpected registry")
    roles = doc.permissions
    check(len(roles) == 1 and roles[0].role == "System Manager" and roles[0].read and
          not any(roles[0].get(key) for key in ("write", "create", "delete", "share", "export", "import")),
          "Unexpected registry permissions")
    present = {f.fieldname: f for f in doc.fields}
    required = ({"name_block", "date_block", "number_block", "artwork", "title"} if kind == school.template
                else {"issued_at", "certificate_number", "member", "contact", "certificate_template"})
    check(required <= present.keys(), "Expected existing fields")
    missing = []
    for key, label, fieldtype, target in fields:
        if key in present:
            field = present[key]
            check(field.fieldtype == fieldtype and field.read_only and (field.options or None) == target
                  and frappe.db.has_column(kind, key), "Incompatible field " + key)
        else:
            check(not frappe.db.has_column(kind, key), "Unexpected orphan column " + key)
            missing.append(dict(fieldname=key, label=label, fieldtype=fieldtype, options=target,
                                read_only=1, no_copy=1, print_hide=1, hidden=int(key == "usage_refs")))
    return doc, missing


def fingerprint(school):
    return {kind: frappe.db.sql(f"SELECT COUNT(*), MAX(modified), MAX(creation) FROM `tab{kind}`")
            for kind in (school.template, school.issue)}


def run(mode):
    check(mode in ("check", "apply", "verify"), "Choose check, apply or verify")
    for site in (cert.SITE, cert.IOMP_SITE):
        frappe.init(site=site)
        frappe.connect()
        try:
            frappe.set_user("Administrator")
            school = cert.current_config()
            check(school.site == site, "Wrong site")
            before = fingerprint(school)
            plans = [preflight(kind, fields, school) for kind, fields in definitions(school).items()]
            for doc, missing in plans:
                print(doc.name, mode, "missing", [f["fieldname"] for f in missing], flush=True)
                if mode == "apply" and missing:
                    for definition in missing:
                        doc.append("fields", definition)
                    doc.save(ignore_permissions=True)
                    frappe.db.commit()
                    frappe.clear_cache(doctype=doc.name)
            if mode != "check":
                for kind, fields in definitions(school).items():
                    check(not preflight(kind, fields, school)[1], "Missing fields")
            check(before == fingerprint(school), "Concurrent document change")
        finally:
            frappe.db.rollback()
            frappe.destroy()


if __name__ == "__main__":
    run(sys.argv[1])
