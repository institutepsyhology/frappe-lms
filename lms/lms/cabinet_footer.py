"""Public footer content and private settings scoped to the current LMS site."""
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from uuid import uuid4

import frappe

from lms.lms.cabinet_scripts import _audience, _request


SCHOOLS = {
    "my-lk.mastervision.su": "Master Vision",
    "my-lk.iomp.ru": "ИОМП",
    "my-lk.mv-centr.ru": "МВ-Центр",
}
VARIANTS = ("guest", "learner", "staff", "lesson")
BLOCKS = ("logo", "contacts", "support", "documents", "company", "social", "custom")
COLORS = ("background", "color", "linkColor")


def _default_variant(name):
    enabled = name in ("guest", "learner")
    blocks = []
    for kind in BLOCKS:
        block = dict(type=kind, enabled=False, title="", text="", image="", url="", links=[])
        if enabled and kind == "logo":
            block.update(enabled=True, title=SCHOOLS[frappe.local.site], url="/lms/courses")
        if enabled and kind == "custom":
            block["enabled"] = True
            block["links"].append(dict(label="Курсы", url="/lms/courses", icon=""))
            if name == "guest":
                block["links"].append(dict(label="Войти в кабинет", url="/login?redirect-to=%2Flms%2Fcourses", icon=""))
        blocks.append(block)
    return dict(enabled=enabled, columns=2, padding=24 if name == "guest" else 16,
                background="#f7f8fa", color="#253248", linkColor="#234986", blocks=blocks)


def _check(condition, message="Проверьте формат настроек подвала."):
    if not condition:
        raise frappe.ValidationError(message)


def _string(value, limit):
    _check(isinstance(value, str) and len(value) <= limit and not re.search(r"[\0\ud800-\udfff]", value),
           f"Укажите текст длиной до {limit} символов.")


def _url(value, link=False):
    _string(value, 2048)
    if not value and not link:
        return
    error = "Укажите путь от корня сайта или адрес HTTPS. Для ссылок также доступны mailto и tel."
    _check(not re.search(r"[\s\\\x00-\x1f\x7f]", value), error)
    if value.startswith("/") and not value.startswith("//"):
        return
    try:
        parsed = urlsplit(value)
        # Accessing port validates malformed text and out-of-range numbers.
        _ = parsed.port
    except ValueError:
        raise frappe.ValidationError(error) from None
    if link and parsed.scheme in ("mailto", "tel"):
        _check(parsed.path and not parsed.path.startswith("/") and not parsed.netloc, error)
    else:
        _check(parsed.scheme == "https" and parsed.hostname and parsed.username is None, error)


def _validate_block(block):
    _check(isinstance(block, dict) and set(block) - {"join"} ==
           {"type", "enabled", "title", "text", "image", "url", "links"})
    _check(type(block.get("join", False)) is bool)
    _check(block["type"] in BLOCKS and type(block["enabled"]) is bool)
    _string(block["title"], 120)
    # The editor preserves the original HTML of a custom block. The renderer
    # must sanitize it before insertion and render ordinary text as text.
    _string(block["text"], 15000)
    _url(block["image"])
    _url(block["url"])
    links = block["links"]
    _check(isinstance(links, list) and len(links) <= 20, "В блоке может быть до 20 ссылок.")
    for link in links:
        _check(isinstance(link, dict) and set(link) == {"label", "url", "icon"})
        _string(link["label"], 120)
        _check(link["label"].strip(), "Укажите название ссылки.")
        _url(link["url"], link=True)
        _url(link["icon"])


def _validate(state):
    _check(isinstance(state, dict) and set(state) == {"revision", "variants"})
    _check(isinstance(state["revision"], str))
    variants = state["variants"]
    _check(isinstance(variants, dict) and set(variants) == set(VARIANTS))
    for value in variants.values():
        _check(isinstance(value, dict) and set(value) == {"enabled", "columns", "padding", *COLORS, "blocks"})
        _check(type(value["enabled"]) is bool)
        _check(type(value["columns"]) is int and 1 <= value["columns"] <= 4, "Выберите от 1 до 4 колонок.")
        _check(type(value["padding"]) is int and 8 <= value["padding"] <= 64, "Отступ должен быть от 8 до 64 пикселей.")
        for key in COLORS:
            _check(isinstance(value[key], str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", value[key]),
                   "Укажите цвет в формате #rrggbb.")
        rows = value["blocks"]
        _check(isinstance(rows, list) and len(rows) == len(BLOCKS))
        for block in rows:
            _validate_block(block)
        _check({block["type"] for block in rows} == set(BLOCKS), "Каждый блок должен встречаться один раз.")
    return state


def _file():
    return Path(frappe.get_site_path("private", "lms-site-footer.json"))


def _read():
    path = _file()
    if not path.exists():
        return {"revision": "", "variants": {name: _default_variant(name) for name in VARIANTS}}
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
        raise frappe.ValidationError("Не удалось прочитать настройки подвала.") from None
    path = _file()
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if state["revision"] != _read()["revision"]:
            raise frappe.TimestampMismatchError("Настройки изменены в другой вкладке. Обновите страницу.")
        saved = dict(state, revision=uuid4().hex)
        data = json.dumps(saved, ensure_ascii=False, indent=2).encode("utf8")
        tmp = NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            with tmp:
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return saved


def _published(variant):
    if not variant["enabled"]:
        return None
    rows = []
    for block in variant["blocks"]:
        if not block["enabled"]:
            continue
        row = {key: block[key] for key in ("type", "enabled", "title", "text")}
        if block.get("join"):
            row["join"] = True
        if block["type"] in ("logo", "custom"):
            row.update(image=block["image"], url=block["url"])
        fields = ("label", "url", "icon") if block["type"] == "social" else ("label", "url")
        row["links"] = [{key: link[key] for key in fields} for link in block["links"]]
        rows.append(row)
    return dict(variant, blocks=rows)


@frappe.whitelist(allow_guest=True, methods=["GET"])
def active():
    _request()
    variants = _read()["variants"]
    return {"main": _published(variants[_audience()]), "lesson": _published(variants["lesson"])}
