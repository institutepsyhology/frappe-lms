"""School statistics for administrators and session-bound course progress for learners."""

from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import frappe


_ACCOUNTS = {"my-lk.mastervision.su": "mastervision", "my-lk.iomp.ru": "iomp"}


def scoped():
    """The HTTP workers also serve schools which do not use this cabinet."""
    return getattr(frappe.local, "site", None) in _ACCOUNTS


def _private():
    frappe.local.response_headers.update({
        "Cache-Control": "private, no-store, max-age=0",
        "Pragma": "no-cache",
        "X-Robots-Tag": "noindex, noarchive",
    })
    if not frappe.session.user or frappe.session.user == "Guest":
        raise frappe.PermissionError("Войдите в личный кабинет.")


def _general_allowed():
    from lms.lms.personal_learning import is_personal_learning
    from lms.lms.staff_policy import assigned_position

    if is_personal_learning():
        return False
    if frappe.session.user == "Administrator":
        return True
    if "System Manager" not in frappe.get_roles():
        return False
    position = assigned_position()
    # School totals include both people and enrollments across all courses.
    return position is None or (
        position["active"] and position["scope"] == "All"
        and {("contacts", "read"), ("course_access", "read")}.issubset(position["permissions"])
    )


def require_general():
    """Called before any school-wide chart or counter is queried."""
    if not scoped():
        return
    _private()
    if not _general_allowed():
        raise frappe.PermissionError("Общая статистика доступна только администраторам.")


def _progress(value):
    # Rounding a partial enrollment must not classify it as complete or unstarted.
    try:
        number = Decimal(str(value))
    except (ValueError, InvalidOperation):
        return 0.0
    if not number.is_finite() or not 0 < number <= 100:
        return 0.0
    if number == 100:
        return 100.0
    return max(0.01, min(99.99, round(float(number), 2)))


def _courses():
    from lms.lms.access_presentation import course_notice
    from lms.lms.avo_course_routes import annotate_course_ids
    from lms.lms.utils import can_view_course

    enrollments = frappe.get_all(
        "LMS Enrollment", filters={"member": frappe.session.user},
        fields=["course", "progress"], limit_page_length=0,
    )
    progress = {row["course"]: _progress(row.get("progress")) for row in enrollments if row.get("course")}
    if not progress:
        return []

    account = _ACCOUNTS[frappe.local.site]
    rows = frappe.get_all(
        "LMS Course", filters={"name": ["in", list(progress)]},
        fields=["name", "title", "custom_avo_account"], limit_page_length=0,
    )
    permitted = []
    for row in rows:
        name = row["name"]
        if name not in progress or name in (".", "..") or row.get("custom_avo_account") not in (None, "", account):
            continue
        if not can_view_course(name):
            continue
        notice = course_notice(name)
        if notice.get("visible") and (notice.get("available") or notice.get("retained_access")):
            permitted.append(row)

    courses = []
    for row in annotate_course_ids(permitted):
        # The route resolver verifies numeric identity, provenance and uniqueness.
        ident = row.get("avo_course_id")
        path = "avo/" + ident if ident else quote(row["name"], safe="")
        courses.append({
            "title": row.get("title") or row["name"],
            "url": "/lms/courses/" + path + "?personalLearning=1",
            "progress": progress[row["name"]],
        })
    return sorted(courses, key=lambda row: (row["title"].casefold(), row["url"]))


@frappe.whitelist(methods=["GET"])
def overview():
    """The caller cannot supply the learner, role, course list or school."""
    _private()
    if not scoped():
        raise frappe.PermissionError("Статистика недоступна.")
    if _general_allowed():
        return {"mode": "school"}
    return {"mode": "personal", "courses": _courses()}
