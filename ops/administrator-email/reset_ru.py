"""Install or verify the Russian password reset email in an isolated bench process."""

import argparse
import logging
from copy import copy
from email import policy
from email.parser import BytesParser, Parser
from html import escape
from pathlib import Path
from unittest.mock import patch


FIELD = "reset_password_template"
TEMPLATE = "Восстановление пароля (RU)"
TITLE = "Восстановление пароля"
BUTTON = "Задать новый пароль"
ADDRESS = "only-in-memory@example.org"
BODY = """<style>
td.email-masthead, td.email-masthead a, td.email-masthead span, td.email-masthead img {
  display:none !important; visibility:hidden !important; mso-hide:all;
  height:0 !important; max-height:0 !important; overflow:hidden !important;
  padding:0 !important; font-size:0 !important; line-height:0 !important;
}
</style>
<div lang="ru" style="font-family:Arial,sans-serif; color:#213543; font-size:16px; line-height:1.5">
  <p style="margin:0 0 12px; font-size:15px; font-weight:bold; color:#11645b">__SCHOOL__</p>
  <h1 style="margin:0 0 18px; font-size:24px; line-height:1.25; color:#182e3c">Восстановление пароля</h1>
  <p style="font-size:16px; margin:0 0 20px">Чтобы войти в личный кабинет, задайте новый пароль.
  {% if expiry_minutes %}Ссылка действует {{ expiry_minutes }} {% if expiry_minutes % 10 == 1 and expiry_minutes % 100 != 11 %}минуту{% elif expiry_minutes % 10 in (2, 3, 4) and expiry_minutes % 100 not in (12, 13, 14) %}минуты{% else %}минут{% endif %}.{% endif %}</p>
  <p style="margin:0 0 22px"><a href="{{ link | e }}"
    style="display:inline-block; background-color:#105c54; color:#ffffff !important; font-size:16px; font-weight:bold; line-height:22px; border-radius:7px; text-decoration:none !important; padding:13px 22px">Задать новый пароль</a></p>
  <p style="font-size:14px; margin:0 0 6px">Если кнопка не работает, скопируйте ссылку и откройте её в браузере.</p>
  <p style="font-size:14px; margin:0 0 22px; word-break:break-all"><a href="{{ link | e }}"
    style="color:#105c54; text-decoration:underline; word-break:break-all">{{ link | e }}</a></p>
  <p style="border-top:1px solid #dde5e8; padding-top:16px; margin:0; font-size:14px; color:#50616d">Если вы не запрашивали смену пароля, просто проигнорируйте это письмо. Ваш пароль останется прежним.</p>
</div>"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_mail(data, subject, url, minutes):
    import frappe
    from bs4 import BeautifulSoup
    from frappe.email.doctype.email_queue.email_queue import SendMailContext

    require(data["recipients"] == [ADDRESS] and data["redact_message_after_send"], "Unexpected envelope")
    values = data.copy()
    recipients = values.pop("recipients")
    row = frappe.new_doc("Email Queue")
    row.update(values)
    row.set_recipients(recipients)
    # Include per-recipient substitutions without entering the delivery context.
    raw = SendMailContext(row).build_message(ADDRESS)
    if isinstance(raw, bytes):
        msg = BytesParser(policy=policy.default).parsebytes(raw)
    else:
        msg = Parser(policy=policy.default).parsestr(raw)
    require(str(msg["Subject"]) == subject, "Incorrect reset subject")
    require(not any(p.get_content_maintype() == "image" for p in msg.walk()), "Attached image")
    plain = msg.get_body(preferencelist=("plain",)).get_content()
    html = msg.get_body(preferencelist=("html",)).get_content()
    soup = BeautifulSoup(html, "html.parser")
    require(not soup.find(["img", "svg", "picture"]) and "frappe-wordmark" not in html.lower()
            and "background-image" not in str(soup.body).lower(), "Unexpected logo")
    for node in soup.select(".email-masthead"):
        for tag in [node, *node.find_all(True)]:
            require("display:none" in tag.get("style", "").replace(" ", ""), "Visible masthead")
        node.decompose()
    visible = soup.body.get_text(" ", strip=True)
    for text in (visible, plain):
        require("frappe" not in text.lower() and "Password Reset" not in text, "Unexpected branding or language")
        for part in (TITLE, BUTTON, url, "Ваш пароль останется прежним."):
            require(part in text, "Missing reset content: " + part.split("?")[0])
        if minutes:
            require(f"Ссылка действует {minutes} мин" in text, "Wrong lifetime")
        else:
            require("Ссылка действует" not in text, "Unexpected lifetime")
    links = [(a.get_text(strip=True), a.get("href")) for a in soup.select("a")]
    require(links == [(BUTTON, url), (url, url)], "Check button and fallback URLs")
    return html


def simulate(site, subject):
    import cssutils
    import frappe
    from frappe.email.doctype.email_queue.email_queue import EmailQueue
    from frappe.utils import get_url

    cssutils.log.setLevel(logging.CRITICAL)
    minutes = int(frappe.get_system_settings("reset_password_link_expiry_duration") or 0) // 60
    url = get_url("/update-password?key=in-memory-test", allow_header_override=False)
    require(url == "https://" + site + "/update-password?key=in-memory-test", "Unexpected site URL")
    samples = []
    # Stop at the persistence boundary. No real user, reset key, queue row or SMTP session.
    with patch.object(EmailQueue, "new", return_value=None) as queue, \
            patch.object(EmailQueue, "send", side_effect=RuntimeError("Unexpected delivery")):
        for actor in ("Guest", "Administrator"):
            frappe.set_user(actor)
            for lang in ("en", "ru"):
                frappe.local.lang = lang
                user = frappe.get_doc(dict(doctype="User", name=ADDRESS, email=ADDRESS,
                                           first_name="Test", enabled=1))
                queue.reset_mock()
                user.password_reset_mail(url)
                require(queue.call_count == 1, "Expected exactly one message")
                samples.append(verify_mail(queue.call_args.args[0], subject, url, minutes))
    print(site, "MIME checks:", len(samples), "minutes:", minutes, "muted:", bool(frappe.are_emails_muted()))
    return samples[0]


def run(site, school, mode="check"):
    import frappe

    require(mode in ("check", "apply", "verify"), "Unknown mode")
    require(site not in ("", ".", "..") and Path(site).name == site
            and (Path(site) / "site_config.json").is_file(), "Expected one site directory")
    require(school.strip() == school and 0 < len(school) < 80
            and school.isprintable() and not set(school).intersection("{}<>"), "Invalid school name")
    subject = TITLE + " — " + school
    body = BODY.replace("__SCHOOL__", escape(school))
    frappe.init(site=site, sites_path=".")
    frappe.connect()
    try:
        active = frappe.db.get_single_value("System Settings", FIELD)
        require(not active or active == TEMPLATE, "Refusing to replace a different template")
        if frappe.db.exists("Email Template", TEMPLATE):
            doc = frappe.get_doc("Email Template", TEMPLATE)
            require(doc.use_html and doc.subject == subject and doc.response_html == body,
                    "Template exists with different content")
        else:
            require(mode != "verify" and not active, "Template missing")
            doc = frappe.get_doc(dict(doctype="Email Template", name=TEMPLATE, use_html=1,
                                      subject=subject, response_html=body))
            doc.insert(set_name=TEMPLATE)

        if mode == "verify" or active:
            require(active == TEMPLATE and frappe.db.get_system_setting(FIELD) == TEMPLATE,
                    "Template not active")
        else:
            # Only this process should see the pending template during the trial.
            frappe.get_system_settings(FIELD)
            frappe.local.system_settings = copy(frappe.local.system_settings)
            frappe.local.system_settings.set(FIELD, TEMPLATE)

        preview = simulate(site, subject)
        if mode == "apply" and not active:
            frappe.set_user("Administrator")
            require(not frappe.db.get_single_value("System Settings", FIELD, cache=False, for_update=True),
                    "Settings changed during validation")
            frappe.db.set_single_value("System Settings", FIELD, TEMPLATE)
            frappe.db.commit()
            print(site, "installed")
        return preview
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("site")
    parser.add_argument("school")
    parser.add_argument("mode", choices=("check", "apply", "verify"), default="check", nargs="?")
    args = parser.parse_args()
    run(args.site, args.school, args.mode)
