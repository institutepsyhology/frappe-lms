# Appended to mv_certificates.py by build_admin.py for the single-module HTTP overlay.
import math
import secrets

if "TEMPLATE" not in globals():
    from lms.lms.mv_certificates import (
        ACCOUNT, BLOCKS, CUSTOMER_FIELDS, FONTS, ISSUE, NUMBER_PATTERN, NUMBER_TAG, SITE, TEMPLATE, _can_manage_registry,
        _matches, _private, _registry_name, _require, _valid, base64, datetime,
        frappe, hashlib, io, json, re, render,
    )

_MAX_IMAGE = 6 * 1024 * 1024
_PREVIEW_BASE = "https://" + SITE + "/api/method/lms.lms.mv_certificates."
_NAME_FORMATS = (
    "{last_name} {name} {middle_name}", "{name} {middle_name} {last_name}",
    "{name} {last_name}", "{last_name} {name}", "{name} {middle_name}", "{name}",
)
_DATE_FORMATS = ("%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d")
_ISSUE_SERIES = "MV Certificate:" + ACCOUNT + ":issue"
_IMPORT_END = 175  # Verified original AVO IDs are exactly 1..175, including hidden numbers.


def _manager():
    _private()
    _require(_can_manage_registry())


def _check(ok, reason):
    if not ok:
        raise frappe.ValidationError(reason)


def _payload(value):
    _check(isinstance(value, str) and len(value) <= 9_000_000, "Проверьте размер данных.")
    try:
        data = json.loads(value)
    except (ValueError, RecursionError):
        data = None
    _check(isinstance(data, dict), "Неверный формат запроса.")
    if "id" in data:
        _check(_valid(data["id"]) and data.get("modified"), "Обновите страницу и повторите попытку.")
    return data


def _line(value, limit, label, required=False):
    _check(isinstance(value, str) and len(value) <= limit and not re.search(r"[\x00-\x1f<>]", value),
           "Проверьте поле «" + label + "».")
    value = value.strip()
    _check(value or not required, "Заполните поле «" + label + "».")
    return value


def _measure(value, low, high):
    _check(type(value) in (float, int) and low <= value <= high and math.isfinite(value),
           "Проверьте размер текста, ширину и координаты на бланке.")
    return value


def _block(key, value, width, height):
    _check(isinstance(value, dict) and type(value.get("visible")) is bool, "Проверьте настройки полей.")
    if not value["visible"] and "x" not in value:
        return {"visible": False}
    _check(value.get("font") in tuple(FONTS) and value.get("align") in ("left", "right", "center")
           and isinstance(value.get("color"), str) and re.fullmatch("[a-fA-F0-9]{6}", value["color"]),
           "Проверьте шрифт, цвет и выравнивание.")
    result = dict(visible=value["visible"], x=_measure(value.get("x"), 0, width),
                  y=_measure(value.get("y"), 0, height + 0.001),
                  font=value["font"], align=value["align"], color=value["color"],
                  size=_measure(value.get("size"), 1, min(240, height)),
                  max_width=_measure(value.get("max_width"), 1, width))
    if key == "name_block":
        _check(value.get("pattern") in _NAME_FORMATS, "Выберите формат ФИО.")
        result["pattern"] = value["pattern"]
    elif key == "date_block":
        _check(value.get("format") in _DATE_FORMATS, "Выберите формат даты.")
        result["format"] = value["format"]
    else:
        prefix = value.get("prefix", "")
        _line(prefix, 32, "Префикс")
        result["prefix"] = prefix
        pattern = _line(value.get("pattern", NUMBER_PATTERN), 100, "Шаблон номера", True)
        _check(sum(tag.startswith("0") for tag in NUMBER_TAG.findall(pattern)) == 1
               and re.fullmatch(r"[0-9A-Za-zА-Яа-яЁё –—-]*", NUMBER_TAG.sub("", pattern)),
               "Укажите один тег номера, например {0000}. Для даты доступны {day}, {month}, {year}.")
        result["pattern"] = pattern
    return result


def _locked(kind, key, modified):
    _check(_valid(key), "Неверный идентификатор.")
    stamp = frappe.db.get_value(kind, key, "modified", for_update=True)
    _check(stamp, "Запись уже удалена. Обновите страницу.")
    if str(stamp) != modified:
        raise frappe.TimestampMismatchError("Запись уже изменена. Обновите страницу и внесите правки заново.")


