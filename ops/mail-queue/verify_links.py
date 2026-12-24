"""Run with bench Python from sites/. HTTPS only, no queue rows, contacts or SMTP."""
import argparse
from pathlib import Path
import re
import secrets
import time
from unittest.mock import patch

import frappe
import requests
from frappe.utils import get_imaginary_pixel_response
from lms.lms import mail_links


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def request(url, expected, data=None):
    # Never send credentials, call a destination or include a token in an exception.
    with requests.Session() as session:
        session.trust_env = False
        try:
            result = session.request("GET" if data is None else "POST", url, data=data,
                                     timeout=12, allow_redirects=False)
        except requests.RequestException:
            raise RuntimeError("Synthetic HTTPS request failed") from None
    check(result.status_code == expected, f"Expected HTTP {expected}, received {result.status_code}")
    return result


def url_for(host, body, method):
    base = host + mail_links.ROUTE + method + "?t="
    matches = re.findall(re.escape(base) + r"([A-Za-z0-9_-]{32})", body)
    check(len(matches) == 1, "Expected one synthetic " + method + " URL")
    return base + matches[0]


def state(key, clicks=0, opened=False):
    # GET events are committed after the response. Reopen the read snapshot when polling.
    for _ in range(35):
        frappe.db.rollback()
        rows = frappe.db.sql("""SELECT opened_at,clicked_at,clicks,unsubscribed_at
                FROM __school_delivery WHERE name=%s AND is_test=1 AND status='Sent'""", (key,))
        check(len(rows) == 1, "Synthetic delivery missing")
        first, clicked, count, unsubscribed = rows[0]
        check(not unsubscribed, "Test mail changed an opt-out")
        if bool(first) == opened and bool(clicked) == bool(clicks) and count == clicks:
            return first, clicked
        time.sleep(0.15)
    raise RuntimeError("Synthetic delivery counters did not converge")


def run(host, owned):
    request(host + "/api/method/lms.lms.school_mail.info", 403, {})
    print("Guest cannot access private school_mail.info", flush=True)
    cases = []
    for pixel in (True, False):
        key = secrets.token_hex(16)
        campaign, email = "probe-" + key, "probe-" + key + "@example.org"
        frappe.db.sql("""INSERT INTO __school_delivery (name,campaign,email,is_test,status)
                      VALUES (%s,%s,%s,1,'Sent')""", (key, campaign, email))
        owned.append((key, campaign, email))
        html = mail_links.prepare(key, email,
            '<p>CONTROL</p><a href="https://example.org/course#intro">Course</a>', {
                "track_clicks": True, "track_opens": pixel, "web_version": True,
                "utm": {"utm_medium": "email"}})
        cases.append((key, campaign, email, html, pixel))
    frappe.db.commit()
    check(url_for(host, cases[0][3], "click") != url_for(host, cases[1][3], "click"),
          "Distinct delivery links required")
    for key, campaign, email, html, pixel in cases:
        state(key)
        web = request(url_for(host, html, "web"), 200)
        check(b"CONTROL" in web.content and b"mail_links." not in web.content
              and b"<img" not in web.content and b"utm_medium" not in web.content
              and "default-src 'none'" in web.headers.get("Content-Security-Policy", ""),
              "Unexpected web copy")
        unsubscribe = url_for(host, html, "unsubscribe")
        for payload in (None, {"confirm": "yes"}):
            reply = request(unsubscribe, 200, payload)
            check("тестовое письмо".encode() in reply.content and b"<form" not in reply.content,
                  "Unexpected test opt-out page")
        state(key)
        check(not frappe.db.sql("SELECT 1 FROM __school_unsubscribe WHERE email=%s", (email,)),
              "Synthetic address was suppressed")
        first = None
        if pixel:
            for _ in range(2):
                image = request(url_for(host, html, "open_pixel"), 200)
                check(image.headers.get("Content-Type", "").startswith("image/png")
                      and image.content == get_imaginary_pixel_response()["filecontent"]
                      and "no-store" in image.headers.get("Cache-Control", ""), "Invalid tracking pixel")
                opened, _ = state(key, opened=True)
                check(not first or first == opened, "Pixel overwrote first open")
                first = opened
        else:
            check("mail_links.open_pixel" not in html, "Unexpected tracking pixel")
        click = url_for(host, html, "click")
        request(click.replace(".click?", ".web?"), 404)
        first_click = None
        for count in (1, 2):
            target = request(click, 302)
            check(target.headers.get("Location") == "https://example.org/course?utm_medium=email#intro",
                  "Unexpected redirect")
            opened, clicked = state(key, clicks=count, opened=True)
            check(not first or first == opened, "Click overwrote first open")
            check(not first_click or first_click == clicked, "Click overwrote first click")
            first, first_click = opened, clicked
        check(list(frappe.db.sql_list("SELECT clicks FROM __school_link WHERE delivery=%s AND kind='click'",
                                      (key,))) == [2], "Link counters mismatch")
        check(not mail_links.link_stats(campaign), "Test appeared in campaign statistics")
        print("Web, opt-out, token scope, opens and 2 clicks OK. Pixel:", pixel, flush=True)


def verify(site):
    check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]+", site)
          and Path(site, "site_config.json").is_file(), "Unknown site")
    frappe.init(site=site, sites_path=".")
    frappe.connect()
    owned = []
    try:
        check(frappe.conf.host_name == "https://" + site
              and frappe.conf.get("school_mailings") == 1, "Check site settings")
        frappe.flags.mute_emails = True
        with patch.object(frappe, "sendmail", side_effect=RuntimeError("Unexpected email attempt")):
            run(frappe.conf.host_name, owned)
    finally:
        try:
            frappe.db.rollback()
            for key, campaign, email in owned:
                params = (key, campaign, email)
                guard = ("name=%s AND campaign=%s AND email=%s AND is_test=1 AND status='Sent' "
                         "AND COALESCE(queue_id,'')=''")
                if frappe.db.sql("SELECT 1 FROM __school_delivery WHERE " + guard + " FOR UPDATE", params):
                    mail_links.cleanup(key)
                    frappe.db.sql("DELETE FROM __school_unsubscribe WHERE delivery=%s AND email=%s",
                                  (key, email))
                    frappe.db.sql("DELETE FROM __school_delivery WHERE " + guard, params)
            frappe.db.commit()
            for key, campaign, email in owned:
                check(not frappe.db.sql("SELECT 1 FROM __school_delivery WHERE name=%s", (key,))
                      and not frappe.db.sql("SELECT 1 FROM __school_link WHERE delivery=%s", (key,))
                      and not frappe.db.sql("SELECT 1 FROM __school_unsubscribe WHERE delivery=%s", (key,)),
                      "Synthetic cleanup incomplete")
            print("Synthetic check rows cleared", flush=True)
        finally:
            frappe.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("site")
    verify(parser.parse_args().site)
