"""Register the versioned desktop script, preserving other app_include_js entries."""
import argparse
import hashlib
from pathlib import Path
import re


def run(site, label, initials, color, mode, url):
    import frappe
    from frappe.installer import update_site_config

    if site in ("", ".", "..") or Path(site).name != site or not (Path(site) / "site_config.json").is_file():
        raise ValueError("Expected a site directory")
    if mode not in ("enable", "verify", "disable"):
        raise ValueError("Unknown mode")
    match = re.fullmatch(r"/assets/lms/frontend/assets/school-desk-([0-9a-f]{16})\.js", url)
    if not match:
        raise ValueError("Unexpected file")
    if mode != "disable":
        data = Path("../apps/lms/lms/public/frontend/assets", Path(url).name).read_bytes()
        if hashlib.sha256(data).hexdigest()[:16] != match[1]:
            raise ValueError("Unexpected asset content")
    frappe.init(site=site, sites_path=".")
    frappe.connect()
    try:
        current = frappe.conf.get("app_include_js", [])
        if not isinstance(current, list):
            raise RuntimeError("Review app_include_js")
        if any("school-desk-" in u and u != url for u in current):
            raise RuntimeError("Another script is active")
        if mode == "enable" and url not in current:
            update_site_config("app_include_js", [*current, url])
        if mode == "disable" and url in current:
            update_site_config("app_include_js", [u for u in current if u != url] or "None")
        if mode == "verify" and current.count(url) != 1:
            raise RuntimeError("Missing desk asset")
        if mode != "verify":
            frappe.get_doc("Website Settings").clear_cache()
        print(site, mode, "OK")
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("site")
    parser.add_argument("mode", choices=["enable", "verify", "disable"])
    parser.add_argument("url")
    args = parser.parse_args()
    run(args.site, None, None, None, args.mode, args.url)
