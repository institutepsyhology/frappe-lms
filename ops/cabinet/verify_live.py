"""Run from bench/sites with ../env/bin/python -B - in a disposable process."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote

import frappe
from werkzeug.wrappers import Request

from lms.lms import api, cabinet_footer, cabinet_scripts, cabinet_statistics, utils
from lms.lms.access_presentation import course_notice
from lms.lms.staff_policy import assigned_position


SCHOOLS = {
    "my-lk.mastervision.su": "mastervision",
    "my-lk.iomp.ru": "iomp",
    "my-lk.mv-centr.ru": "mv-centr",
}
PERSONAL = {"mastervision", "iomp"}
STAFF = {"System Manager", "Moderator", "Batch Evaluator", "Course Creator"}


def check(ok, problem):
    if not ok:
        raise AssertionError(problem)


def call(method, *, personal=False, denied=False, verb="GET", **params):
    # A real GET request exercises the chart decorators and the LMS persona switch.
    # Use a documentation-only IP, separate from the buckets of real users.
    command = method.__module__ + "." + method.__name__
    query = dict(params)
    if personal:
        query["personalLearning"] = "1"
    frappe.local.request_ip = "192.0.2.41"
    frappe.local.request = Request.from_values(
        path="/api/method/" + command, base_url="https://" + frappe.local.site,
        method=verb, query_string=query if verb == "GET" else None,
        headers={"X-LMS-Personal-Learning": "1"} if personal else {},
        environ_overrides={"REMOTE_ADDR": frappe.local.request_ip},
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
    if method in (api.get_chart_details, utils.get_course_completion_data,
                  utils.get_chart_data, cabinet_statistics.overview, cabinet_scripts.active,
                  cabinet_scripts.settings, cabinet_scripts.save, cabinet_footer.settings,
                  cabinet_footer.save, cabinet_footer.active):
        cache = frappe.local.response_headers.get("Cache-Control", "").lower()
        check("private" in cache and "no-store" in cache, "Cache policy on " + command)
    return result


def navigation(account, *, personal=False):
    guest = frappe.session.user == "Guest"
    admin = frappe.session.user == "Administrator" and not personal
    scripts(admin, guest, personal)
    footer(admin, guest, personal)
    stats = admin or (not guest and account in PERSONAL)
    settings = call(api.get_sidebar_settings, personal=personal)
    if not (guest and settings == []):
        expected = {"jobs": 0, "statistics": int(stats), "batches": int(admin)}
        check(all(settings.get(k) == v for k, v in expected.items()), "Sidebar visibility")
    if not guest:
        sections = call(api.get_user_info, personal=personal).get("cabinet_sections")
        expected = {"batches": admin, "statistics": stats, "personal_statistics": account in PERSONAL}
        check(isinstance(sections, dict) and all(sections.get(k) is v for k, v in expected.items()),
              "User section permissions")
    check(call(api.get_job_opportunities, personal=personal) == [], "Job list")
    check(call(api.get_job_opportunities_count, personal=personal) == 0, "Job count")


def scripts(admin, guest, personal):
    call(cabinet_scripts.settings, personal=personal, denied=not admin)
    if not admin:
        call(cabinet_scripts.save, verb="POST", personal=personal, denied=True, payload={})
    expected = "guest" if guest else "staff" if admin else "learner"
    rows = [
        dict(title=name, code=name, enabled=True, audiences=[name], pages=["catalog"], kind="js", placement="body")
        for name in ("staff", "learner", "guest")
    ]
    state = {"revision": "", "paused": False, "scripts": rows}
    with TemporaryDirectory() as folder, patch.object(cabinet_scripts, "_file",
                                                      return_value=Path(folder) / "scratch.json"):
        if admin:
            saved = call(cabinet_scripts.save, verb="POST", payload=json.dumps(state))
            check(saved["revision"] and call(cabinet_scripts.settings) == saved, "Scripts persistence")
        else:
            cabinet_scripts._file().write_text(json.dumps(state))
        published = call(cabinet_scripts.active, personal=personal)
        check([row["code"] for row in published] == [expected], "Audience isolation")


def footer(admin, guest, personal):
    call(cabinet_footer.settings, personal=personal, denied=not admin)
    if not admin:
        call(cabinet_footer.save, verb="POST", personal=personal, denied=True, payload={})
    with TemporaryDirectory() as folder, patch.object(cabinet_footer, "_file",
                                                      return_value=Path(folder) / "scratch.json"):
        state = cabinet_footer._read()
        published = call(cabinet_footer.active, personal=personal)
        check(published["lesson"] is None and bool(published["main"]) != admin, "Default visibility")
        for scope, variant in state["variants"].items():
            variant["enabled"] = True
            variant["blocks"][0].update(enabled=True, title=scope)
        if admin:
            saved = call(cabinet_footer.save, verb="POST", payload=json.dumps(state))
            check(saved["revision"] and call(cabinet_footer.settings) == saved, "Footer persistence")
        else:
            cabinet_footer._file().write_text(json.dumps(state))
        published = call(cabinet_footer.active, personal=personal)
        expected = "guest" if guest else "staff" if admin else "learner"
        check(published["main"]["blocks"][0]["title"] == expected, "Wrong school footer")
        check(published["lesson"]["blocks"][0]["title"] == "lesson", "Wrong lesson footer")


def batches(batch, *, personal=False):
    if frappe.session.user == "Administrator" and not personal:
        check(call(utils.get_batch_count) == frappe.db.count("LMS Batch"), "Administrator batch count")
        rows = call(utils.get_batches, limit_page_length=1)
        check(isinstance(rows, list) and bool(rows) == bool(batch), "Administrator batch list")
        return
    probe = batch or "cabinet-no-batches"
    opts = {"personal": personal}
    check(call(utils.get_batches, **opts) == [], "Batch list visible")
    check(call(utils.get_batch_count, **opts) == 0, "Batch count visible")
    check(call(utils.get_batch_details, batch=probe, **opts) == {}, "Batch details visible")
    check(call(utils.get_batch_courses, batch=probe, **opts) == [], "Batch courses visible")
    check(call(api.get_my_batches, **opts) == [], "Student home batches visible")
    check(call(api.get_created_batches, **opts) == [], "Staff home batches visible")


def enrollment_counts():
    return frappe.db.sql("""
        SELECT COUNT(*), COUNT(NULLIF(enrollment_from_batch, '')) FROM `tabLMS Enrollment`
    """)[0]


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
    if account not in PERSONAL:
        call(cabinet_statistics.overview, personal=personal, denied=True)
        return False, False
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


def students(account, batch):
    candidates = frappe.db.sql("""
        SELECT e.member, MAX(CASE WHEN e.progress > 0 AND e.progress <= 100 THEN 1 ELSE 0 END) AS advancing
        FROM `tabLMS Enrollment` e JOIN `tabUser` u ON u.name = e.member
        WHERE u.enabled = 1 AND u.user_type = 'Website User' AND u.name NOT IN ('Guest', 'Administrator')
        GROUP BY e.member ORDER BY advancing DESC, MAX(e.modified) DESC LIMIT 24
    """)
    visible = progress = False
    tested = 0
    for member, advancing in candidates:
        if STAFF.intersection(frappe.get_roles(member)) or assigned_position(member) is not None:
            continue
        frappe.set_user(member)
        found, started = verify_personal(account)
        if not tested or found:
            navigation(account)
            batches(batch)
            charts(denied=True)
        tested += 1
        visible |= found
        progress |= started
        if account not in PERSONAL or (visible and (progress or not advancing)):
            break
    check(tested and (visible or account not in PERSONAL), "Need an enrolled student")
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
                before = enrollment_counts()
                batch = db.get_value("LMS Batch", {}, "name", order_by="published desc")
                check(call(cabinet_statistics.overview) == {"mode": "school"}, "Administrator mode")
                navigation(account)
                batches(batch)
                charts(denied=False)
                verify_personal(account, personal=True)
                navigation(account, personal=True)
                batches(batch, personal=True)
                charts(denied=True, personal=True)
                frappe.set_user("Guest")
                call(cabinet_statistics.overview, denied=True)
                navigation(account)
                batches(batch)
                charts(denied=True)
                progress = students(account, batch)
                check(enrollment_counts() == before, "Enrollment counts changed")
                check(not db.transaction_writes, "Unexpected database writes")
                result = "personal overview denied"
                if account in PERSONAL:
                    result = "positive progress checked" if progress else "only zero progress visible"
                print(account, "OK: footer, scripts, sidebar, jobs, batches, charts, admin, personal mode, Guest, learner,",
                      result, "unchanged enrollments / from batches:", *before, flush=True)
        finally:
            db.rollback()
            frappe.destroy()


if __name__ == "__main__":
    run()
