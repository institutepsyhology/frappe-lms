"""Private on-demand PDF and PNG certificates for MasterVision and IOMP."""

import base64
import hashlib
import io
import json
import re
from datetime import datetime
from typing import NamedTuple

import frappe

# Keep the original MV names for the existing import and verification scripts.
# HTTP requests must always resolve their school from the Frappe request context.
SITE = "my-lk.mastervision.su"
ACCOUNT = "mastervision"
TEMPLATE = "MV Certificate Template"
ISSUE = "MV Certificate Issue"
_ISSUE_SERIES = "MV Certificate:" + ACCOUNT + ":issue"
_IMPORT_END = 175  # Verified original AVO IDs are exactly 1..175, including hidden numbers.
IOMP_SITE = "my-lk.iomp.ru"
IOMP_ACCOUNT = "iomp"
IOMP_IMPORT_END = 6742  # Highest imported IOMP issue ID. Independent of the MV series.


class CertificateSite(NamedTuple):
    site: str
    account: str
    template: str
    issue: str
    issue_series: str
    import_end: int

    @property
    def preview_base(self):
        return "https://" + self.site + "/api/method/lms.lms.mv_certificates."

    @property
    def override_fields(self):
        return ("name_override", "date_override")


_SCHOOLS = {
    SITE: CertificateSite(SITE, ACCOUNT, TEMPLATE, ISSUE, _ISSUE_SERIES, _IMPORT_END),
    IOMP_SITE: CertificateSite(IOMP_SITE, IOMP_ACCOUNT, "IOMP Certificate Template", "IOMP Certificate Issue",
                               "IOMP Certificate:" + IOMP_ACCOUNT + ":issue", IOMP_IMPORT_END),
}


def current_config():
    """Resolve on every call. Workers can serve several schools in one process."""
    config = _SCHOOLS.get(getattr(frappe.local, "site", None))
    if config is None:
        raise frappe.PermissionError("Сертификат недоступен")
    return config


FONTS = {"arial": ("DejaVu Sans", False), "timesbd": ("DejaVu Serif", True)}
NAME_FIELDS = ("last_name", "first_name", "middle_name")
TWO_LINE_NAME = r"{last_name}\n{name} {middle_name}"
CUSTOMER_FIELDS = [*NAME_FIELDS, "custom_avo_account", "custom_avo_contact_id"]
BLOCKS = ("name_block", "date_block", "number_block")
CONTENT_TYPES = {"pdf": "application/pdf", "png": "image/png"}
NUMBER_PATTERN = "{0000}"
NUMBER_TAG = re.compile(r"\{(0{1,20}|day|month|year)\}")
# Use the printed programme names on student cards. The Desk retains the
# original administrative names, which include internal marketing labels.
LEARNER_TITLES = {
    "12": "Метафизика заболеваний. Исцеление тела, Души и Духа",
    "33": "Дизайн Человека. Ключи к механике человека",
    "38": "Образец. Общая психология. Вводный курс",
    "39": "Все грани личности вашего клиента через Дизайн Человека",
}
# Apply the legacy print label only while the corresponding AVO title is unchanged.
_ORIGINAL_TITLES = {
    "12": "cf9b694b88319f5d", "33": "f795ce7c0e1027b9",
    "38": "ad3cac0e7d068e26", "39": "93722a99883e5fb2",
}


def _learner_title(key, title):
    if (current_config().site == SITE and key in _ORIGINAL_TITLES
            and hashlib.sha256(title.encode()).hexdigest()[:16] == _ORIGINAL_TITLES[key]):
        return LEARNER_TITLES[key]
    return title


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
    _require(frappe.session.user not in (None, "", "Guest"))
    return current_config()


def _valid(value):
    return isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,19}", value)


def _user():
    # Read the actual User record on this request, even in a long-lived session.
    return frappe.db.get_value("User", frappe.session.user, [*CUSTOMER_FIELDS, "enabled"], as_dict=True)


def _matches(person, source):
    return (person and _valid(source) and person.custom_avo_account == current_config().account
            and person.custom_avo_contact_id == source)


def _recipient_matches(person, row):
    # A local Website User can be issued an award without any AVO identifier.
    # Only new, member-linked records can ever use this path.
    if not row.source_contact_id and row.member and not row.contact:
        return bool(person and person.custom_avo_account in (None, "", current_config().account))
    return _matches(person, row.source_contact_id)


