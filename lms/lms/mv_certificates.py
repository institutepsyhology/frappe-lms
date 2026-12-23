"""Private on-demand PDFs for imported MasterVision awards. No File or PDF cache."""

import base64
import hashlib
import io
import json
import re
from datetime import datetime

import frappe

SITE = "my-lk.mastervision.su"
ACCOUNT = "mastervision"
TEMPLATE = "MV Certificate Template"
ISSUE = "MV Certificate Issue"
FONTS = {"arial": ("DejaVu Sans", False), "timesbd": ("DejaVu Serif", True)}
NAME_FIELDS = ("last_name", "first_name", "middle_name")
CUSTOMER_FIELDS = [*NAME_FIELDS, "custom_avo_account", "custom_avo_contact_id"]
BLOCKS = ("name_block", "date_block", "number_block")
# Use the printed programme names on student cards. The Desk retains the
# original administrative names, which include internal marketing labels.
LEARNER_TITLES = {
    "12": "Метафизика заболеваний. Исцеление тела, Души и Духа",
    "33": "Дизайн Человека. Ключи к механике человека",
    "38": "Образец. Общая психология. Вводный курс",
    "39": "Все грани личности вашего клиента через Дизайн Человека",
}


def _require(condition):
    if not condition:
        raise frappe.PermissionError("Сертификат недоступен")


def _private():
    frappe.local.response_headers.update({
        "Cache-Control": "private, no-store, max-age=0",
        "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff",
        "X-Robots-Tag": "noindex, noarchive",
    })
    _require(frappe.local.site == SITE and frappe.session.user not in (None, "", "Guest"))


def _valid(value):
    return isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,19}", value)


def _user():
    # Read the actual User record on this request, even in a long-lived session.
    return frappe.db.get_value("User", frappe.session.user, [*CUSTOMER_FIELDS, "enabled"], as_dict=True)


def _matches(person, source):
    return (person and _valid(source) and person.custom_avo_account == ACCOUNT
            and person.custom_avo_contact_id == source)


def _owns(row, user):
    if not (user and user.enabled and _matches(user, row.source_contact_id)):
        return False
    if row.member:
        return row.member == frappe.session.user and not row.contact
    if row.contact:
        contact = frappe.db.get_value("Contact", row.contact, ["user", *CUSTOMER_FIELDS], as_dict=True)
        return _matches(contact, row.source_contact_id) and contact.user == frappe.session.user
    return False


def _can_read_registry():
    """The participant directory is available to students. The private ledger is not."""
    from lms.lms.personal_learning import is_personal_learning
    from lms.lms.staff_policy import assigned_position

    if is_personal_learning():
        return False
    if frappe.session.user == "Administrator":
        return True
    if "System Manager" not in frappe.get_roles():
        return False
    position = assigned_position()
    if position is not None:
        # Historical awards do not have an LMS course that could establish ownership.
        if not position["active"] or position["scope"] != "All" or not {
            ("contacts", "read"), ("course_access", "read")
        }.issubset(position["permissions"]):
            return False
    return all(frappe.has_permission(dt, "read") for dt in (ISSUE, TEMPLATE))


def _registry_name(person):
    # Imported profiles occasionally have contact details in a name field.
    parts = (" ".join((person.get(key) or "").split()) for key in NAME_FIELDS)
    contact = r"@|(?:\d[\s()+.\-]*){7,}|https?://"
    name = " ".join(part for part in parts if part and not re.search(contact, part, re.I))
    return "" if re.search(contact, name, re.I) else name


def _recipients(issues, kind, field):
    links = {row[field] for row in issues if row[field]}
    if not links:
        return {}
    return {
        row.name: row for row in frappe.get_all(
            kind, filters={"name": ["in", sorted(links)], "custom_avo_account": ACCOUNT},
            fields=["name", *CUSTOMER_FIELDS], limit_page_length=0
        )
    }


