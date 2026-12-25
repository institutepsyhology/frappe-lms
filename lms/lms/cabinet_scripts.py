"""Per-site LMS browser snippets. Never put the editor state in boot or a public DocType."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

import frappe

from lms.lms.cabinet_statistics import scoped
from lms.lms.personal_learning import is_personal_learning
from lms.lms.staff_policy import assigned_position


AUDIENCES = {"guest", "learner", "staff"}
PAGES = {"catalog", "courses", "lessons", "certificates", "account", "other"}
FIELDS = {"title", "code", "kind", "placement", "enabled", "audiences", "pages"}
STAFF = {"Moderator", "Course Creator", "Batch Evaluator", "System Manager"}


def _request(editor=False):
    frappe.local.response_headers.update({
        "Cache-Control": "private, no-store, max-age=0",
        "X-Robots-Tag": "noindex, noarchive",
    })
    if not scoped() or (editor and (frappe.session.user != "Administrator" or is_personal_learning())):
        raise frappe.PermissionError("Управлять скриптами может только Administrator.")


def _audience():
    user = frappe.session.user
    if not user or user == "Guest":
        return "guest"
    if is_personal_learning():
        return "learner"
    if user == "Administrator":
        return "staff"
    position = assigned_position()
    if position is not None:
        return "staff" if position["active"] else "learner"
    return "staff" if STAFF.intersection(frappe.get_roles()) else "learner"


def _check(condition, message="Проверьте формат настроек."):
    if not condition:
        raise frappe.ValidationError(message)


def _selection(values, allowed):
    return (isinstance(values, list) and all(isinstance(v, str) and v in allowed for v in values)
            and len(set(values)) == len(values))


def _validate(value):
    _check(isinstance(value, dict) and set(value) == {"revision", "paused", "scripts"})
    _check(isinstance(value["revision"], str) and type(value["paused"]) is bool)
    rows = value["scripts"]
    _check(isinstance(rows, list) and len(rows) <= 40, "Можно сохранить до 40 скриптов.")
    for row in rows:
        _check(isinstance(row, dict) and set(row) == FIELDS)
        _check(row["kind"] in ("html", "js") and row["placement"] in ("head", "body"))
        _check(type(row["enabled"]) is bool)
        _check(_selection(row["audiences"], AUDIENCES) and row["audiences"], "Выберите аудиторию.")
        _check(_selection(row["pages"], PAGES))
        for field, limit in (("title", 100), ("code", 100000)):
            text = row[field]
            _check(isinstance(text, str) and text.strip() and len(text) <= limit and "\0" not in text,
                   "Укажите название до 100 символов и код до 100 000 символов.")
    return value


def _file():
    # Outside both public/files and the private/files download handler.
    return Path(frappe.get_site_path("private", "lms-site-scripts.json"))


def _read():
    path = _file()
    if not path.exists():
        return {"revision": "", "paused": False, "scripts": []}
    return _validate(json.loads(path.read_text(encoding="utf8")))


@frappe.whitelist(methods=["GET"])
def settings():
    _request(editor=True)
    return _read()


@frappe.whitelist(methods=["POST"])
def save(payload):
    _request(editor=True)
    import fcntl

    try:
        state = _validate(json.loads(payload) if isinstance(payload, str) else payload)
    except ValueError:
        raise frappe.ValidationError("Не удалось прочитать настройки.") from None
    path = _file()
    # All HTTP workers share the site's persistent directory. Readers always
    # see a complete revision, including during simultaneous edits.
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if state["revision"] != _read()["revision"]:
            raise frappe.TimestampMismatchError("Настройки изменены в другой вкладке. Обновите страницу.")
        state["revision"] = uuid4().hex
        data = json.dumps(state, ensure_ascii=False, indent=2).encode("utf8")
        tmp = NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            with tmp:
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return state


@frappe.whitelist(allow_guest=True, methods=["GET"])
def active():
    """Return only snippets published to this session, with no private labels or drafts."""
    _request()
    state = _read()
    if state["paused"] or not state["scripts"]:
        return []
    audience = _audience()
    return [
        {key: row[key] for key in ("code", "kind", "placement", "pages")}
        for row in state["scripts"] if row["enabled"] and audience in row["audiences"]
    ]