def _next_issue_id():
    """Reserve one school-wide ID under a row lock until Frappe commits the issue."""
    frappe.db.sql(
        "INSERT INTO `tabSeries` (`name`, `current`) VALUES (%s, %s) "
        "ON DUPLICATE KEY UPDATE `current`=GREATEST(`current`, VALUES(`current`))",
        (_ISSUE_SERIES, _IMPORT_END),
    )
    current = frappe.db.sql(
        "SELECT `current` FROM `tabSeries` WHERE `name`=%s FOR UPDATE", (_ISSUE_SERIES,)
    )[0][0]
    while current < 2_147_483_647:
        current += 1
        if not frappe.db.get_value(ISSUE, str(current), "name", for_update=True):
            frappe.db.sql("UPDATE `tabSeries` SET `current`=%s WHERE `name`=%s", (current, _ISSUE_SERIES))
            return str(current)
    raise frappe.ValidationError("Исчерпан диапазон номеров выдачи.")


def _write(kind, key, fields):
    # Only explicitly constructed fields reach Frappe. Do not grant generic Desk
    # write permissions that would bypass ownership, image and layout validation.
    if key:
        doc = frappe.get_doc(kind, key, for_update=True)
        doc.update(fields)
        doc.save(ignore_permissions=True)
    else:
        # A manual print override and a hidden number still belong to the same ledger.
        key = _next_issue_id() if kind == ISSUE else str(secrets.randbelow(9 * 10**14) + 10**14)
        suffix = "preview?template=" if kind == TEMPLATE else "pdf?issue="
        fields["preview_url"] = _PREVIEW_BASE + suffix + key
        doc = frappe.get_doc({"doctype": kind, **fields})
        doc.insert(ignore_permissions=True, set_name=key)
    _check(doc.name == key, "Проверьте идентификатор записи.")
    return {"id": key, "modified": str(frappe.db.get_value(kind, key, "modified"))}


@frappe.whitelist(methods=["GET"])
def template_detail(template: str):
    _manager()
    _check(_valid(template), "Выберите шаблон.")
    item = frappe.db.get_value(TEMPLATE, template, ["title", "modified", "design_width", "artwork", *BLOCKS],
                               as_dict=True)
    _check(item, "Шаблон недоступен.")
    return {"id": template, "modified": str(item.modified), "title": item.title,
            "design_width": item.design_width, "artwork": item.artwork,
            "count": frappe.db.count(ISSUE, {"certificate_template": template}),
            **{k: json.loads(item[k]) for k in BLOCKS}}


def _artwork(encoded, existing):
    from PIL import Image, ImageOps

    _check(isinstance(encoded, str) and 0 < len(encoded) <= _MAX_IMAGE * 4 // 3,
           "Выберите фон JPEG или PNG размером до 6 МБ.")
    try:
        raw = base64.b64decode(encoded, validate=True)
        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG"]) as image:
            w, h = image.size
            _check(0 < w * h <= 16_000_000 and max(w, h) <= 10000 and not getattr(image, "is_animated", False),
                   "Предельный размер фона — 16 мегапикселей и 10 000 пикселей по каждой стороне.")
            if not existing:
                # Re-encode untrusted uploads. Strip metadata and flatten transparent pixels onto white.
                image = ImageOps.exif_transpose(image)
                w, h = image.size
                rgba = image.convert("RGBA")
                blank = Image.new("RGB", (w, h), "white")
                blank.paste(rgba, mask=rgba.getchannel("A"))
                output = io.BytesIO()
                blank.save(output, "JPEG", quality=96, subsampling=0)
                raw = output.getvalue()
                _check(len(raw) <= _MAX_IMAGE, "Уменьшите разрешение фона.")
    except (ValueError, SyntaxError, OSError, Image.DecompressionBombError):
        raise frappe.ValidationError("Файл не читается. Выберите изображение JPEG или PNG.") from None
    return raw, w, h


