"""Read-only checks for the Frappe 16.53.0 deployment with the SMTP TLS backport.

Run in the sites directory with the bench Python. No login or mail submission.
"""

import argparse
import json
import smtplib
import ssl
from pathlib import Path


def check(site, server, *, tls_only=False):
    if not site or Path(site).name != site or site in (".", ".."):
        raise ValueError("Use a single site name")
    if not (Path(site) / "site_config.json").is_file():
        raise ValueError("Unknown site")

    import frappe

    frappe.init(site=site, sites_path=".")
    try:
        from frappe.email.smtp import _smtp_tls_options

        ctx = _smtp_tls_options().get("context")
        verified = bool(ctx and ctx.check_hostname and ctx.verify_mode == ssl.CERT_REQUIRED)
        report = {"verified_tls": verified, "muted": bool(frappe.conf.mute_emails)}
        if tls_only:
            return report

        frappe.connect()
        try:
            email = frappe.db.get_value("User", "Administrator", "email") or ""
            report.update(
                admin_address_set=bool(email and not email.lower().endswith("@example.com")),
                queue_suspended=bool(frappe.utils.cint(frappe.db.get_default("suspend_email_queue"))),
                queue_counts=dict(frappe.db.sql("select status, count(*) from `tabEmail Queue` group by status")),
                outgoing=frappe.db.count("Email Account", {"enable_outgoing": 1}),
                outgoing_defaults=frappe.db.count("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}),
            )
        finally:
            frappe.db.rollback()
        if server:
            if not verified:
                raise RuntimeError("Enable SMTP certificate and hostname verification first")
            with smtplib.SMTP_SSL(server, 465, timeout=10, context=ctx) as smtp:
                if smtp.ehlo()[0] != 250:
                    raise RuntimeError("SMTP greeting failed")
                report["protocol"] = smtp.sock.version()
                report["mechanisms"] = smtp.esmtp_features.get("auth", "").split()
        return report
    finally:
        frappe.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("site")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--server", choices=["smtp.yandex.ru", "mail.hosting.reg.ru"])
    mode.add_argument("--tls-only", action="store_true")
    args = parser.parse_args()
    result = check(args.site, args.server, tls_only=args.tls_only)
    print(json.dumps(result, sort_keys=True))
    if not result["verified_tls"]:
        raise SystemExit(1)
