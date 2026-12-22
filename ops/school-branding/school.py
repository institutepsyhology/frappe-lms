"""Site-local school identity for Frappe 16.53 and LMS 2.64, run from sites/."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import re


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def icon_png(initials, color, size):
    from PIL import Image, ImageDraw, ImageFont
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    im = Image.new("RGB", (1024, 1024), color)
    draw = ImageDraw.Draw(im)
    face = ImageFont.truetype(font, 400)
    width = draw.textlength(initials, font=face)
    face = ImageFont.truetype(font, min(400, int(400 * 730 / width)))
    x, y, right, bottom = draw.textbbox((0, 0), initials, font=face)
    draw.text(((1024 - right - x) / 2, (1024 - bottom - y) / 2), initials, fill="white", font=face)
    dest = io.BytesIO()
    im.resize((size, size), Image.Resampling.LANCZOS).save(dest, format="PNG", optimize=True)
    return dest.getvalue()


def store_public(filename, data, field=None):
    import frappe
    from frappe.utils.file_manager import get_content_hash
    url = "/files/" + filename
    path = Path(frappe.get_site_path("public", "files", filename))
    doc = frappe.get_doc(dict(doctype="File", file_name=filename, is_private=0,
                              attached_to_doctype="Website Settings",
                              attached_to_name="Website Settings", attached_to_field=field))
    if path.exists():
        require(not path.is_symlink() and path.read_bytes() == data, "File mismatch: " + filename)
        if frappe.db.exists("File", {"file_url": url, "is_private": 0}):
            return url
        # Recover a verified public blob after an interrupted file registration.
        doc.update(dict(file_url=url, file_size=len(data), content_hash=get_content_hash(data)))
        doc.flags.copy_from_existing_file = True
    else:
        doc.content = data
    doc.insert()
    require(doc.file_url == url and path.is_file() and path.read_bytes() == data, "Unexpected public asset")
    return url


def change_identity(label, initials, color, mode):
    import frappe
    from lms.lms.api import get_lms_route

    system = {"app_name": label, "disable_standard_email_footer": 1}
    mark = hashlib.sha256((label + initials + color).encode()).hexdigest()[:10]
    prefix = "school-" + mark
    icon = "/files/" + prefix + "-192.png"
    large = "/files/" + prefix + "-512.png"
    route = get_lms_route()
    manifest = dict(id=route, name=label, short_name=initials, description="Личный кабинет",
                    start_url=route, scope=route, display="standalone", orientation="portrait",
                    theme_color=color, background_color="#ffffff", lang="ru", icons=[
                        dict(src=icon, sizes="192x192", type="image/png", purpose="any"),
                        dict(src=large, sizes="512x512", type="image/png", purpose="any maskable")])
    settings = {
        "System Settings": system,
        "Website Settings": dict(app_name=label, brand_html=label, banner_image=icon, favicon=icon,
                                 splash_image=icon, footer_powered=label),
        "Navbar Settings": dict(app_logo=icon),
    }
    before = {}
    for dt, values in settings.items():
        before[dt] = {}
        for field, new in values.items():
            old = frappe.db.get_single_value(dt, field, cache=False, for_update=(mode == "apply"))
            allowed = [None, "", new]
            if field == "app_name":
                allowed.append("Frappe")
            if field == "disable_standard_email_footer":
                allowed.append(0)
            require(old in allowed, "Custom setting, review " + dt + "." + field)
            before[dt][field] = old
    require(not frappe.get_website_settings("app_logo"), "Review existing global email logo")
    nav = frappe.get_doc("Navbar Settings")
    items = [row for row in nav.help_dropdown if row.item_label in ("About", "Frappe Support") and row.is_standard]
    workspace = frappe.db.get_value("Workspace", "Learning", "content", for_update=(mode == "apply"))
    blocks = json.loads(workspace or "[]")
    edits = {}
    for block in blocks:
        data = block.get("data", {})
        text = data.get("text", "")
        if block.get("type") == "paragraph" and re.fullmatch(
                r'<a href="https://docs\.frappe\.io/learning" rel="noopener noreferrer">Documentation</a>', text):
            edits[block["id"]] = text
            data["text"] = '<a href="' + route + '">Личный кабинет</a>'
    images = {size: icon_png(initials, color, size) for size in (192, 512)}
    print(frappe.local.site, mode, "icon:", icon, "menu:", len(items), "workspace:", len(edits), "route:", route)
    if mode == "check":
        return
    backup = Path(frappe.get_site_path("private", "backups", prefix + "-settings.json"))
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        with backup.open("x", encoding="utf-8") as handle:
            backup.chmod(0o600)
            json.dump(dict(settings=before, menu={r.item_label: r.hidden for r in items},
                           workspace=edits, defaults={k: frappe.db.get_default(k) for k in system}),
                      handle, ensure_ascii=False, indent=2)
    for size, data in images.items():
        store_public(prefix + f"-{size}.png", data, "banner_image" if size == 192 else None)
    store_public(prefix + ".json", json.dumps(manifest, ensure_ascii=False).encode())
    for dt, values in settings.items():
        if before[dt] != values:
            frappe.db.set_single_value(dt, values)
    for key, value in system.items():
        if str(frappe.db.get_default(key)) != str(value):
            frappe.db.set_default(key, value)
    for row in items:
        if not row.hidden:
            frappe.db.set_value(row.doctype, row.name, "hidden", 1)
    if edits:
        frappe.db.set_value("Workspace", "Learning", "content", json.dumps(blocks, ensure_ascii=False))
    frappe.clear_document_cache("Navbar Settings", "Navbar Settings")
    frappe.db.commit()
    frappe.get_doc("Website Settings").clear_cache()
    print(frappe.local.site, "saved")


def run(site, label, initials, color, mode):
    import frappe
    require(mode in ("check", "apply"), "Invalid mode")
    require(site not in ("", ".", "..") and Path(site).name == site and (Path(site) / "site_config.json").is_file(),
            "Expected site directory")
    require(re.fullmatch(r"[\w –-]{1,64}", label) and re.fullmatch(r"[\w]{1,5}", initials) and
            re.fullmatch(r"#[0-9a-fA-F]{6}", color), "Invalid identity")
    frappe.init(site=site, sites_path=".")
    frappe.connect()
    try:
        change_identity(label, initials, color, mode)
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for option in ("site", "school", "initials", "color"):
        parser.add_argument(option)
    parser.add_argument("mode", choices=["check", "apply"])
    args = parser.parse_args()
    run(args.site, args.school, args.initials, args.color, args.mode)