@frappe.whitelist(methods=["GET"])
def registry():
    """Return the fixed MV import in one request, without email, artwork or PDF data."""
    _private()
    if not _can_read_registry():
        user = _user()
        profile = user.custom_avo_contact_id if user and user.enabled else None
        mine = my_issues(profile=profile) if _matches(user, profile) else []
        return {"mode": "own" if mine else "native", "issues": mine}

    templates = frappe.get_list(
        TEMPLATE, fields=["name", "title", *BLOCKS], order_by="title asc", limit_page_length=0
    )
    issues = frappe.get_list(
        ISSUE, fields=["name", "member", "contact", "issued_at", "certificate_template",
                       "source_contact_id", "certificate_number"],
        order_by="issued_at desc, name desc", limit_page_length=0
    )
    people = _recipients(issues, "User", "member")
    contacts = _recipients(issues, "Contact", "contact")
    designs = {t.name: {
        "id": t.name, "title": t.title, "count": 0,
        "fields": [label for field, label in zip(BLOCKS, ("ФИО", "Дата", "Номер"))
                   if json.loads(t[field])["visible"]],
    } for t in templates}
    result = []
    for row in issues:
        design = designs.get(row.certificate_template)
        if not design:
            continue
        design["count"] += 1
        person = people.get(row.member) if row.member else contacts.get(row.contact)
        matched = bool(_matches(person, row.source_contact_id))
        result.append({
            "id": row.name, "template": design["id"], "issued_at": str(row.issued_at),
            "title": LEARNER_TITLES.get(design["id"], design["title"]),
            "number": row.certificate_number or "",
            "recipient": _registry_name(person) if matched else "",
            "contact_id": row.source_contact_id, "available": matched,
        })
    return {"mode": "staff", "templates": list(designs.values()), "issues": result}


@frappe.whitelist(methods=["GET"])
def my_middle_name():
    _private()
    person = _user()
    _require(person and person.enabled)
    return person.middle_name or ""


@frappe.whitelist(methods=["GET"])
def my_issues(profile: str):
    _private()
    user = _user()
    if not _matches(user, profile) or not user.enabled:
        return []
    rows = frappe.get_all(
        ISSUE, filters={"source_contact_id": profile},
        fields=["name", "source_contact_id", "member", "contact", "certificate_template", "issued_at"],
        order_by="issued_at desc, name desc", limit_page_length=0,
    )
    rows = [r for r in rows if _owns(r, user)]
    if not rows:
        return []
    titles = dict(frappe.get_all(
        TEMPLATE, filters={"name": ["in", list({r.certificate_template for r in rows})]},
        fields=["name", "title"], as_list=True, limit_page_length=0,
    ))
    return [{"id": r.name, "title": LEARNER_TITLES.get(r.certificate_template, titles[r.certificate_template]),
             "issued_at": str(r.issued_at)} for r in rows]


def _text(person, pattern):
    parts = {key: " ".join(str(person.get(key) or "").split()) for key in NAME_FIELDS}
    parts["name"] = parts["first_name"]
    # Do not evaluate expressions or interpolate nested user data.
    result = re.sub(r"\{(name|first_name|last_name|middle_name)\}", lambda m: parts[m[1]], pattern)
    return " ".join(result.split())


