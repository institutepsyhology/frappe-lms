"""Run from bench/sites in a separate process. Check both sites without saving outputs."""

import base64
from collections import Counter
from io import BytesIO
import json
import os
from unittest.mock import patch

import frappe
from frappe.utils.response import build_response
from PIL import Image, ImageChops
from werkzeug.wrappers import Request

if "cert" not in globals():
    from lms.lms import mv_certificates as cert


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def verify_designs(school):
    designs = frappe.get_all(school.template, fields=["name", "artwork", "artwork_sha256",
                             "design_width", *cert.BLOCKS], limit_page_length=0)
    check(designs, "No templates")
    person = dict(first_name="Анна", last_name="Примерова", middle_name="Ивановна")
    counts = Counter()
    for design in designs:
        calls = []
        original = cert._draw

        def trace(ctx, block, text, scale):
            calls.append((block, text, scale))
            original(ctx, block, text, scale)

        with patch.object(cert, "_draw", side_effect=trace):
            args = (design, person, "2020-02-29 11:23:45", None)
            pdf = cert.render(*args, serial_id="1234")
            printed = calls[:]
            calls.clear()
            png = cert.render(*args, serial_id="1234", output_format="png")
        check(pdf.startswith(b"%PDF-") and calls == printed, "Different print fields or positions")
        check(len(calls) == sum(json.loads(design[key])["visible"] for key in cert.BLOCKS),
              "Unexpected visible fields")
        with Image.open(BytesIO(base64.b64decode(design.artwork))) as blank, Image.open(BytesIO(png)) as image:
            check(image.format == "PNG" and image.mode == "RGB" and image.size == blank.size, "Wrong image")
            diff = ImageChops.difference(image, blank.convert("RGB"))
            check(bool(diff.getbbox()) == bool(printed), "Missing or unexpected PNG text")
        counts["templates"] += 1
        counts["visible_fields"] += len(printed)
    print(school.account, dict(counts), flush=True)


def download(key, *, fmt=None, mode="1", denied=False):
    params = {"issue": key, "download": mode}
    if fmt is not None:
        params["format"] = fmt
    frappe.local.response = frappe._dict()
    frappe.local.response_headers = {}
    frappe.local.form_dict = frappe._dict(params)
    frappe.local.request = Request.from_values(method="GET", query_string=params)
    try:
        if cert.__name__ == "lms.lms.mv_certificates":
            from frappe.handler import execute_cmd
            execute_cmd(cert.__name__ + ".pdf")
        else:
            cert.pdf(**params)
    except frappe.PermissionError:
        check(denied and not frappe.local.response.get("filecontent"), "Unexpected permission result")
        return
    check(not denied, "Unauthorized download")
    response = build_response()
    ext = fmt or "pdf"
    check(response.mimetype == {"png": "image/png", "pdf": "application/pdf"}[ext], "Wrong response type")
    disposition = response.headers["Content-Disposition"]
    check(disposition.startswith("attachment" if mode == "1" else "inline") and
          "certificate-" + key + "." + ext in disposition, "Wrong disposition or filename")
    check("no-store" in frappe.local.response_headers["Cache-Control"], "Unsafe cache policy")
    data = response.get_data()
    if ext == "png":
        with Image.open(BytesIO(data)) as img:
            check(img.format == "PNG", "Wrong format")
            img.verify()
    else:
        check(data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF"), "Bad PDF")
    return data


def snapshot(school, key):
    return (frappe.db.get_value(school.issue, key, ["issued_at", "modified", "certificate_number"]),
            frappe.db.sql("SELECT current FROM tabSeries WHERE name=%s", (school.issue_series,)),
            frappe.db.count("File", {"attached_to_doctype": school.issue}))


def verify_access(school):
    rows = frappe.get_all(school.issue, fields=["name", "member", "certificate_template", *school.override_fields],
                          filters={"member": ["is", "set"]}, limit_page_length=0)
    owner = next(r for r in rows if not r.get("name_override")
                 and frappe.db.get_value("User", r.member, "enabled")
                 and "System Manager" not in frappe.get_roles(r.member)
                 and json.loads(frappe.db.get_value(school.template, r.certificate_template, "name_block"))["visible"])
    foreign = next(r for r in rows if r.member != owner.member)
    before = snapshot(school, owner.name)
    frappe.set_user("Guest")
    download(owner.name, fmt="png", denied=True)
    frappe.set_user(owner.member)
    download(foreign.name, fmt="png", denied=True)
    download(owner.name, fmt="svg", denied=True)
    download(owner.name, mode="0")
    download(owner.name)
    personal = download(owner.name, fmt="png")
    check(personal == download(owner.name, fmt="png", mode="0"), "Inconsistent PNG")
    profile = cert._user()
    with patch.object(cert, "_user", return_value=frappe._dict(dict(profile, first_name="Проверка",
                                                               last_name="Образец", middle_name="Тестович"))):
        check(personal != download(owner.name, fmt="png"), "Ignored current name")
    check(cert._user() == profile, "Profile changed")
    frappe.set_user("Administrator")
    check(personal == download(owner.name, fmt="png"), "Different admin rendering")
    if school.override_fields:
        manual = next(r for r in rows if r.name_override)
        download(manual.name, fmt="png")
    check(before == snapshot(school, owner.name), "Changed issue, sequence or file count")
    print(school.account, "access, headers, profile, date, serial and attachments OK", flush=True)


if __name__ == "__main__":
    os.nice(10)
    for site in (cert.SITE, cert.IOMP_SITE):
        frappe.init(site=site)
        frappe.connect()
        try:
            school = cert.current_config()
            verify_designs(school)
            verify_access(school)
        finally:
            frappe.db.rollback()
            frappe.destroy()
