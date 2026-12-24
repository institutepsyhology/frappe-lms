"""Run from bench/sites with ../env/bin/python -B - in a disposable process."""

from unittest.mock import patch
from urllib.parse import quote

import frappe
from werkzeug.wrappers import Request

from lms.lms import api, cabinet_statistics, utils
from lms.lms.access_presentation import course_notice


SCHOOLS = {"my-lk.mastervision.su": "mastervision", "my-lk.iomp.ru": "iomp"}


def check(ok, problem):
    if not ok:
        raise AssertionError(problem)


def call(method, *, personal=False, denied=False, **params):
    # A real GET request exercises the chart decorators and the LMS persona switch.
    # Use a documentation-only IP, separate from the buckets of real users.
    command = method.__module__ + "." + method.__name__
    query = dict(params)
    if personal:
        query["personalLearning"] = "1"
    frappe.local.request_ip = "192.0.2.41"
    frappe.local.request = Request.from_values(
        path="/api/method/" + command, base_url="https://" + frappe.local.site,
        method="GET", query_string=query, environ_overrides={"REMOTE_ADDR": frappe.local.request_ip},
    )
    frappe.local.form_dict = frappe._dict(query, cmd=command)
    frappe.local.response = frappe._dict()
    frappe.local.response_headers = {}
    frappe.local._access_presentation_cache = {}
    try:
        result = method(**params)
    except frappe.PermissionError:
        check(denied, "Unexpected denial of " + command)
        result = None
    else:
        check(not denied, "Unexpected access to " + command)
    if method is not api.get_sidebar_settings:
        cache = frappe.local.response_headers.get("Cache-Control", "").lower()
        check("private" in cache and "no-store" in cache, "Cache policy on " + command)
    return result


def navigation(personal=False):
    settings = call(api.get_sidebar_settings, personal=personal)
    check(settings.get("jobs") == 0 and settings.get("statistics") == 1, "Sidebar visibility")


def charts(*, denied, personal=False):
    opts = dict(personal=personal, denied=denied)
    details = call(api.get_chart_details, **opts)
    completion = call(utils.get_course_completion_data, **opts)
    if not denied:
        check(details["enrollments"] == frappe.db.count("LMS Enrollment"), "School enrollment count")
        check(sum(row["value"] for row in completion) == details["enrollments"], "Completion totals")
    for chart in ("New Signups", "Course Enrollments", "Certification"):
        data = call(utils.get_chart_data, chart_name=chart, **opts)
        if not denied:
            check(isinstance(data, list) and all("count" in r and "date" in r for r in data), "Chart format")


def verify_personal(account, *, personal=False):
    data = call(cabinet_statistics.overview, personal=personal)
    check(set(data) == {"mode", "courses"} and data["mode"] == "personal", "Personal fields")
    # Join independently of overview, starting with the signed-in member only.
    enrollments = frappe.db.sql("""
        SELECT c.name, c.title, c.custom_lms_id, c.custom_avo_account, e.progress
        FROM `tabLMS Enrollment` e JOIN `tabLMS Course` c ON c.name = e.course
        WHERE e.member = %s
    """, (frappe.session.user,), as_dict=True)
    expected = {}
    for e in enrollments:
        if e.custom_avo_account not in (None, "", account) or e.name in (".", ".."):
            continue
        if not utils.can_view_course(e.name):
            continue
        notice = course_notice(e.name)
        if notice.get("visible") and (notice.get("available") or notice.get("retained_access")):
            expected[e.name] = e

    seen = set()
    have_progress = False
    for row in data["courses"]:
        check(set(row) == {"title", "url", "progress"}, "Unexpected course fields")
        matches = []
        for name, enrollment in expected.items():
            paths = [quote(name, safe="")]
            if enrollment.custom_lms_id:
                paths.append("avo/" + str(enrollment.custom_lms_id))
            if any(row["url"] == "/lms/courses/" + path + "?personalLearning=1" for path in paths):
                matches.append(name)
        check(len(matches) == 1 and matches[0] not in seen, "Foreign, inaccessible or duplicate course")
        e = expected[matches[0]]
        seen.add(e.name)
        check(row["title"] == (e.title or e.name), "Wrong title")
        raw = float(e.progress or 0)
        value = row["progress"]
        check(type(value) in (float, int) and 0 <= value <= 100, "Invalid percentage")
        if 0 < raw < 100:
            check(0 < value < 100 and abs(raw - value) <= 0.010001, "Progress mismatch")
        else:
            check(value == (100 if raw == 100 else 0), "Wrong start/completion state")
        have_progress |= value > 0
    check(seen == set(expected), "Missing accessible course")
    return bool(seen), have_progress


def students(account):
    candidates = frappe.db.sql("""
        SELECT e.member, MAX(CASE WHEN e.progress > 0 AND e.progress <= 100 THEN 1 ELSE 0 END) AS advancing
        FROM `tabLMS Enrollment` e JOIN `tabUser` u ON u.name = e.member
        WHERE u.enabled = 1 AND u.user_type = 'Website User' AND u.name NOT IN ('Guest', 'Administrator')
        GROUP BY e.member ORDER BY advancing DESC, MAX(e.modified) DESC LIMIT 24
    """)
    visible = progress = False
    tested = 0
    for member, advancing in candidates:
        if "System Manager" in frappe.get_roles(member):
            continue
        frappe.set_user(member)
        found, started = verify_personal(account)
        if not tested or found:
            navigation()
            charts(denied=True)
        tested += 1
        visible |= found
        progress |= started
        if visible and (progress or not advancing):
            break
    check(tested and visible, "Need an enrolled Website User with a visible course")
    return progress


def run():
    for site, account in SCHOOLS.items():
        frappe.init(site=site)
        frappe.connect()
        db = frappe.local.db
        try:
            check(not db.transaction_writes, "Connection must be clean")
            with patch.object(db, "commit", side_effect=AssertionError("No commits")), \
                    patch.object(frappe, "enqueue", side_effect=AssertionError("No jobs")), \
                    patch.object(frappe, "sendmail", side_effect=AssertionError("No mail")):
                frappe.set_user("Administrator")
                check(call(cabinet_statistics.overview) == {"mode": "school"}, "Administrator mode")
                navigation()
                charts(denied=False)
                verify_personal(account, personal=True)
                navigation(personal=True)
                charts(denied=True, personal=True)
                frappe.set_user("Guest")
                call(cabinet_statistics.overview, denied=True)
                charts(denied=True)
                progress = students(account)
                check(not db.transaction_writes, "Unexpected database writes")
                print(account, "OK: sidebar, school charts, personal mode, Guest, learner, course ownership,",
                      "positive progress checked" if progress else "only zero progress visible", flush=True)
        finally:
            db.rollback()
            frappe.destroy()


if __name__ == "__main__":
    run()
