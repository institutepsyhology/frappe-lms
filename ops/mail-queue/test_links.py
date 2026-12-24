"""Offline checks. No Frappe site, HTTP client, SMTP service or external dependencies."""
import importlib.util
from html import unescape
from itertools import count
from pathlib import Path
import re
import sqlite3
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit


class Database:
    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript("""
            CREATE TABLE __school_delivery (
                name TEXT PRIMARY KEY, campaign TEXT, email TEXT, queue_id TEXT, status TEXT,
                is_test INTEGER DEFAULT 0, opened_at TEXT, clicked_at TEXT,
                clicks INTEGER DEFAULT 0, unsubscribed_at TEXT
            );
            CREATE TABLE `tabEmail Queue Recipient` (
                parent TEXT, parenttype TEXT, status TEXT, recipient TEXT
            );
        """)

    def sql(self, sql, params=(), as_dict=False):
        sql = sql.replace(" CHARACTER SET ascii", "").replace(
            " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci", "")
        sql = re.sub(r",\s*KEY by_delivery \(delivery,kind\)", "", sql)
        sql = sql.replace("ON DUPLICATE KEY UPDATE email=email", "ON CONFLICT(email) DO NOTHING")
        cursor = self.conn.execute(sql.replace("%s", "?"), params)
        if as_dict:
            return [Obj(**dict(zip((col[0] for col in cursor.description), r))) for r in cursor]
        return cursor.fetchall()


def raise_error(message):
    raise ValueError(message)


def response(content, status=200, headers=None, mimetype=None):
    return Obj(content=content, status=status, headers=headers, mimetype=mimetype)


fake = Obj(whitelist=lambda **kw: lambda f: f, local=Obj(site="school.example.org"),
           request=Obj(method="GET"), session=Obj(user="Guest"), throw=raise_error)
clock = count()
deps = {
    "frappe": fake,
    "frappe.utils": Obj(get_imaginary_pixel_response=lambda: {"filecontent": b"PNG"},
                        now_datetime=lambda: str(next(clock))),
    "frappe.core.doctype.communication.email": Obj(commit_after_response=lambda task: task()),
    "werkzeug.wrappers": Obj(Response=response),
}
loader = importlib.util.spec_from_file_location("mail_links", Path(__file__).with_name("mail_links.py"))
links = importlib.util.module_from_spec(loader)
with patch.dict(sys.modules, deps):
    loader.loader.exec_module(links)


def tokens(html, kind):
    return re.findall(re.escape(links.ROUTE + kind + "?t=") + r"([a-zA-Z0-9_-]{32})", html)


LANDING = "https://school.example.org/promo?a=1&b=2#start"
HTML = '<a title="1 &gt; 0" href="https://school.example.org/promo?a=1&amp;b=2#start">Курс</a>'
UTM = dict(utm_source="news", utm_medium="email", utm_campaign="Курс 1")


