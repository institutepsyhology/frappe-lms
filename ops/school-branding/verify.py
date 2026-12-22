"""Checks run inside a bench process. No mail, real users or reset tokens."""

import argparse
import re
from pathlib import Path

VENDOR = re.compile(
    r"\bFrappe\b|Фраппе|(?:/images/|/assets/lms/frontend/)(?:frappe-|learning\.svg|favicon\.png)"
    r"|(?:frappe(?:cloud|framework)?\.(?:io|com))", re.I
)


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def check_markup(markup, title, label):
    from bs4 import BeautifulSoup
    doc = BeautifulSoup(markup, "html.parser")
    parts = [doc.get_text(" ", strip=True)]
    for el in doc.select("a, img, svg, link[rel~=icon], meta[property^='og:']"):
        parts.extend(el.get(k, "") for k in ("alt", "title", "aria-label", "content"))
        for key in ("href", "src"):
            target = el.get(key, "")
            if not target.startswith(("/api/", "/assets/frappe/dist/")):
                parts.append(target.replace("/assets/frappe/", "/assets/"))
    require(not VENDOR.search(" ".join(parts)), "Vendor branding in " + title)
    if label:
        require(label in markup, "School name missing from " + title)


def run(site, label, initials, color, mode):
    import frappe
    import cssutils
    import logging
    from frappe.core.doctype.navbar_settings.navbar_settings import get_app_logo
    from frappe.email.email_body import get_formatted_html
    from lms.lms.api import get_branding
    require(site == Path(site).name and (Path(site) / "site_config.json").is_file(), "Bad site")
    frappe.init(site=site, sites_path=".")
    frappe.connect()
    try:
        cssutils.log.setLevel(logging.CRITICAL)
        from frappe.utils.jinja import get_email_from_template
        from frappe.website.doctype.website_settings.website_settings import get_website_settings
        require(frappe.get_system_settings("app_name") == frappe.get_website_settings("app_name")
                == label, "App name")
        icon = get_app_logo()
        require(icon.startswith("/files/school-") and get_branding().banner_image["file_url"] == icon,
                "Missing logo")
        for key in ("splash_image", "favicon"):
            require(frappe.get_website_settings(key) == icon, key)
        menu = frappe.get_doc("Navbar Settings").help_dropdown
        require(not any(r.item_label in ("About", "Frappe Support") and not r.hidden for r in menu), "Help menu")
        require(not frappe.get_hooks("default_mail_footer") or
                int(frappe.db.get_default("disable_standard_email_footer")), "Email footer")
        for lang in ("en", "ru"):
            frappe.local.lang = lang
            for variant in ("standard", "auth_email"):
                raw = get_formatted_html(subject="Проверка", message="<p>Личный кабинет</p>",
                                         with_container=True, wrapper=f"templates/emails/{variant}.html")
                require(label in raw and "frappe" not in raw.lower(), "Unexpected email branding in " + variant)
            for template in ("new_user", "login_with_email_link", "verification_code", "lms_invite_request_approved",
                             "published_batch_notification", "published_course_notification"):
                content = get_email_from_template(template, dict(
                    site_url="https://" + site, site_name=label, app_name=label, first_name="Test",
                    user="only-in-memory@example.org", link="https://example.org/preview", minutes=20,
                    code="000000", brand_logo=icon, brand_name=label, title="Course", instructors=[]))[0]
                check_markup(content, template, "" if template == "verification_code" else label)
        ctx = get_website_settings(frappe._dict())
        ctx.update(dict(app_name=label, boot={}, lang="ru", desk_theme="Light", layout_direction="ltr",
                        build_version="preview", app_include_js=frappe.conf.get("app_include_js"),
                        app_include_css=[], app_include_icons=[], sounds=[], dev_server=0, csrf_token=""))
        desk = frappe.render_template("www/desk.html", ctx)
        require("school-desk-" in desk and '<title>' + label + '</title>' in desk
                and icon in desk and "frappe-framework-logo" not in desk, "Desk shell")
        print(site, "name, menu, icons, standard and auth messages OK")
        if mode == "live":
            import requests
            import bs4
            for path in ("/", "/login", "/update-password", "/lms"):
                res = requests.get("https://" + site + path, timeout=12, allow_redirects=False)
                require(res.status_code == 200, "Unexpected status at " + path)
                check_markup(res.text, path, "" if path == "/update-password" else label)
                dom = bs4.BeautifulSoup(res.text, "html.parser")
                require(any(icon in x.get("href", "") for x in dom.select("link[rel~=icon]")), "Favicon " + path)
                if path in ("/login", "/update-password"):
                    require(any(icon in x.get("src", "") for x in dom.select("img")), "Login logo " + path)
                if path == "/login":
                    require("Вход в личный кабинет" in dom.get_text() and "Забыли пароль?" in dom.get_text(),
                            "Russian login labels")
                if path == "/lms":
                    require("school-index-" in res.text and "apple-splash-" not in res.text, "LMS shell")
                    manifest = dom.select_one('link[rel="manifest"]')["href"]
                    require(manifest == icon.replace("-192.png", ".json"), "Manifest path")
                    info = requests.get("https://" + site + manifest, timeout=10).json()
                    require(info["name"] == label and info["icons"][0]["src"] == icon, "Manifest branding")
                    for entry in info["icons"]:
                        require(entry["src"].startswith("/files/school-"), "Unexpected icon path")
                        data = requests.get("https://" + site + entry["src"], timeout=10)
                        require(data.status_code == 200 and data.content.startswith(b"\x89PNG"), "Icon file")
            print(site, "public pages OK")
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("site")
    parser.add_argument("label")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    run(args.site, args.label, None, None, "live" if args.live else "check")
