"""Convert the private IOMP editor export and text observations to a bench input.

Never include a signed AVO URL, PDF or authentication data in the result.
"""
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import base64
import hashlib
import json
import re
import sys

from PIL import Image
from prepare import encode, require

FORM_FIELDS = ("name_override", "date_override", "number_override")
FULL = "{last_name} {name} {middle_name}"
PATTERNS = {FULL, "{last_name} {name}", FULL.replace(" ", r"\n", 1)}
# On these designs the visible editor had not finished horizontal positioning.
# Absolute centres, measured on issued documents (editor pixels).
PRINT_X = {"57": (196.08, 72.02, 68.91), "66": (183.57, 63.00, 69.89)}


def clean(value):
    return " ".join(value.split())


def template(tid, source, path):
    f = source["f"]
    width, height, w, h = source["dims"]
    require(tid.isdecimal() and round(width, 1) == 648.4 and abs(height - width * h / w) < 1, "Invalid canvas")
    require(f["nameTemplate"] in PATTERNS and f["nameTextAlign"] == "center", "Check name pattern")
    with Image.open(path) as image:
        require(image.size == (w, h) and image.format == "JPEG", "Wrong blank")
        image.verify()
    raw = path.read_bytes()
    result = dict(title=f["certificate"].strip(), design_width=round(width, 3),
                  artwork_sha256=hashlib.sha256(raw).hexdigest(), artwork=base64.b64encode(raw).decode("ascii"))
    layout = {key: rect for key, *rect in source["layout"]}
    for i, (field, key, prefix, visible) in enumerate((
        ("name_block", "certUserName", "name", True),
        ("date_block", "certDate", "certDate", f["useCertDate"]),
        ("number_block", "certNumber", "certNumber", f["useCertNumber"]),
    )):
        if not visible:
            result[field] = encode({"visible": False})
            continue
        left, top, bw, bh = layout[key]
        size = int(f[prefix + "FontSize"])
        font, color = f[prefix + "FontFace"], f[prefix + "FontColor"]
        require(font in ("arial", "timesbd") and re.fullmatch("[a-fA-F0-9]{6}", color), "Unexpected font")
        require(bw > 0 and bh > 0 and 0 < left < width and 0 < top < height, "Bad editor rect")
        # The renderer centres the ink. TCPDF centred the text advance.
        x = left + bw / 2 - (0.7, 1.0, 1.22)[i]
        if tid in PRINT_X:
            x = PRINT_X[tid][i]
        y = top + bh / 2
        if i == 0:
            y += 1.5
            # Stay inside the divider. Never shift a whole template based on
            # one unusually long name that happened to wrap in AVO.
            limit = 2 * min(x - 12, (width - 12 if tid == "7" else 401) - x)
            settings = dict(pattern=f["nameTemplate"], decline=f["changeNameForm"])
        elif i == 1:
            y -= .2
            limit = min(105, 2 * (x - 4))
            settings = dict(format="%d.%m.%Y")
        else:
            y -= .2
            limit = min(134, 2 * (x - 4))
            pattern = f["certNumberTemplate"]
            require(pattern in ("№ {0000}-{year}", "{0000}-{year}"), "Check numbering")
            settings = dict(pattern=pattern, prefix="")
        require(0 < limit <= width and 0 < y < height, "Out-of-bounds text")
        result[field] = encode(dict(visible=True, x=round(x, 3), y=round(y, 3),
                                    max_width=round(limit, 2), font=font, color=color,
                                    size=size, align="center", **settings))
    return result


def pack(source, art, partial=False):
    templates = {key: template(key, value, art / (key + ".jpg")) for key, value in source["meta"].items()}
    lookup = defaultdict(list)
    for key, item in templates.items():
        lookup[clean(item["title"])].append(key)
    issues = {}
    forms, printed = source["forms"], source["printed"]
    for serial, contact, title, stamp in source["rows"]:
        key = str(serial)
        form = forms.get(key)
        candidates = lookup[clean(title)]
        require(candidates and (form or len(candidates) == 1), "Check template ID for issue " + key)
        tid = form["id_certificate"] if form else candidates[0]
        require(tid in candidates, "Template mismatch " + key)
        require(serial > 0 and contact > 0 and key not in issues, "Duplicate or invalid issue")
        require(str(datetime.fromisoformat(stamp)) == stamp, "Invalid timestamp")
        if key not in printed and not form:
            require(partial, "Missing both print and form " + key)
            continue
        if key in printed:
            name, date, number = printed[key]
            layout = templates[tid]
            require(bool(date) == json.loads(layout["date_block"])["visible"]
                    and bool(number) == json.loads(layout["number_block"])["visible"], "Check print fields " + key)
        issues[key] = dict(certificate_template=tid, source_contact_id=str(contact), issued_at=stamp,
                           observed=printed.get(key),
                           overrides={k: form[k] for k in FORM_FIELDS} if form else None)
    if not partial:
        require(len(templates) == 80 and len(issues) == 6594 and max(map(int, issues)) == 6742,
                "Unexpected ledger size")
        require(len(set(r["source_contact_id"] for r in issues.values())) == 4617, "Unexpected contact count")
        require(printed.keys() | forms.keys() == issues.keys(), "Stale observations")
        require(all(k in forms for k, row in issues.items()
                    if json.loads(templates[row["certificate_template"]]["name_block"])["decline"]),
                "Review all declined name forms")
        require(len(Counter(r["certificate_template"] for r in issues.values())) == 55, "Check used templates")
    return dict(templates=templates, issues=issues, contacts=source["contacts"])


if __name__ == "__main__":
    source = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    sys.stdout.buffer.write(encode(pack(source, Path(sys.argv[2]))).encode("utf-8"))
