"""Stage only the address and transport. Never enable or authenticate a mailbox."""

import argparse
import ssl
from email.utils import parseaddr
from pathlib import Path
from unittest.mock import patch

import frappe

SERVERS = {"reg": "mail.hosting.reg.ru", "yandex": "smtp.yandex.ru"}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_headers(account):
    from frappe.email.email_body import EMail

    for sender in ("", "Test <other@example.org>"):
        mail = EMail(sender=sender, recipients=["test@example.org"], subject="Preview", email_account=account)
        mail.validate()
        mail.make()
        headers = mail.msg_root
        require(parseaddr(str(headers["From"]))[1] == account.email_id, "From differs")
        require(not headers.get("X-Original-From") and not headers.get("Reply-To"), "Unexpected header")


def stage(address, label, provider, apply=False):
    from frappe.email.doctype.email_account import email_account
    from frappe.email.smtp import _smtp_tls_options

    ctx = _smtp_tls_options().get("context")
    require(ctx and ctx.check_hostname and ctx.verify_mode == ssl.CERT_REQUIRED, "TLS validation required")
    require(frappe.conf.mute_emails == 1 and not frappe.conf.mail_server, "Check mail configuration")
    require(not frappe.db.count("Email Queue"), "Review pending or historical mail first")
    require(not frappe.db.count("Email Account", {"enable_outgoing": 1}), "Active sender exists")
    require(not frappe.db.count("User Email", {"email_id": address}), "Review existing mailbox links")
    require(address == address.strip().lower() and address.count("@") == 1, "Use a single address")
    require(frappe.utils.validate_email_address(address, True) == address, "Invalid sender")
    require(label.strip() and not any(c in label for c in "\r\n<>@"), "Invalid account name")

    values = dict(
        email_account_name=label, email_id=address, smtp_server=SERVERS[provider], smtp_port="465",
        enable_incoming=0, default_incoming=0, enable_outgoing=0, default_outgoing=0,
        use_ssl_for_outgoing=1, use_tls=0, no_smtp_authentication=0, awaiting_password=0,
        always_use_account_email_id_as_sender=1, always_use_account_name_as_sender_name=1,
        add_x_original_from=0, add_reply_to_header=0, track_email_status=0,
        enable_automatic_linking=0, enable_auto_reply=0, append_emails_to_sent_folder=0,
    )
    account = frappe.get_doc({"doctype": "Email Account", **values})
    account.autoname()
    account.validate()
    check_headers(account)
    print("From checked with default and explicit sender. No SMTP submission.")
    if frappe.db.exists("Email Account", label):
        existing = frappe.get_doc("Email Account", label)
        require(all(str(existing.get(k)) == str(v) for k, v in values.items()), "Existing profile differs")
        check_headers(existing)
        print("Already staged. No change.")
        return
    if frappe.db.exists("Email Account", {"email_id": address}):
        print("Preview only. Preserve the existing account and credentials.")
        return

    # The standard insert also adds a personal inbox to any User with this
    # email. Suppress only that side effect in this one isolated CLI process.
    # All document validation, permission checks and other hooks still run.
    with patch.object(email_account, "setup_user_email_inbox", autospec=True) as link:
        account.insert()
        link.assert_called_once_with(
            email_account=label, awaiting_password=0, email_id=address, enable_outgoing=0, used_oauth=False
        )
    account.reload()
    require(all(str(account.get(k)) == str(v) for k, v in values.items()), "Stored fields differ")
    require(not account.password and not account.connected_app, "Unexpected credentials")
    require(not frappe.db.count("User Email", {"email_account": label}), "Unexpected personal inbox")
    require(not frappe.db.count("Email Queue"), "Unexpected queue item")
    check_headers(account)
    if apply:
        frappe.db.commit()
        print("Disabled sender saved without credentials.")
    else:
        print("Dry run. Insert will be rolled back.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("site")
    parser.add_argument("address")
    parser.add_argument("label")
    parser.add_argument("provider", choices=SERVERS)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    require(Path(args.site).name == args.site and args.site not in ("", ".", ".."), "Invalid site name")
    require((Path(args.site) / "site_config.json").is_file(), "Unknown site")
    frappe.init(site=args.site, sites_path=".")
    frappe.connect()
    try:
        stage(args.address, args.label, args.provider, args.apply)
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    main()