class CheckMailLinks(unittest.TestCase):
    def setUp(self):
        fake.db = Database()
        self.addCleanup(fake.db.conn.close)
        fake.conf = dict(host_name="https://school.example.org", school_mailings=1)
        fake.request.method = "GET"
        links.install()
        links.install()

    def compose(self, key="a", source=HTML, test=False, sent=True, **options):
        addr = key + "@example.org"
        fake.db.sql("INSERT INTO __school_delivery(name,campaign,email,queue_id,status,is_test) "
                    "VALUES (%s,'promo',%s,%s,%s,%s)",
                    (key, addr, "queue-" + key, "Sent" if sent else "Queued", test))
        return links.prepare(key, addr, source, options)

    def state(self, key="a"):
        return fake.db.sql("SELECT * FROM __school_delivery WHERE name=%s", (key,), as_dict=True)[0]

    def test_default_does_not_track_and_adds_unsubscribe(self):
        html = self.compose()
        self.assertTrue(html.startswith(HTML))
        self.assertEqual(len(tokens(html, "unsubscribe")), 1)
        self.assertNotIn("a@example.org", html)
        for kind in ("open_pixel", "click", "web"):
            self.assertEqual(tokens(html, kind), [])
        self.assertEqual(links.link_stats("promo"), [])

    def test_per_link_per_recipient_statistics(self):
        src = f'<html><body>Текст\r\n{HTML}\n<a HREF=\'{LANDING}\'>2</a> <a href="https://example.org/b">3</a></body></html>'
        opts = dict(track_clicks=True, track_opens=True, source=src)
        a, b, test = self.compose(**opts), self.compose("b", **opts), self.compose("test", test=True, **opts)
        self.assertTrue(a.endswith('</body></html>'))
        self.assertIn('title="1 &gt; 0"', a)
        ta, duplicate, other = tokens(a, "click")
        tb = tokens(b, "click")[0]
        self.assertEqual(ta, duplicate)
        self.assertNotEqual(ta, other)
        self.assertNotEqual(ta, tb)
        self.assertNotIn(ta, str(fake.db.sql("SELECT * FROM __school_link")))
        self.assertEqual(links.click(ta).headers["Location"], LANDING)
        first = self.state()
        self.assertEqual(first.opened_at, first.clicked_at)
        self.assertIsNotNone(first.clicked_at)
        links.click(ta)
        links.click(other)
        links.click(tb)
        links.click(tokens(test, "click")[0])
        links.open_pixel(tokens(a, "open_pixel")[0])
        self.assertEqual(self.state().opened_at, first.opened_at)
        self.assertEqual(self.state().clicked_at, first.clicked_at)
        self.assertEqual(self.state().clicks, 3)
        self.assertEqual(links.link_stats("promo"), [
            dict(url=LANDING, clicks=3, unique_clicks=2),
            dict(url="https://example.org/b", clicks=1, unique_clicks=1)])
        self.assertEqual(links.link_stats("other"), [])

    def test_independent_pixel_and_click_flags(self):
        a = self.compose(track_opens=True, track_clicks=False)
        b = self.compose("b", track_opens=False, track_clicks=True)
        self.assertEqual(tokens(a, "click") + tokens(b, "open_pixel"), [])
        t = tokens(a, "open_pixel")[0]
        self.assertEqual(links.open_pixel(t).content, links.open_pixel("bad").content)
        when = self.state().opened_at
        self.assertIsNotNone(when)
        links.open_pixel(t)
        self.assertEqual(self.state().opened_at, when)
        self.assertEqual(links.click(tokens(b, "click")[0]).status, 302)
        self.assertIsNotNone(self.state("b").opened_at)
        self.assertEqual(self.state().clicks, 0)

    def test_utm_does_not_require_clicks_or_replace_explicit_tags(self):
        source = HTML.replace("?a", "?utm_source=custom&amp;a")
        a = self.compose(utm=UTM, source=source)
        b = self.compose("b", utm=UTM, track_clicks=True)
        direct = unescape(re.search(r'href="([^"]+)"', a)[1])
        tracked = links.click(tokens(b, "click")[0]).headers["Location"]
        self.assertFalse(tokens(a, "click"))
        for url, value in ((direct, "custom"), (tracked, "news")):
            parsed = urlsplit(url)
            self.assertEqual(parsed.fragment, "start")
            self.assertEqual(parse_qs(parsed.query), {
                "a": ["1"], "b": ["2"], "utm_source": [value],
                "utm_medium": ["email"], "utm_campaign": ["Курс 1"]})

    def test_no_service_urls_in_redirects_or_utm(self):
        for url in ("javascript:alert(1)", "data:text/plain,test", "mailto:info@example.org", "#anchor",
                    "tel:555", "/local", "//example.org", "https://example.org/privacy?phone=555",
                    "https://example.org/reset-password?key=a", "https://example.org/%256cogin",
                    "https://example.org/api/method/send", "https://example.org/pay/invoice",
                    "https://example.org/subscribe", "https://example.org/checkout",
                    "https://example.org/@username", "https://example.org/no?token=1",
                    "https://example.org/test?code=123", "https://example.org/t?authToken=x",
                    "https://example.org/test?next=https%3A%2F%2Fexample.org",
                    "https://example.org/a?x=person%40example.org", "https://example.org/abc%0d%0aLocation:",
                    "https://example.org/unsubscribe", "https://u:p@example.org/",
                    "https://example.org:7345", "http://localhost", "http://192.168.0.1",
                    "https://[::1]/", "https://0x7f000001/", "http://internal.local/",
                    "https://t.me/bot?start=123", "https://example.org/3a0b8561c1123de751c49efc5584d0ab"):
            with self.subTest(url=url):
                self.assertFalse(links.eligible(url))
        src = '<a href="https://example.org/login?key=xyz">Войти</a>'
        body = self.compose(source=src, utm=UTM, track_clicks=True)
        self.assertTrue(body.startswith(src))
        self.assertEqual(links.link_stats("promo"), [])
        self.assertTrue(links.eligible("https://пример.рф/курс?lang=ru"))
        self.assertTrue(links.eligible("https://school.example.org/kurs-po-psihologii-semejnyh-otnosheniy"))

    def test_explicit_service_destinations_do_not_get_tracking(self):
        source = HTML + '<a href="https://school.example.org/promo?utm_source=x&amp;k=3">программа</a>'
        html = self.compose(source=source, direct_urls=[LANDING, None], track_clicks=True,
                            web_version=True, utm=UTM)
        self.assertTrue(html.startswith(HTML))
        self.assertEqual(len(tokens(html, "click")), 1)
        page = links.web(tokens(html, "web")[0]).content
        self.assertNotIn("utm_source", page)
        self.assertNotIn("#start", page)
        self.assertIn("/promo?k=3", page)

    def test_inert_web_copy_removes_capabilities_and_external_content(self):
        source = (HTML + '<script>bad()</script><form action="/send"><input name="test"></form>'
                  '<a href="https://example.org/login?token=private" onclick="bad()">Войти</a>'
                  '<img src="https://example.org/pixel"><div style="display:none">Слово</div>'
                  '<a href="{unsubscribe_link}">Отписаться</a><a href="{webversion_url}">Браузер</a>')
        html = self.compose(source=source, web_version=True, track_opens=True, track_clicks=True, utm=UTM)
        self.assertEqual(len(tokens(html, "unsubscribe")), 1)
        (t,) = tokens(html, "web")
        response = links.web(t)
        self.assertIn("default-src 'none'", response.headers["Content-Security-Policy"])
        for value in ("onclick", "<script", "bad()", "<form", "<img", "token=private",
                      "utm_", "display:none", "mail_links.", "a@example.org", "{unsubscribe_link}"):
            self.assertNotIn(value, response.content)
        self.assertIn("Слово", response.content)
        self.assertIn(LANDING, unescape(response.content))
        self.assertIsNone(self.state().opened_at)
        with self.assertRaises(ValueError):
            self.compose("b", source=source)

    def test_explicit_confirmation_and_durable_opt_out(self):
        (t,) = tokens(self.compose(), "unsubscribe")
        (test,) = tokens(self.compose("b", test=True), "unsubscribe")
        self.assertIn('method="post"', links.unsubscribe(t, "yes").content)
        fake.request.method = "POST"
        links.unsubscribe(t)
        self.assertIn("тестовое", links.unsubscribe(test, "yes").content)
        self.assertEqual(fake.db.sql("SELECT * FROM __school_unsubscribe"), [])
        self.assertIsNone(self.state("b").unsubscribed_at)
        links.unsubscribe(t, "yes")
        first = self.state().unsubscribed_at
        self.assertIsNotNone(first)
        links.unsubscribe(t, "yes")
        self.assertEqual(self.state().unsubscribed_at, first)
        links.cleanup("a")
        self.assertEqual(fake.db.sql("SELECT email FROM __school_unsubscribe"), [("a@example.org",)])
        self.assertEqual(links.unsubscribe(t, "yes").status, 404)

    def test_delivery_gate_scope_and_tamper(self):
        a = self.compose(track_clicks=True, sent=False)
        (click,) = tokens(a, "click")
        (unsub,) = tokens(a, "unsubscribe")
        self.assertEqual(links.click(click).status, 404)
        fake.db.sql("INSERT INTO `tabEmail Queue Recipient` VALUES ('queue-a','Email Queue','Sent','a@example.org')")
        self.assertEqual(links.click(click).status, 302)
        self.assertEqual(links.click(unsub).status, 404)
        self.assertEqual(links.unsubscribe(click).status, 404)
        self.assertEqual(links.web(click).status, 404)
        for invalid in ("", "0"*32, None, click + "a"):
            self.assertEqual(links.click(invalid).status, 404)
        fake.conf["school_mailings"] = 0
        self.assertEqual(links.click(click).status, 404)
        fake.conf["school_mailings"] = 1
        fake.db.sql("UPDATE __school_link SET destination='javascript:bad()'")
        self.assertEqual(links.click(click).status, 404)
        self.assertEqual(self.state().clicks, 1)
        fake.conf["host_name"] = "http://other.example.org"
        with self.assertRaises(ValueError):
            self.compose("b")


if __name__ == "__main__":
    unittest.main()
