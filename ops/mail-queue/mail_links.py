"""Per-delivery capabilities for School Mailing. No recipient is taken from an HTTP request."""
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
import re
import secrets
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

import frappe
from frappe.core.doctype.communication.email import commit_after_response
from frappe.utils import get_imaginary_pixel_response, now_datetime
from werkzeug.wrappers import Response


ROUTE = "/api/method/lms.lms.mail_links."
UNSUBSCRIBE = "{unsubscribe_link}"
WEB = "{webversion_url}"
HEADERS = {"Cache-Control": "private, no-store, max-age=0", "Referrer-Policy": "no-referrer",
           "X-Content-Type-Options": "nosniff", "X-Robots-Tag": "noindex, nofollow, noarchive"}


def install():
    """Run in the schema installation step, never in a web request."""
    frappe.db.sql("""
        CREATE TABLE IF NOT EXISTS `__school_link` (
            digest CHAR(64) CHARACTER SET ascii NOT NULL PRIMARY KEY,
            delivery VARCHAR(32) NOT NULL,
            kind VARCHAR(16) NOT NULL,
            destination TEXT,
            target_hash CHAR(64) CHARACTER SET ascii,
            clicks BIGINT UNSIGNED NOT NULL DEFAULT 0,
            first_click DATETIME(6),
            last_click DATETIME(6),
            web_html MEDIUMTEXT,
            KEY by_delivery (delivery,kind)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)
    frappe.db.sql("""
        CREATE TABLE IF NOT EXISTS `__school_unsubscribe` (
            email VARCHAR(254) NOT NULL PRIMARY KEY,
            unsubscribed_at DATETIME(6) NOT NULL,
            delivery VARCHAR(32) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)


def cleanup(delivery):
    """Retire a delivery's links. Permanent opt-outs survive deletion of mail history."""
    frappe.db.sql("DELETE FROM `__school_link` WHERE delivery=%s", (delivery,))


def link_stats(campaign):
    """Internal helper. The caller authorises access to the campaign."""
    rows = frappe.db.sql("""
        SELECT MAX(l.destination) AS url, SUM(l.clicks) AS clicks,
               COUNT(DISTINCT CASE WHEN l.clicks>0 THEN l.delivery END) AS unique_clicks
          FROM `__school_link` l JOIN `__school_delivery` d ON d.name=l.delivery
         WHERE d.campaign=%s AND l.kind='click' AND d.is_test=0
         GROUP BY l.target_hash ORDER BY clicks DESC, url
    """, (campaign,))
    return [dict(url=url, clicks=int(clicks), unique_clicks=int(unique))
            for url, clicks, unique in rows]


# Only ordinary, absolute, public campaign links are eligible. Never dereference
# a URL here. A wrapped URL must not turn access credentials into analytics data.
_PRIVATE = re.compile(
    r"(?:^|[^a-z0-9])(?:api|desk|app|lms|portal|admin|auth\w*|oauth\w*|sign(?:ed|[-_]?in|[-_]?up|ature)?|"
    r"log[-_]?(?:in|out)|magic|otp|sso|secret|token|jwt|sid|session|pass\w*|reset|key|"
    r"recover\w*|activat\w*|verif\w*|confirm\w*|invite\w*|join|register\w*|access|personal|"
    r"private|unsubscribe\w*|subscribe\w*|unsub|opt[-_]?out|opt[-_]?in|complaint\w*|"
    r"pay\w*|billing|invoice|order|checkout|cart|download|redirect\w*|return|callback|"
    r"email|phone|login|user|recipient|contact|webversion|webinar_login|отпис\w*|парол\w*|"
    r"оплат\w*)(?:[^a-z0-9]|$)", re.I)
_SECRET = re.compile(r"[A-Fa-f0-9]{20,}|[A-Za-z0-9_]{32,}|[0-9]{10,}|"
                     r"(?=[a-z0-9_-]{32,})(?=[a-z_-]*[0-9])[a-z0-9_-]{32,}|"
                     r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9-]{22,}", re.I)
_UNSAFE = re.compile(r"[\x00-\x20\x7f\\<>\x22\x60{}@]|[\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_PARAM = re.compile(r"(?:name|uid|sessionid|nonce|code|url|next|to|link|auth|secret|"
                    r"start|startapp|hash|hmac|signature|sig|token|key|pass|ticket|csrf|proof|"
                    r".*(?:token|auth|signature|password|secret|key|code))", re.I)


def eligible(url):
    if not isinstance(url, str) or len(url) > 4096 or _UNSAFE.search(url):
        return False
    try:
        p = urlsplit(url)
        if (p.scheme not in ("https", "http") or not p.hostname
                or p.port not in (None, 80, 443) or "%" in p.netloc):
            return False
        domain = p.hostname.encode("idna").decode("ascii").lower()
        # Require a conventional DNS name, rejecting IP literals, numeric aliases and local names.
        labels = domain.split(".")
        if (len(labels) < 2 or len(domain) > 253
                or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s) for s in labels)
                or not re.fullmatch(r"[a-z]{2,63}|xn--[a-z0-9-]+", labels[-1])
                or labels[-1] in {"localhost", "local", "internal", "lan", "home", "invalid", "onion"}):
            return False
        decoded = domain + p.path + "?" + p.query + "#" + p.fragment
        for _ in range(3):
            part = unquote(decoded, errors="strict")
            if part == decoded:
                break
            decoded = part
        # Values like utm_medium=email are conventional, not credentials.
        route = re.sub(r"([?&])utm_(?:source|medium|campaign|term|content)=[^&#]*", r"\1", decoded, flags=re.I)
        if (re.search("%[0-9a-fA-F]{2}", decoded) or _UNSAFE.search(decoded.replace(" ", ""))
                or "//" in decoded or _PRIVATE.search(route) or _SECRET.search(route)):
            return False
        return not any(_PARAM.fullmatch(key) for key, _ in
                       parse_qsl(p.query, keep_blank_values=True, max_num_fields=60))
    except (ValueError, UnicodeError):
        return False


