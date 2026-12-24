"""Reconcile explicit AVO lesson choices, never infer an association from a title."""

from collections import defaultdict
import json
import sys

import frappe
if "cert" not in globals():
    from lms.lms import mv_certificates as cert


def check(ok, message):
    if not ok:
        raise ValueError(message)


def locate(kind, school, source_id):
    return frappe.get_all(kind, filters={"custom_avo_account": school.account, "custom_avo_id": str(source_id)},
                          fields=["name", "custom_lms_id"] + (["course"] if kind == "Course Lesson" else []),
                          limit_page_length=2)


def plan(school, triples):
    expected = {"mastervision": (3, 2), "iomp": (16, 14)}[school.account]
    check((len(triples), len({r[2] for r in triples})) == expected, "Different source snapshot")
    refs = defaultdict(list)
    for course, lesson, template in triples:
        check(all(type(key) is int and key > 0 for key in (course, lesson, template)), "Bad reference")
        check(frappe.db.exists(school.template, str(template)), "Missing template")
        courses = locate("LMS Course", school, course)
        lessons = locate("Course Lesson", school, lesson)
        check(len(courses) == 1 and courses[0].custom_lms_id == str(course), "Course mismatch")
        if (school.account, course, lesson, template) == ("iomp", 304, 5758, 68):
            # The school excluded this lesson. A binding to the entire course would change its meaning.
            check(not lessons, "Revisit previously excluded lesson")
            print("Skipped excluded IOMP lesson 5758")
            continue
        check(len(lessons) == 1 and lessons[0].course == courses[0].name and
              lessons[0].custom_lms_id == str(lesson), "Lesson or parent mismatch")
        refs[str(template)].append({"kind": "lesson", "id": lessons[0].name})
    return {key: cert._encode_usage(items) for key, items in refs.items()}


def run(mode, payload):
    check(mode in ("check", "apply", "verify"), "Wrong mode")
    for site in (cert.SITE, cert.IOMP_SITE):
        frappe.init(site=site)
        frappe.connect()
        try:
            frappe.set_user("Administrator")
            school = cert.current_config()
            refs = plan(school, payload[school.account])
            changed = 0
            for key, text in refs.items():
                previous = frappe.db.get_value(school.template, key, "usage_refs", for_update=mode == "apply")
                if previous == text:
                    continue
                check(not previous and mode != "verify", "Refusing to replace existing references")
                if mode == "apply":
                    frappe.db.set_value(school.template, key, "usage_refs", text)
                    check(frappe.db.get_value(school.template, key, "usage_refs") == text, "Usage readback failed")
                changed += 1
            if mode == "apply":
                frappe.db.commit()
            print(school.account, mode, "templates", len(refs), "lessons",
                  sum(len(json.loads(s)) for s in refs.values()), "different", changed, flush=True)
        finally:
            frappe.db.rollback()
            frappe.destroy()


if __name__ == "__main__":
    run(sys.argv[1], usage_data if "usage_data" in globals() else json.load(sys.stdin))