@frappe.whitelist(methods=["POST"])
def save_template(payload: str):
    _manager()
    data = _payload(payload)
    key = data.get("id")
    if key:
        _locked(TEMPLATE, key, data.get("modified"))
    title = _line(data.get("title"), 140, "Название шаблона", True)
    width = _measure(data.get("design_width"), 100, 10000)
    existing = frappe.db.get_value(TEMPLATE, key, "artwork", for_update=True) if key else None
    encoded = data.get("artwork", existing)
    raw, w, h = _artwork(encoded, bool(existing and encoded == existing))
    blocks = {k: _block(k, data.get(k), width, width * h / w) for k in BLOCKS}
    fields = dict(title=title, design_width=width, artwork_sha256=hashlib.sha256(raw).hexdigest(),
                  artwork=base64.b64encode(raw).decode("ascii"))
    fields.update({k: json.dumps(b, ensure_ascii=False, separators=(",", ":")) for k, b in blocks.items()})
    render(fields, dict(last_name="Иванов", first_name="Иван", middle_name="Иванович"),
           "2001-02-03", None, serial_id="1")
    return _write(TEMPLATE, key, fields)


@frappe.whitelist(methods=["POST"])
def search_students(query: str):
    _manager()
    text = _line(query, 140, "Поиск", True)
    _check(len(text) >= 2 or text.isdecimal(), "Введите не менее двух символов.")
    words = text.split()
    _check(len(words) <= 8 and not re.search(r"[%\\]", text), "Уточните запрос.")
    # Fixed predicates, parameterised values. No public directory, wildcard-only queries or query URLs.
    values = [ACCOUNT]
    if text.isdecimal():
        condition = "custom_avo_contact_id = %s"
        values.append(text)
    elif "@" in text:
        condition = "(email = %s OR name = %s)"
        values.extend([text, text])
    else:
        condition = " AND ".join("full_name LIKE %s" for _ in words)
        values.extend("%" + part.replace("_", r"\_") + "%" for part in words)
    people = frappe.db.sql("""
        SELECT name, last_name, first_name, middle_name, custom_avo_contact_id
        FROM `tabUser`
        WHERE enabled = 1 AND user_type = 'Website User' AND name NOT IN ('Guest','Administrator')
          AND COALESCE(custom_avo_account,'') IN ('', %s) AND """ + condition + """
        ORDER BY full_name, name LIMIT 15""", tuple(values), as_dict=True)
    return [{"member": p.name, "label": _registry_name(p), "contact_id": p.custom_avo_contact_id or ""}
            for p in people]


def _student(member):
    _check(isinstance(member, str) and 0 < len(member) <= 140 and member not in ("Guest", "Administrator"),
           "Выберите ученика.")
    person = frappe.db.get_value("User", member, ["name", "enabled", "user_type", *CUSTOMER_FIELDS], as_dict=True)
    _check(person and person.enabled and person.user_type == "Website User"
           and person.custom_avo_account in (None, "", ACCOUNT), "Этот ученик недоступен.")
    source = person.custom_avo_contact_id
    _check(not source or _matches(person, source), "Проверьте привязку контакта.")
    return {"member": person.name, "contact": None, "source_contact_id": source or ""}


@frappe.whitelist(methods=["POST"])
def save_issue(payload: str):
    _manager()
    data = _payload(payload)
    template, key = data.get("template"), data.get("id")
    _check(_valid(template), "Выберите шаблон.")
    layout = frappe.db.get_value(TEMPLATE, template, ["number_block"], as_dict=True, for_update=True)
    _check(layout, "Выбранный шаблон недоступен.")
    stamp = data.get("issued_at")
    try:
        when = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
        _check(when.year >= 1000 and str(when) == stamp, "Проверьте дату и время выдачи.")
    except (TypeError, ValueError):
        raise frappe.ValidationError("Проверьте дату и время выдачи.") from None
    if key:
        _locked(ISSUE, key, data.get("modified"))
    # Omission on partial updates preserves the manual value. An explicit empty
    # field restores the original automatic number without consuming another ID.
    previous = frappe.db.get_value(ISSUE, key, "certificate_number", for_update=True) if key else ""
    number = _line(data.get("number", previous) or "", 140, "Номер")
    if key and "member" not in data:
        owner = frappe.db.get_value(ISSUE, key, ["member", "contact", "source_contact_id"],
                                    as_dict=True, for_update=True)
    else:
        owner = _student(data.get("member"))
    return _write(ISSUE, key, {**owner, "certificate_template": template,
                               "issued_at": stamp, "certificate_number": number})


@frappe.whitelist(methods=["POST"])
def delete_issue(issue: str, modified: str):
    _manager()
    _locked(ISSUE, issue, modified)
    frappe.delete_doc(ISSUE, issue, ignore_permissions=True)
    return {"id": issue}