def _with_utm(url, utm):
    if not utm:
        return url
    parts = urlsplit(url)
    existing = {k.lower() for k, _ in parse_qsl(parts.query, keep_blank_values=True)}
    extra = urlencode([(k, utm[k]) for k in ("utm_source", "utm_medium", "utm_campaign")
                       if k not in existing and utm.get(k)])
    query = "&".join(x for x in (parts.query, extra) if x)
    return urlunsplit(parts._replace(query=query))


def _web_destination(url):
    parts = urlsplit(url)
    query = "&".join(s for s in parts.query.split("&")
                     if not unquote(s.split("=", 1)[0]).lower().startswith("utm_"))
    return urlunsplit(parts._replace(query=query))


def _hash(value):
    return sha256(value.encode("utf-8")).hexdigest()


class _Links(HTMLParser):
    """Patch only anchor start tags in the already-sanitised outgoing HTML.

    The optional web copy is rebuilt from scratch. No original attributes,
    embedded resources, service URLs or tracking capabilities are copied.
    """
    _WEB_TAGS = frozenset(
        "a div span p b strong i em u s small sub sup ul ol li br hr h1 h2 h3 h4 h5 h6 "
        "blockquote pre code table thead tbody tfoot tr td th".split())

    def __init__(self, source, options, host):
        super().__init__(convert_charrefs=True)
        self.source, self.options, self.host = source, options, host
        self.direct = set(options.get("direct_urls") or ())
        self.offsets = [0] + [m.end() for m in re.finditer("\n", source)]
        self.replacements, self.rows, self.web_html = [], {}, []
        self.has_unsub = self.has_web = False
        self.web_enabled = options.get("web_version") in (True, "1")
        self.hidden = 0

    def token(self, kind, destination=None):
        key = (kind, destination)
        if key not in self.rows:
            if len(self.rows) >= 203:
                frappe.throw("В одном письме можно отслеживать до 200 разных ссылок.")
            self.rows[key] = secrets.token_urlsafe(24)
        return f"{self.host}{ROUTE}{kind}?t={self.rows[key]}"

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "title", "template", "iframe", "object", "svg", "noscript"):
            self.hidden += 1
        if self.hidden:
            return
        if tag != "a":
            if self.web_enabled and tag in self._WEB_TAGS:
                self.web_html.append(f"<{tag}>")
            return
        hrefs = [v for k, v in attrs if k == "href"]
        src = (hrefs[0] or "").strip() if len(hrefs) == 1 else ""
        if src == UNSUBSCRIBE:
            self.has_unsub = True
        if src == WEB:
            self.has_web = True
        allowed = src not in self.direct and eligible(src)
        if self.web_enabled:
            self.web_html.append(f'<a href="{escape(_web_destination(src))}" rel="noreferrer noopener nofollow">'
                                 if allowed else "<a>")
        if not allowed:
            return
        dest = _with_utm(src, self.options.get("utm"))
        if self.options.get("track_clicks") in (True, "1") and eligible(dest):
            dest = self.token("click", dest)
        if src == dest:
            return
        if not all(re.fullmatch(r"[a-zA-Z_:][-a-zA-Z0-9_:.]*", k) for k, _ in attrs):
            frappe.throw("В письме есть ссылка с некорректной разметкой.")
        rendered = "".join(f' {k}="{escape(dest if k=="href" else v or "")}"' for k, v in attrs)
        line, col = self.getpos()
        start = self.offsets[line - 1] + col
        self.replacements.append((start, start + len(self.get_starttag_text()), f"<a{rendered}>"))

    def handle_data(self, data):
        if self.web_enabled and not self.hidden:
            data = data.replace(WEB, "").replace(UNSUBSCRIBE, "")
            for url in self.direct:
                if url:
                    data = data.replace(url, "")
            data = re.sub(r"https?://\S+", lambda m: _web_destination(m[0]) if eligible(m[0]) else "",
                          data, flags=re.I)
            self.web_html.append(escape(data))

    def handle_endtag(self, tag):
        if tag in ("script", "style", "title", "template", "iframe", "object", "svg", "noscript"):
            self.hidden = max(0, self.hidden - 1)
        elif self.web_enabled and not self.hidden and tag in self._WEB_TAGS and tag not in ("br", "hr"):
            self.web_html.append(f"</{tag}>")

    def render(self):
        self.feed(self.source)
        self.close()
        out, last = [], 0
        for start, end, tag in self.replacements:
            out.extend((self.source[last:start], tag))
            last = end
        body = "".join(out) + self.source[last:]
        unsubscribe = self.token("unsubscribe")
        body = body.replace(UNSUBSCRIBE, unsubscribe)
        footer = []
        if self.web_enabled:
            web = self.token("web")
            body = body.replace(WEB, web)
            if not self.has_web:
                footer.append(f'<a href="{web}">Открыть в браузере</a>')
        elif WEB in body:
            frappe.throw("Включите веб-версию или удалите из письма переменную {webversion_url}.")
        if not self.has_unsub:
            footer.append(f'<a href="{unsubscribe}">Отписаться от рассылок</a>')
        tail = '<p style="font-size:13px">' + " · ".join(footer) + "</p>" if footer else ""
        if self.options.get("track_opens") in (True, "1"):
            tail += f'<img src="{self.token("open_pixel")}" width="1" height="1" alt="" style="border:0">'
        end = re.search(r"</(?:body|html)\s*>", body, re.I)
        pos = end.start() if end else len(body)
        return body[:pos] + tail + body[pos:]