def _draw(ctx, block, text, scale):
    import cairocffi as cairo

    if not block["visible"]:
        return
    if not text or len(text) > 512:
        raise ValueError("Отсутствует или слишком длинное значение поля")
    family, bold = FONTS[block["font"]]
    ctx.select_font_face(family, cairo.FONT_SLANT_NORMAL,
                         cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    color = bytes.fromhex(block["color"])
    ctx.set_source_rgb(*(part / 255 for part in color))
    align = {"left": 0, "center": 0.5, "right": 1}[block["align"]]
    # Match the cap height of the original Times / Arial editor fonts.
    size = block["size"] * scale * (0.9 if bold else 0.94)
    ctx.set_font_size(size)
    x, y, width, height, _, _ = ctx.text_extents(text)
    factor = min(1, block["max_width"] * scale / max(width, 1), size / max(height, 1))
    if factor < 1:
        ctx.set_font_size(size * factor)
        x, y, width, height, _, _ = ctx.text_extents(text)
    ctx.move_to(block["x"] * scale - x - width * align,
                block["y"] * scale - y - height / 2)
    ctx.show_text(text)


def render(template, person, issued_at, number):
    """Only the blank artwork is persisted. The output buffer belongs to this call."""
    import cairocffi as cairo
    from PIL import Image

    raw = base64.b64decode(template["artwork"], validate=True)
    if hashlib.sha256(raw).hexdigest() != template["artwork_sha256"]:
        raise ValueError("Повреждён макет")
    with Image.open(io.BytesIO(raw)) as img:
        w, h = img.size
        if img.format != "JPEG" or w * h > 16_000_000 or min(w, h) < 1:
            raise ValueError("Неверный формат подложки")
        passthrough = img.mode == "RGB"
        pixels = bytearray(img.convert("RGB").tobytes("raw", "BGRX"))
    surface = cairo.ImageSurface.create_for_data(pixels, cairo.FORMAT_RGB24, w, h)
    # A CMYK JPEG must use the converted RGB buffer, never the original stream.
    if passthrough:
        surface.set_mime_data("image/jpeg", raw)
    data = io.BytesIO()
    page = cairo.PDFSurface(data, w * 0.75, h * 0.75)
    ctx = cairo.Context(page)
    ctx.scale(0.75, 0.75)
    ctx.set_source_surface(surface, 0, 0)
    ctx.paint()
    name, date, serial = [json.loads(template[key]) for key in BLOCKS]
    scale = w / float(template["design_width"])
    _draw(ctx, name, _text(person, name.get("pattern", "{last_name} {name} {middle_name}")), scale)
    if date["visible"]:
        when = datetime.fromisoformat(str(issued_at))
        _draw(ctx, date, when.strftime(date["format"]), scale)
    if serial["visible"]:
        _draw(ctx, serial, serial.get("prefix", "") + str(number or "") if number else "", scale)
    ctx.show_page()
    page.finish()
    return data.getvalue()


def _template(key):
    return frappe.db.get_value(TEMPLATE, key, [*BLOCKS, "design_width", "artwork", "artwork_sha256"], as_dict=True)


def _respond(data, filename, download):
    _require(download in ("0", "1"))
    frappe.local.response.update({
        "type": "download", "content_type": "application/pdf",
        "display_content_as": "attachment" if download == "1" else "inline",
        "filename": filename + ".pdf", "filecontent": data,
    })


@frappe.whitelist(methods=["GET"])
def pdf(issue: str, download: str = "0"):
    _private()
    _require(_valid(issue))
    row = frappe.db.get_value(ISSUE, issue, [
        "member", "contact", "source_contact_id", "certificate_template", "issued_at", "certificate_number"
    ], as_dict=True)
    _require(row)
    user = _user()
    if not _owns(row, user):
        _require(_can_read_registry())
        kind, link = ("User", row.member) if row.member else ("Contact", row.contact)
        _require(link)
        user = frappe.db.get_value(kind, link, CUSTOMER_FIELDS, as_dict=True)
        _require(_matches(user, row.source_contact_id))
    data = render(_template(row.certificate_template), user, row.issued_at, row.certificate_number)
    _respond(data, "certificate-" + issue, download)


@frappe.whitelist(methods=["GET"])
def preview(template: str):
    _private()
    _require(_valid(template) and _can_read_registry())
    artwork = _template(template)
    _require(artwork)
    person = dict(last_name="Иванов", first_name="Иван", middle_name="Иванович")
    _respond(render(artwork, person, "2001-02-03", "0001"), "sample-" + template, "0")
