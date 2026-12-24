"""Staff-only history, contact links and verified references to LMS content."""

from urllib.parse import quote

if "current_config" not in globals():
    from lms.lms.mv_certificates import (
        CUSTOMER_FIELDS, _can_read_registry, _private, _recipient_matches, _registry_name,
        _require, _valid, current_config, datetime, frappe, json, re,
    )
    from lms.lms.mv_certificate_admin import _check, _line, _manager


# In the original MV designs only one line was reserved for a name. For manual
# multi-line labels use the free band between the two existing lines of artwork.
# Keyed by the JPEG digest, not an editable template ID. Native pixels, in order:
# original centre, last occupied row above the name, first occupied row below it.
_MV_NAME_BANDS = {
    "47479f5b5fd0": (346, 325, 359), "1167ae71c083": (317, 291, 341),
    "6901c178f333": (318, 292, 341), "451d064a075c": (332, 304, 356),
    "c592403d71cf": (334, 304, 355), "9d579f380959": (340, 312, 367),
    "7dbff64d34a3": (321, 293, 334), "b04334bcb9c7": (338, 308, 362),
    "8a9417c68bc4": (327, 290, 354), "ac9ad70eac03": (326, 290, 354),
    "2d52ced230b0": (506, 461, 543), "90cfd4e9b3c4": (501, 461, 544),
    "d93bdee54b80": (334, 302, 353), "0fd6bcc59280": (334, 309, 352),
    "200b004664de": (317, 291, 341), "94b86a7e1ff2": (317, 293, 342),
    "23d0360dfda3": (275, 247, 300), "9d949c4d0dde": (274, 248, 301),
    "12cc29cd762a": (288, 265, 310), "b55ea85a1411": (286, 259, 315),
    "ba6c95e1493c": (293, 262, 317), "a22fe087e375": (293, 262, 317),
    "ed63c137d86d": (346, 327, 360), "c1b08059dfb5": (360, 335, 383),
    "f608a619921b": (365, 337, 377), "bd3cfe81e9ed": (346, 314, 359),
    "db7d4fce3de0": (346, 313, 359), "d2f5452990a4": (298, 259, 331),
    "140ef7f254b6": (377, 340, 394),
}


def _multiline_box(block, digest, scale):
    band = _MV_NAME_BANDS.get(digest[:12])
    if band and abs(block["y"] * scale - band[0]) < 1:
        _, top, bottom = band
        return dict(block, y=(top + bottom) / (2 * scale), height_limit=bottom - top - 10)
    return block


def _manual_name(value):
    _check(isinstance(value, str), "Проверьте ФИО на сертификате.")
    lines = [line.strip() for line in re.split(r"\\n|\r\n?|\n", value) if line.strip()]
    _check(len(lines) <= 4 and (lines or not value.strip()), "Введите ФИО, до четырёх строк.")
    return _line("\\n".join(lines), 140, "ФИО на сертификате")


def _manual_date(value):
    value = _line(value, 140, "Дата на сертификате")
    _check(not re.search(r"\d{1,2}\s*:\s*\d{2}", value), "Укажите дату без времени.")
    # Preserve AVO's literal date labels. Validate calendar dates entered as numbers.
    for pattern, fmt in ((r"\d{4}-\d{2}-\d{2}", "%Y-%m-%d"),
                         (r"\d{1,2}\.\d{1,2}\.\d{4}", "%d.%m.%Y")):
        if re.fullmatch(pattern, value):
            try:
                datetime.strptime(value, fmt)
            except ValueError:
                raise frappe.ValidationError("Проверьте календарную дату на сертификате.") from None
    return value


def _issue_source(row, school):
    if row.issue_source in ("manual", "auto"):
        return row.issue_source
    # The importer ran as Administrator. It is not the issuer of the original awards.
    return "import" if int(row.name) <= school.import_end else "auto"


def _created(row, school):
    return row.issued_at if _issue_source(row, school) == "import" else row.creation


def _staff_names(issues):
    actors = {r.issued_by for r in issues if r.issued_by and r.issue_source == "manual"}
    if not actors:
        return {}
    users = frappe.get_all("User", filters={"name": ["in", list(actors)]},
                           fields=["name", "first_name", "middle_name", "last_name"], limit_page_length=0)
    return {user.name: _registry_name(user) or "Сотрудник" for user in users}


def _contact_access():
    from lms.lms.staff_authority import has_capability
    return has_capability("contacts", "read")


def _contact_url(row):
    if _valid(row.source_contact_id):
        return "/lms/settings/contacts/" + row.source_contact_id
    if not row.source_contact_id and row.member and _valid(row.name):
        return "/api/method/lms.lms.mv_certificates.open_contact?issue=" + row.name
    return ""


