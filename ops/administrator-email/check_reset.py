"""Run the password_reset template in an isolated bench process without sending."""

import argparse
from email import policy
from email.parser import Parser
from email.utils import parseaddr
from pathlib import Path
from unittest.mock import patch


def check(site):
    import frappe
    from frappe.utils import get_url

    if not site or site in (".", "..") or Path(site).name != site or not (Path(site) / "site_config.json").is_file():
        raise ValueError("Expected one site directory")
    frappe.init(site=site, sites_path=".")
    frappe.connect()
    try:
        from frappe.email.doctype.email_account.email_account import EmailAccount
        from frappe.email.doctype.email_queue.email_queue import EmailQueue

        frappe.set_user("Guest")
        default = EmailAccount.find_default_outgoing()
        if not default or not default.enable_outgoing or not default.default_outgoing:
            raise RuntimeError("No active default outgoing account")
        address = "only-in-memory@example.org"
        url = get_url("/update-password?key=in-memory-test", allow_header_override=False)
        result = []

        def build(doc_data, ignore_permissions=False):
            data = doc_data.copy()
            recipients = data.pop("recipients")
            queue = frappe.new_doc("Email Queue")
            queue.update(data)
            queue.set_recipients(recipients)
            return queue

        def inspect_delivery(queue):
            msg = Parser(policy=policy.default).parsestr(queue.message)
            body = "\n".join(part.get_content() for part in msg.walk()
                             if part.get_content_type() in ("text/plain", "text/html"))
            result.append({
                "can_send": queue.can_send_now(),
                "sender": parseaddr(str(msg["From"]))[1] == default.email_id,
                "recipient": queue.to == [address] and len(queue.recipients) == 1,
                "canonical_link": url.startswith("https://" + site + "/update-password?key=") and url in body,
                "redaction": bool(queue.redact_message_after_send),
            })

        user = frappe.get_doc(dict(doctype="User", name=address, email=address, first_name="Test", enabled=1))
        # The deployed Frappe schedules immediate mail in after_commit. Use
        # its real eligibility check but neither insert nor submit the mail.
        with patch.object(EmailQueue, "new", side_effect=build), patch.object(EmailQueue, "send", inspect_delivery):
            user.password_reset_mail(url)
            frappe.db.after_commit.run()
        print("Simulated password reset", result)
        if len(result) != 1 or not all(result[0].values()):
            raise SystemExit(1)
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("site")
    check(parser.parse_args().site)
