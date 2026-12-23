"""Read-only bench checks for the MV registry. Report aggregates only."""

from collections import Counter, defaultdict
import json
import re
from unittest.mock import patch

import frappe
from werkzeug.wrappers import Request

if "cert" not in globals():
    from lms.lms import mv_certificates as cert


def check(condition, reason):
    if not condition:
        raise AssertionError(reason)


def registry():
    frappe.local.response_headers = {}
    data = cert.registry()
    policy = frappe.local.response_headers.get("Cache-Control", "")
    check("private" in policy and "no-store" in policy, "Unsafe cache policy")
    return data


def denied():
    try:
        registry()
    except frappe.PermissionError:
        return
    raise AssertionError("Unexpected registry access")


def learner(expected):
    data = registry()
    check(set(data) == {"mode", "issues"}, "Learner received extra registry data")
    check(data["mode"] == ("own" if expected else "native"), "Wrong learner mode")
    check(len(data["issues"]) == len(expected), "Wrong learner count")
    for item in data["issues"]:
        check(set(item) == {"id", "title", "issued_at"}, "Private learner fields")
    check({item["id"]: (item["title"], item["issued_at"]) for item in data["issues"]} == expected,
          "Foreign or missing issue")


def verify():
    check(frappe.local.site == cert.SITE, "Wrong site")
    previous = frappe.session.user
    try:
        frappe.set_user("Administrator")
        designs = frappe.get_all(cert.TEMPLATE, fields=["name", "title", *cert.BLOCKS], limit_page_length=0)
        rows = frappe.get_all(cert.ISSUE, fields=["name", "member", "contact", "certificate_template",
                              "source_contact_id", "issued_at", "certificate_number", "modified"],
                              order_by="issued_at desc, name desc", limit_page_length=0)
        check(len(rows) == 175 and len(designs) == 29, "Incomplete import")
        data = registry()
        check(set(data) == {"mode", "templates", "issues", "can_manage", "server_time"}
              and data["mode"] == "staff" and data["can_manage"],
              "Unexpected admin response")
        counts = Counter(r.certificate_template for r in rows)
        expected_templates = {
            t.name: {"id": t.name, "title": t.title, "count": counts[t.name], "number_pattern": "",
                     "fields": [label for key, label in zip(cert.BLOCKS, ("ФИО", "Дата", "Номер"))
                                if json.loads(t[key])["visible"]]}
            for t in designs
        }
        check(len(data["templates"]) == len(designs) and
              {t["id"]: t for t in data["templates"]} == expected_templates, "Template counts or fields")
        check(sum(t["count"] for t in data["templates"]) == len(rows), "Missing template")
        check(len(data["issues"]) == len(rows), "Wrong registry size")
        check("@" not in json.dumps(data, ensure_ascii=False), "Email in registry")
        by_user = defaultdict(dict)
        enabled = {}
        for item, row in zip(data["issues"], rows):
            dt, key = ("User", row.member) if row.member else ("Contact", row.contact)
            person = frappe.db.get_value(dt, key, [*cert.CUSTOMER_FIELDS,
                                        "enabled" if row.member else "user"], as_dict=True)
            check(person and person.custom_avo_account == cert.ACCOUNT
                  and person.custom_avo_contact_id == row.source_contact_id, "Recipient mismatch")
            private = re.compile(r"@|(?:\d[\s()+.\-]*){7,}|https?://", re.I)
            parts = [person.get(k) or "" for k in cert.NAME_FIELDS]
            recipient = " ".join(" ".join(part for part in parts if not private.search(part)).split())
            check(not private.search(item["recipient"]), "Contact data in name")
            title = cert.LEARNER_TITLES.get(row.certificate_template, expected_templates[row.certificate_template]["title"])
            # Exact equality guards against additional keys, raw User/Contact links
            # and any auxiliary fields such as email, phone, artwork or attachments.
            check(item == {"id": row.name, "template": row.certificate_template,
                           "issued_at": str(row.issued_at), "title": title,
                           "number": row.certificate_number or "", "number_override": row.certificate_number or "",
                           "recipient": recipient, "modified": str(row.modified),
                           "contact_id": row.source_contact_id, "available": True}, "Unexpected issue data")
            if row.member:
                enabled[row.member] = person.enabled
                by_user[row.member][row.name] = (title, str(row.issued_at))

        for request in (Request.from_values(query_string={"personalLearning": "1"}),
                        Request.from_values(headers={"X-LMS-Personal-Learning": "1"})):
            with patch.object(frappe.local, "request", request, create=True):
                learner({})
        with patch.object(frappe.local, "site", "other.invalid"):
            denied()
        frappe.set_user("Guest")
        denied()
        tested = 0
        for member, expected in by_user.items():
            if member == "Administrator" or "System Manager" in frappe.get_roles(member):
                continue
            frappe.set_user(member)
            learner(expected if enabled[member] else {})
            tested += 1
        check(tested > 1, "Missing student coverage")
        print("Registry passed", len(designs), "templates", len(rows), "issues", tested,
              "learner profiles, guest, site and both personal-learning modes")
    finally:
        frappe.set_user(previous)


if __name__ == "__main__":
    if not getattr(frappe.local, "site", None):
        frappe.init(site=cert.SITE)
        frappe.connect()
    try:
        verify()
    finally:
        frappe.db.rollback()
