"""Convert an MV export (visible editor settings and issue table) to stdin JSON."""
import base64
import hashlib
import json
from pathlib import Path
import re
import sys
from datetime import datetime

from PIL import Image


def require(value, message):
    if not value:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def block(layout, key, font, size, color, align, width, bound, **other):
    require(font in ("timesbd", "arial") and re.fullmatch("[0-9a-fA-F]{6}", color), "Unsupported font/color")
    x, y, w, h = layout[key]
    anchor = x + w * {"left": 0, "center": 0.5, "right": 1}[align]
    require(0 < anchor < width and 0 < int(size) < 120, "Invalid block")
    return encode(dict(visible=True, x=round(anchor, 3), y=round(y + h/2, 3),
                       font=font, size=int(size), align=align, color=color, max_width=bound, **other))


def prepare_template(key, data):
    f = data["f"]
    width, height, w, h = data["dims"]
    layout = {name: box for name, *box in data["layout"]}
    require(not f["changeNameForm"], "Declension requires a separate renderer")
    require(f["nameTemplate"] == "{last_name} {name} {middle_name}", "Review new format")
    require(key.isdigit() and width > 0 and height > 0, "Invalid canvas")
    require(all(0 <= box[1] < height for box in layout.values()), "Block outside template")
    path = Path(data["path"])
    with Image.open(path) as im:
        require(im.size == (w, h) and im.format == "JPEG", "Mismatched image")
        im.verify()
    raw = path.read_bytes()
    # The printed underline and the printable interior differ across designs.
    # Bound the centred name by the safe width of this artwork.
    limit = 0.62 if key == "39" else 0.72
    name = block(layout, "certUserName", f["nameFontFace"], f["nameFontSize"],
                 f["nameFontColor"], f["nameTextAlign"], width, round(width*limit, 2),
                 pattern=f["nameTemplate"])
    date = number = encode({"visible": False})
    if f["useCertDate"]:
        date = block(layout, "certDate", f["certDateFontFace"], f["certDateFontSize"],
                     f["certDateFontColor"], "left", width, width*0.16, format="%d.%m.%Y")
    if f["useCertNumber"]:
        number = block(layout, "certNumber", f["certNumberFontFace"], f["certNumberFontSize"],
                       f["certNumberFontColor"], f.get("certNumberTextAlign", "left"),
                       width, width*0.25, prefix=f.get("certNumberPrefix", ""))
    return dict(title=f["certificate"], design_width=round(width, 3),
                name_block=name, date_block=date, number_block=number,
                artwork_sha256=hashlib.sha256(raw).hexdigest(),
                artwork=base64.b64encode(raw).decode("ascii"))


def pack(source):
    templates = {k: prepare_template(k, v) for k, v in source["meta"].items()}
    issues = {}
    for key, contact, template, stamp, *number in source["records"]:
        date = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
        require(str(date) == stamp and key > 0 and contact > 0 and str(key) not in issues, "Bad issue")
        layout = templates[str(template)]
        require(len(number) <= 1 and (not json.loads(layout["number_block"])["visible"]
                                    or number and number[0]), "Missing printed number")
        issues[str(key)] = dict(certificate_template=str(template), source_contact_id=str(contact),
                                issued_at=stamp, certificate_number=str(number[0]) if number else "")
    require(len(templates) == 29 and len(issues) == 175, "Review source counts before new migration")
    return {"templates": templates, "issues": issues}


if __name__ == "__main__":
    sys.stdout.buffer.write(encode(pack(json.loads(Path(sys.argv[1]).read_text("utf-8")))).encode())