def prepare(delivery: str, email: str, html: str, options: dict) -> str:
    """Issue one set of links in the same DB transaction as the private delivery."""
    host = (frappe.conf.get("host_name") or "").rstrip("/")
    if not (frappe.conf.get("school_mailings") == 1 and host == "https://" + frappe.local.site
            and delivery and email and html):
        frappe.throw("Проверьте адрес сайта и настройки рассылок.")
    parser = _Links(html, options, host)
    rendered = parser.render()
    data = []
    for (kind, dest), token in parser.rows.items():
        data.extend((_hash(token), delivery, kind, dest, _hash(dest) if dest else None,
                     "".join(parser.web_html) if kind == "web" else None))
    marks = ",".join(["(%s,%s,%s,%s,%s,%s)"] * len(parser.rows))
    frappe.db.sql("""INSERT INTO `__school_link`
        (digest,delivery,kind,destination,target_hash,web_html) VALUES """ + marks, tuple(data))
    return rendered


def _find(t, kind):
    if (frappe.conf.get("school_mailings") != 1 or not isinstance(t, str)
            or not re.fullmatch("[A-Za-z0-9_-]{32}", t)):
        return None
    result = frappe.db.sql("""
        SELECT l.delivery, l.digest, l.destination, l.web_html, d.email, d.is_test
          FROM `__school_link` l JOIN `__school_delivery` d ON d.name=l.delivery
         WHERE l.digest=%s AND l.kind=%s
           AND (d.status='Sent' OR EXISTS (
               SELECT 1 FROM `tabEmail Queue Recipient` r
                WHERE r.parent=d.queue_id AND r.parenttype='Email Queue'
                  AND r.status='Sent' AND r.recipient=d.email))
         LIMIT 1
    """, (_hash(t), kind), as_dict=True)
    return result[0] if result else None


