"""Check unsent password reset mail before enabling outgoing mail."""

import argparse
from datetime import datetime
from email import policy
from email.parser import Parser
from email.utils import parseaddr
from pathlib import Path

REASON = "Reset link expired while outbound email was muted. Do not retry. Request a new link."


def reviewed_resets(rows, expected_count, expiry_seconds):
    if expiry_seconds <= 0 or expected_count <= 0 or len(rows) != expected_count:
        raise ValueError("Queue count or expiry requires review")
    for r in rows:
        if not (
            r["status"] == "Not Sent" and r["age"] > expiry_seconds
            and r["reset"] and r["sender_ok"] and r["redacted_on_send"]
            and r["recipients"] == r["pending"] == 1 and not r["scheduled"] and not r["linked"]
        ):
            raise ValueError("Unexpected mail in the queue. No changes made.")
    return [r["name"] for r in rows]


def sender_scope(accounts, before_setup):
    if before_setup:
        if accounts:
            raise RuntimeError("An outgoing account is already active")
        return "", "notifications@example.com"
    if len(accounts) != 1 or not accounts[0].default_outgoing or accounts[0].awaiting_password:
        raise RuntimeError("Review the default sender")
    return accounts[0].name, accounts[0].email_id


def verify_placeholder(message, site, school):
    mail = Parser(policy=policy.default).parsestr(message)
    if (not school or str(mail["Subject"]) != "Восстановление пароля — " + school
            or parseaddr(str(mail["From"]))[1] != "notifications@example.com"):
        raise ValueError("Unexpected reset headers")
    for kind in ("html", "plain"):
        body = mail.get_body(preferencelist=(kind,))
        if not body or "https://" + site + "/update-password?key=" not in body.get_content():
            raise ValueError("Unexpected reset body")


def hold(site, created, apply, before_setup=False):
    import frappe
    from frappe.utils import now_datetime

    if not site or Path(site).name != site or site in (".", "..") or not (Path(site) / "site_config.json").is_file():
        raise ValueError("Unknown site")
    frappe.init(site=site, sites_path=".")
    frappe.connect()
    try:
        if frappe.conf.mute_emails != 1 or frappe.conf.host_name != "https://" + site:
            raise RuntimeError("Expected a muted site with a canonical HTTPS URL")
        accounts = frappe.get_all("Email Account", filters={"enable_outgoing": 1}, fields=[
            "name", "email_id", "default_outgoing", "awaiting_password"
        ])
        account, sender = sender_scope(accounts, before_setup)
        if before_setup:
            staged = frappe.get_all("Email Account", fields=["name", "enable_incoming", "default_outgoing"])
            if (len(staged) != 1 or staged[0].enable_incoming or staged[0].default_outgoing
                    or frappe.conf.mail_server):
                raise RuntimeError("Expected a single inactive outgoing profile")
        expiry = int(frappe.get_system_settings("reset_password_link_expiry_duration") or 0)
        rows = frappe.db.sql("""
            SELECT q.name, q.creation, q.status, q.redact_message_after_send AS redacted_on_send,
                   TIMESTAMPDIFF(SECOND, q.creation, %s) AS age,
                   LOCATE(%s, q.message) > 0 AS `reset`,
                   (COALESCE(q.email_account, '') = %s
                    AND (q.sender = %s OR RIGHT(q.sender, CHAR_LENGTH(%s)) = %s)) AS sender_ok,
                   (q.send_after IS NOT NULL) AS scheduled,
                   (q.communication IS NOT NULL OR q.reference_doctype IS NOT NULL) AS linked,
                   (SELECT COUNT(*) FROM `tabEmail Queue Recipient` r WHERE r.parent=q.name) AS recipients,
                   (SELECT COUNT(*) FROM `tabEmail Queue Recipient` r
                    WHERE r.parent=q.name AND r.status='Not Sent') AS pending
              FROM `tabEmail Queue` q
             WHERE q.status NOT IN ('Sent', 'Error') FOR UPDATE
        """, (now_datetime(), site + "/update-password?key", account, sender,
              "<" + sender + ">", "<" + sender + ">"), as_dict=True)
        if sorted(row.creation for row in rows) != sorted(created):
            raise ValueError("Queue differs from the reviewed timestamps")
        names = reviewed_resets(rows, len(created), expiry)
        if before_setup:
            for name in names:
                verify_placeholder(frappe.db.get_value("Email Queue", name, "message"), site, staged[0].name)
        if apply:
            for name in names:
                frappe.db.set_value("Email Queue", name, {"status": "Error", "error": REASON})
            if frappe.db.count("Email Queue", {"status": ["in", ["Sending", "Not Sent", "Partially Sent"]]}):
                raise RuntimeError("Queue changed during update")
            frappe.db.commit()
        print("Held" if apply else "Would hold", len(names), "expired reset emails")
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("site")
    parser.add_argument("--created", action="append", type=datetime.fromisoformat, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--before-setup", action="store_true",
                        help="Only for expired Russian resets from the placeholder before the first sender")
    args = parser.parse_args()
    hold(args.site, args.created, args.apply, args.before_setup)