def _owns(row, user):
    if not (user and user.enabled and _recipient_matches(user, row)):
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

    school = current_config()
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
    return all(frappe.has_permission(dt, "read") for dt in (school.issue, school.template))


def _can_manage_registry():
    if not _can_read_registry():
        return False
    if frappe.session.user == "Administrator":
        return True
    from lms.lms.staff_policy import assigned_position
    return assigned_position() is None and frappe.db.get_value("User", frappe.session.user, "enabled") == 1


def _registry_name(person):
    # Imported profiles occasionally have contact details in a name field.
    parts = (" ".join((person.get(key) or "").split()) for key in NAME_FIELDS)
    contact = r"@|(?:\d[\s()+.\-]*){7,}|https?://"
    name = " ".join(part for part in parts if part and not re.search(contact, part, re.I))
    return "" if re.search(contact, name, re.I) else name


def _certificate_number(block, issued_at, serial, override):
    """Resolve the printed value without consuming a sequence in a read request."""
    if override:
        return str(override)
    if not block["visible"] or not serial:
        return ""
    stamp = datetime.fromisoformat(str(issued_at))
    tokens = {"day": f"{stamp.day:02}", "month": f"{stamp.month:02}", "year": f"{stamp.year:04}"}
    return NUMBER_TAG.sub(lambda match: tokens.get(match[1], str(serial).zfill(len(match[1]))),
                          block.get("pattern", NUMBER_PATTERN))


def _recipients(issues, kind, field):
    links = {row[field] for row in issues if row[field]}
    if not links:
        return {}
    return {
        row.name: row for row in frappe.get_all(
            kind, filters={"name": ["in", sorted(links)]},
            fields=["name", *CUSTOMER_FIELDS], limit_page_length=0
        )
    }


def _details():
    # The HTTP overlay bundles the helpers. In a source checkout they live in a sibling module.
    if "_usage_lists" in globals():
        import sys
        return sys.modules[__name__]
    from lms.lms import mv_certificate_details
    return mv_certificate_details