def _opened(row, clicked=False):
    stamp = now_datetime()
    if clicked:
        # A tracked click is also evidence of an open when images were disabled.
        frappe.db.sql("""
            UPDATE `__school_delivery` SET opened_at=COALESCE(opened_at,%s),
                   clicked_at=COALESCE(clicked_at,%s), clicks=clicks+1 WHERE name=%s
        """, (stamp, stamp, row.delivery))
        frappe.db.sql("""
            UPDATE `__school_link` SET first_click=COALESCE(first_click,%s),
                   last_click=%s, clicks=clicks+1 WHERE digest=%s AND delivery=%s
        """, (stamp, stamp, row.digest, row.delivery))
    else:
        frappe.db.sql("""
            UPDATE `__school_delivery` SET opened_at=%s WHERE name=%s AND opened_at IS NULL
        """, (stamp, row.delivery))


def _page(content, status=200, form=False):
    action = "'self'" if form else "'none'"
    policy = ("default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
              f"form-action {action}; style-src 'unsafe-inline'")
    body = ('<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Рассылки</title><style>body{font:17px/1.55 system-ui,sans-serif;'
            'max-width:660px;margin:6vh auto;padding:0 20px;color:#162638;overflow-wrap:anywhere}'
            'button{background:#184f79;color:white;padding:.7em 1.2em;border:0;border-radius:8px;'
            'font:inherit;cursor:pointer}a{color:#155e91}</style></head><body>'
            + content + '</body></html>')
    return Response(body, status=status, mimetype="text/html",
                    headers={**HEADERS, "Content-Security-Policy": policy, "X-Frame-Options": "DENY"})


def _missing():
    return _page("<p>Эта ссылка недействительна или устарела.</p>", 404)


@frappe.whitelist(allow_guest=True, methods=["GET"])
def open_pixel(t: str = ""):
    if frappe.request.method == "GET" and (row := _find(t, "open_pixel")):
        commit_after_response(lambda: _opened(row))
    return Response(get_imaginary_pixel_response()["filecontent"], mimetype="image/png", headers=HEADERS)


@frappe.whitelist(allow_guest=True, methods=["GET"])
def click(t: str = ""):
    row = _find(t, "click")
    if not row or not eligible(row.destination):
        return _missing()
    if frappe.request.method == "GET":
        commit_after_response(lambda: _opened(row, clicked=True))
    return Response("", status=302, headers={**HEADERS, "Location": row.destination})


@frappe.whitelist(allow_guest=True, methods=["GET"])
def web(t: str = ""):
    row = _find(t, "web")
    if not row or row.web_html is None:
        return _missing()
    return _page(row.web_html)


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def unsubscribe(t: str = "", confirm: str = ""):
    row = _find(t, "unsubscribe")
    if not row:
        return _missing()
    if row.is_test:
        return _page("<p>Это тестовое письмо. Подписка осталась без изменений.</p>")
    if frappe.request.method == "POST" and confirm == "yes":
        stamp = now_datetime()
        frappe.db.sql("""
            INSERT INTO `__school_unsubscribe` (email,unsubscribed_at,delivery) VALUES (%s,%s,%s)
            ON DUPLICATE KEY UPDATE email=email
        """, (row.email.strip().lower(), stamp, row.delivery))
        frappe.db.sql("""
            UPDATE `__school_delivery` SET unsubscribed_at=%s
             WHERE name=%s AND unsubscribed_at IS NULL
        """, (stamp, row.delivery))
        return _page("<h1>Вы отписались</h1><p>Рассылки этой школы больше не будут приходить. "
                     "Служебные письма о доступе к обучению останутся.</p>")
    csrf = ""
    if frappe.session.user != "Guest":
        from frappe.sessions import get_csrf_token
        csrf = f'<input type="hidden" name="csrf_token" value="{escape(get_csrf_token())}">'
    return _page('<h1>Отписаться от рассылок школы?</h1>'
                 '<p>Вы продолжите получать служебные письма о доступе к обучению.</p>'
                 f'<form method="post" action="{ROUTE}unsubscribe">{csrf}'
                 f'<input type="hidden" name="t" value="{escape(t)}">'
                 '<button type="submit" name="confirm" value="yes">Отписаться</button></form>', form=True)