@frappe.whitelist(methods=["GET"])
def open_contact(issue: str):
    """Resolve a local member on demand without putting email addresses in the registry."""
    school = _private()
    _require(_valid(issue) and _can_read_registry() and _contact_access())
    row = frappe.db.get_value(school.issue, issue, ["member", "contact", "source_contact_id"], as_dict=True)
    _require(row and row.member and not row.contact and not row.source_contact_id)
    person = frappe.db.get_value("User", row.member, CUSTOMER_FIELDS, as_dict=True)
    _require(person and _recipient_matches(person, row))
    frappe.local.response.update({"type": "redirect", "location": "/lms/settings/users/" + quote(row.member, safe="")})


def _reference_pairs(items):
    _check(isinstance(items, list) and len(items) <= 200, "Допускается до 200 привязок.")
    pairs = []
    for item in items:
        _check(isinstance(item, dict) and item.get("kind") in ("course", "lesson") and
               isinstance(item.get("id"), str) and 0 < len(item["id"]) <= 140, "Проверьте курс или урок.")
        pairs.append((item["kind"], item["id"]))
    _check(len(set(pairs)) == len(pairs), "Курс или урок указан дважды.")
    return pairs


def _content_by_id(pairs):
    """Resolve in two batched reads. Titles and parent courses can change after assignment."""
    school = current_config()
    fields = ["name", "title", "custom_lms_id", "custom_avo_account", "custom_avo_id"]

    def records(kind, keys, columns):
        if not keys:
            return {}
        rows = frappe.get_all(kind, fields=columns, filters={"name": ["in", sorted(keys)]}, limit_page_length=0)
        return {r.name: r for r in rows if r.custom_avo_account in (None, "", school.account)}

    def ref(doc):
        num = doc.custom_lms_id
        if _valid(num) and (not doc.custom_avo_id or doc.custom_avo_id == num):
            return num
        return ""

    lessons = records("Course Lesson", {key for kind, key in pairs if kind == "lesson"}, [*fields, "course"])
    courses = records("LMS Course", {key for kind, key in pairs if kind == "course"} |
                      {r.course for r in lessons.values() if r.course}, fields)
    result = {}
    for kind, key in pairs:
        lesson = lessons.get(key) if kind == "lesson" else None
        if kind == "lesson" and not lesson:
            continue
        course = courses.get(lesson.course if lesson else key)
        if not course:
            continue
        parent = ref(course)
        number = ref(lesson) if lesson else parent
        url = ""
        if parent and number:
            url = "/lms/courses/avo/" + parent + ("/lessons/" + number if lesson else "")
        elif not lesson:
            url = "/lms/courses/" + quote(key, safe="")
        result[kind, key] = dict(kind=kind, id=key, ref=number, url=url, title=(lesson or course).title or key,
                                 course_title=course.title if lesson else "")
    return result


def _usage_lists(templates):
    pairs = {t.name: _reference_pairs(json.loads(t.usage_refs or "[]")) for t in templates}
    resolved = _content_by_id({pair for refs in pairs.values() for pair in refs})
    # A removed lesson must not break the whole registry. Keep a visible, removable entry.
    return {key: [resolved.get((kind, ident)) or dict(kind=kind, id=ident, title="Недоступно", url="")
                  for kind, ident in refs] for key, refs in pairs.items()}


def _encode_usage(items):
    pairs = _reference_pairs(items)
    _check(len(_content_by_id(pairs)) == len(pairs), "Курс или урок недоступен. Проверьте привязки.")
    return json.dumps([{"kind": kind, "id": key} for kind, key in pairs],
                      ensure_ascii=False, separators=(",", ":"))


@frappe.whitelist(methods=["POST"])
def search_usage(query: str):
    school = _manager()
    text = _line(query, 140, "Поиск курса или урока")
    _check((len(text) >= 2 or _valid(text)) and len(text.split()) <= 8, "Уточните поиск курса или урока.")
    words = text.split()
    pairs = []
    for kind, table in (("course", "LMS Course"), ("lesson", "Course Lesson")):
        args = [school.account]
        clauses = []
        for word in words:
            like = "%" + word.replace("\\", "\\\\").replace("_", "\\_").replace("%", "\\%") + "%"
            clauses.append("(title LIKE %s OR custom_lms_id = %s OR name = %s)")
            args.extend((like, word, word))
        args.extend((text, text))
        # Table names come only from the fixed pair above, not the search box.
        sql = (f"SELECT name FROM `tab{table}`" +
               " WHERE COALESCE(custom_avo_account,'') IN ('',%s) AND " + " AND ".join(clauses) +
               " ORDER BY custom_lms_id = %s DESC, title = %s DESC, title, name LIMIT 25")
        pairs.extend((kind, row[0]) for row in frappe.db.sql(sql, tuple(args)))
    found = _content_by_id(pairs)
    return [found[p] for p in pairs if p in found]