@frappe.whitelist(methods=["GET"])
def registry():
    """Return this school's awards without email, artwork or PDF data."""
    school = _private()
    if not _can_read_registry():
        user = _user()
        mine = _personal_issues(user) if user and user.enabled else []
        return {"mode": "own" if mine else "native", "issues": mine}

    templates = frappe.get_list(
        school.template, fields=["name", "title", "usage_refs", *BLOCKS], order_by="title asc", limit_page_length=0
    )
    issues = frappe.get_list(
        school.issue, fields=["name", "member", "contact", "issued_at", "certificate_template",
                              "source_contact_id", "certificate_number", "creation", "issue_source", "issued_by",
                              "modified", *school.override_fields],
        order_by="creation desc", limit_page_length=0
    )
    people = _recipients(issues, "User", "member")
    contacts = _recipients(issues, "Contact", "contact")
    numbering = {t.name: json.loads(t.number_block) for t in templates}
    dates = {t.name: json.loads(t.date_block) for t in templates}
    details = _details()
    usage = details._usage_lists(templates)
    actors = details._staff_names(issues)
    contact_access = details._contact_access()
    issues.sort(key=lambda r: (str(details._created(r, school)), int(r.name)), reverse=True)
    designs = {t.name: {
        "id": t.name, "title": t.title, "count": 0, "usage": usage[t.name],
        "number_pattern": (numbering[t.name].get("pattern", NUMBER_PATTERN)
                           if numbering[t.name]["visible"] else ""),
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
        matched = bool(_recipient_matches(person, row))
        date = dates[design["id"]]
        source = details._issue_source(row, school)
        result.append({
            "id": row.name, "template": design["id"], "issued_at": str(row.issued_at),
            "created_at": str(details._created(row, school))[:19], "issue_source": source,
            "issued_by": actors.get(row.issued_by, "") if source == "manual" else "",
            "contact_url": details._contact_url(row) if matched and contact_access else "",
            "printed_date": _printed_date(date, row.issued_at, row.date_override) if date["visible"] else "",
            "title": _learner_title(design["id"], design["title"]),
            "number": _certificate_number(numbering[design["id"]], row.issued_at, row.name, row.certificate_number),
            "number_override": row.certificate_number or "",
            "modified": str(row.modified),
            "recipient": _registry_name(person) if matched else "",
            "contact_id": row.source_contact_id, "available": matched,
            # Keep a manually entered name private to the individual issue editor.
            **{"has_" + field: bool((row.get(field) or "").strip()) for field in school.override_fields},
        })
    return {"mode": "staff", "templates": list(designs.values()), "issues": result,
            "can_manage": _can_manage_registry(), "server_time": frappe.utils.now_datetime().strftime("%Y-%m-%d %H:%M:%S")}


@frappe.whitelist(methods=["GET"])
def my_middle_name():
    school = _private()
    person = _user()
    _require(person and person.enabled and person.custom_avo_account in (None, "", school.account))
    return person.middle_name or ""


@frappe.whitelist(methods=["GET"])
def my_issues(profile: str):
    _private()
    user = _user()
    if not _matches(user, profile) or not user.enabled:
        return []
    return _personal_issues(user)


def _personal_issues(user):
    school = current_config()
    options = {"member": frappe.session.user}
    if _matches(user, user.custom_avo_contact_id):
        options["source_contact_id"] = user.custom_avo_contact_id
    rows = frappe.get_all(
        school.issue, or_filters=options,
        fields=["name", "source_contact_id", "member", "contact", "certificate_template", "issued_at"],
        order_by="issued_at desc, name desc", limit_page_length=0,
    )
    rows = [r for r in rows if _owns(r, user)]
    if not rows:
        return []
    titles = dict(frappe.get_all(
        school.template, filters={"name": ["in", list({r.certificate_template for r in rows})]},
        fields=["name", "title"], as_list=True, limit_page_length=0,
    ))
    return [{"id": r.name, "title": _learner_title(r.certificate_template, titles[r.certificate_template]),
             "issued_at": str(r.issued_at)} for r in rows]


def _text(person, pattern):
    parts = {key: " ".join(str(person.get(key) or "").split()) for key in NAME_FIELDS}
    parts["name"] = parts["first_name"]
    # Do not evaluate expressions or interpolate nested user data.
    result = re.sub(r"\{(name|first_name|last_name|middle_name)\}", lambda m: parts[m[1]], pattern)
    return " ".join(result.split())


def _printed_name(block, person, override):
    if override and override.strip():
        return "\n".join(line.strip() for line in override.replace("\\n", "\n").splitlines() if line.strip())
    if block.get("decline") is True:
        # The production overlay bundles the inflector. A source checkout
        # can load it separately. Only pass the three name fields.
        inflect = globals().get("inflect_person")
        if inflect is None:
            from lms.lms.iomp_inflect import inflect_person as inflect
        person = inflect({key: person.get(key) or "" for key in NAME_FIELDS})
    # AVO stores a literal backslash + n. Only the pattern can introduce a
    # line break. Missing surname or patronymic must not leave a blank row.
    pattern = block.get("pattern", "{last_name} {name} {middle_name}")
    lines = (_text(person, part) for part in pattern.replace("\\n", "\n").split("\n"))
    return "\n".join(filter(None, lines))


def _printed_date(block, issued_at, override):
    if override and override.strip():
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", override.strip()):
            return datetime.strptime(override.strip(), "%Y-%m-%d").strftime(block["format"])
        return override.strip()
    return datetime.fromisoformat(str(issued_at)).strftime(block["format"])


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
    # Fit each line independently. A long surname must not shrink a short
    # given name. Centre the combined ink bounds, including the space between.
    lines = []
    gap = size * (0.22 if block.get("height_limit") else 0.55 if "\n" in text else 0.28)
    for line in text.split("\n"):
        ctx.set_font_size(size)
        x, y, width, height, _, _ = ctx.text_extents(line)
        factor = min(1, block["max_width"] * scale / max(width, 1), size / max(height, 1))
        if factor < 1:
            ctx.set_font_size(size * factor)
            x, y, width, height, _, _ = ctx.text_extents(line)
        lines.append((line, size * factor, x, y, width, height))
    total = sum(line[-1] for line in lines) + gap * (len(lines) - 1)
    if block.get("height_limit") and total > block["height_limit"]:
        shrink = block["height_limit"] / total
        lines = [(line, fs * shrink, x * shrink, y * shrink, width * shrink, height * shrink)
                 for line, fs, x, y, width, height in lines]
        total *= shrink
        gap *= shrink
    top = block["y"] * scale - total / 2
    for line, font_size, x, y, width, height in lines:
        ctx.set_font_size(font_size)
        ctx.move_to(block["x"] * scale - x - width * align, top - y)
        ctx.show_text(line)
        top += height + gap


def render(template, person, issued_at, number, *, serial_id=None, name_override=None, date_override=None,
           output_format="pdf"):
    """Only the blank artwork is persisted. The output buffer belongs to this call."""
    import cairocffi as cairo
    from PIL import Image

    _require(output_format in CONTENT_TYPES)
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
    data = io.BytesIO()
    if output_format == "png":
        # Write onto the decoded artwork at native resolution. Use unhinted
        # text metrics as on a PDF surface, including for narrow name boxes.
        ctx = cairo.Context(surface)
        options = cairo.FontOptions()
        options.set_hint_metrics(cairo.HINT_METRICS_OFF)
        options.set_hint_style(cairo.HINT_STYLE_NONE)
        ctx.set_font_options(options)
    else:
        # A CMYK JPEG must use the converted RGB buffer, never the original stream.
        if passthrough:
            surface.set_mime_data("image/jpeg", raw)
        points = (w * 0.75, h * 0.75)
        if getattr(frappe.local, "site", None) == IOMP_SITE:
            points = {(1057, 750): (507.36, 360.0), (1000, 1415): (595.2756, 841.8898)}.get((w, h), points)
        page = cairo.PDFSurface(data, *points)
        ctx = cairo.Context(page)
        ctx.scale(points[0] / w, points[1] / h)
        ctx.set_source_surface(surface, 0, 0)
        ctx.paint()
    name, date, serial = [json.loads(template[key]) for key in BLOCKS]
    scale = w / float(template["design_width"])

    def place(block, text):
        # The bundled serif is wider than Times New Roman. Match the measured
        # IOMP advance widths while keeping the cap height and the anchor.
        if getattr(frappe.local, "site", None) == IOMP_SITE and block["font"] == "timesbd":
            xscale = 0.84 if block is name else 0.81
            ctx.save()
            ctx.scale(xscale, 1)
            adjusted = dict(block, x=block["x"] / xscale, max_width=block["max_width"] / xscale)
            _draw(ctx, adjusted, text, scale)
            ctx.restore()
        else:
            _draw(ctx, block, text, scale)

    if name["visible"]:
        text = _printed_name(name, person, name_override)
        if name_override and "\n" in text and getattr(frappe.local, "site", None) == SITE:
            name = _details()._multiline_box(name, template["artwork_sha256"], scale)
        place(name, text)
    if date["visible"]:
        place(date, _printed_date(date, issued_at, date_override))
    if serial["visible"]:
        value = _certificate_number(serial, issued_at, serial_id, number)
        place(serial, value if number else (serial.get("prefix", "") + value if value else ""))
    if output_format == "png":
        surface.write_to_png(data)
    else:
        ctx.show_page()
        page.finish()
    return data.getvalue()


def _template(key):
    return frappe.db.get_value(current_config().template, key,
                               [*BLOCKS, "design_width", "artwork", "artwork_sha256"], as_dict=True)


def _respond(data, filename, download, output_format="pdf"):
    _require(download in ("0", "1"))
    frappe.local.response.update({
        "type": "download", "content_type": CONTENT_TYPES[output_format],
        "display_content_as": "attachment" if download == "1" else "inline",
        "filename": filename + "." + output_format, "filecontent": data,
    })


@frappe.whitelist(methods=["GET"])
def pdf(issue: str, download: str = "0", format: str = "pdf"):
    """Keep existing PDF links valid. Both formats use the same authorization and data."""
    school = _private()
    _require(_valid(issue) and download in ("0", "1") and isinstance(format, str) and format in CONTENT_TYPES)
    row = frappe.db.get_value(school.issue, issue, [
        "member", "contact", "source_contact_id", "certificate_template", "issued_at", "certificate_number",
        *school.override_fields,
    ], as_dict=True)
    _require(row)
    user = _user()
    if not _owns(row, user):
        _require(_can_read_registry())
        kind, link = ("User", row.member) if row.member else ("Contact", row.contact)
        _require(link)
        user = frappe.db.get_value(kind, link, CUSTOMER_FIELDS, as_dict=True)
        _require(_recipient_matches(user, row))
    data = render(_template(row.certificate_template), user, row.issued_at, row.certificate_number,
                  serial_id=issue, output_format=format,
                  **{field: row.get(field) for field in school.override_fields})
    _respond(data, "certificate-" + issue, download, format)


@frappe.whitelist(methods=["GET"])
def preview(template: str):
    _private()
    _require(_valid(template) and _can_read_registry())
    artwork = _template(template)
    _require(artwork)
    person = dict(last_name="Иванов", first_name="Иван", middle_name="Иванович")
    _respond(render(artwork, person, "2001-02-03", None, serial_id="1"), "sample-" + template, "0")
