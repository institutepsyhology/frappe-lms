"""Server-side rendering for school mail. Never execute user-defined Jinja or fetch URLs."""
import html
import json
import re
from datetime import timedelta, datetime
from urllib.parse import urlsplit

import frappe
from bs4 import BeautifulSoup, Comment
from frappe.utils import now_datetime, sanitize_html

DT = "School Mailing"
VARIABLES = {
    "{name}": "Имя", "{last_name}": "Фамилия", "{middle_name}": "Отчество",
    "{full_name}": "Полное имя", "{email}": "Электронная почта", "{datetime}": "Дата",
    "{course}": "Курс", "{batch}": "Поток", "{url_personal}": "Вход в кабинет",
    "{course_url}": "Страница курса", "{telegram_url}": "Telegram",
    "{webinar_url}": "Вебинар", "{order_url}": "Заказ", "{payment_url}": "Оплата",
    "{webversion_url}": "Веб-версия", "{unsubscribe_link}": "Отписка",
}
URL_FIELDS = ("course_url", "telegram_url", "webinar_url", "order_url", "payment_url")
SOURCES = ("groups", "courses", "batches", "contacts")
LINK_TOKENS = {"{"+k+"}" for k in URL_FIELDS} | {"{url_personal}", "{webversion_url}", "{unsubscribe_link}"}
WORD = re.compile(r'\{([a-zA-Z_][a-zA-Z0-9_]*(?: plus_days="?-?[0-9]{1,4}"?)?)\}')
ADDRESS = re.compile(r"^[\w!#$%&'*+/=?^_~|.-]+@(?:[\w-]+\.)+[\w-]{2,}$", re.ASCII)
ALLOWED_TAGS = set("a b blockquote br center code div em font h1 h2 h3 h4 h5 h6 hr i img li ol p pre s small span strong sub sup table tbody td tfoot th thead tr u ul figure figcaption strike del col colgroup".split())
ALLOWED_ATTRS = set("style width height valign align bgcolor cellpadding cellspacing border colspan rowspan size color face dir lang title role".split())


def require(condition, reason):
    if not condition:
        frappe.throw(reason)


def valid_address(value):
    return bool(isinstance(value, str) and len(value) <= 254 and ADDRESS.fullmatch(value)
                and ".." not in value and not value.startswith(".") and ".@" not in value)


def web_url(url):
    if not isinstance(url, str) or len(url) > 4096 or re.search(r'[\s\x00-\x1f\\<>"{}]', url):
        return False
    try:
        u = urlsplit(url)
        return (u.scheme in ("http", "https") and bool(u.hostname) and "." in u.hostname
                and not u.username and not u.password and u.port in (None, 80, 443))
    except ValueError:
        return False


def parse_payload(value):
    if isinstance(value, str):
        require(len(value) <= 2000000, "Уменьшите размер письма или списка получателей.")
        try:
            value = json.loads(value or "{}")
        except (ValueError, RecursionError):
            frappe.throw("Не удалось прочитать данные письма.")
    require(isinstance(value, dict), "Ожидается объект с настройками письма.")
    p = {}
    for field in (*SOURCES, *["exclude_"+s for s in SOURCES]):
        items = value.get(field, [])
        require(isinstance(items, list) and all(isinstance(x, str) and x.strip() and len(x)<=140 for x in items),
                "Проверьте выбор получателей и исключения.")
        p[field] = sorted(set(items))
    for field in ("sender", "source", "send_at", "unopened_of", "utm_source", "utm_medium", "utm_campaign", *URL_FIELDS, "html"):
        val = value.get(field) or ""
        size = 500000 if field == "html" else (4096 if field in URL_FIELDS else 140)
        require(isinstance(val, str) and len(val)<=size, "Проверьте длину и формат поля " + field)
        p[field] = val.strip()
    for field in ("track_opens", "track_clicks", "web_version", "is_template"):
        flag = value.get(field, field=="track_opens")
        require(flag in (0,1,False,True), "Неизвестная настройка письма.")
        p[field] = bool(flag)
    freq = str(value.get("frequency_hours") or 0)
    require(freq.isdigit() and len(freq)<=5 and int(freq)<=8760, "Частота должна быть от 0 до 8760 часов.")
    p["frequency_hours"] = int(freq)
    if p["send_at"]:
        try:
            scheduled = datetime.fromisoformat(p["send_at"])
            if scheduled.tzinfo:
                raise ValueError()
            p["send_at"] = scheduled.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            frappe.throw("Укажите дату и время отправки по Москве.")
    return p


def design(subject, p, strict=False):
    require(isinstance(subject,str) and len(subject)<=140 and not re.search(r"[\x00-\x1f<>]",subject),
            "Проверьте тему письма. Разрешено до 140 символов без HTML.")
    raw = p["html"]
    require(not re.search(r"\{[\{%#]", raw+subject), "Используйте подстановки из редактора без кода шаблонов.")
    doc = BeautifulSoup(raw, "html.parser")
    notes, links = [], []
    for elem in doc.find_all(string=lambda s:isinstance(s, Comment)):
        elem.extract()
    for elem in doc.find_all(["head","style","script","noscript","iframe","object","embed","svg","form","video","audio","math","template"]):
        elem.decompose()
    for elem in list(doc.find_all(True)):
        if elem.name not in ALLOWED_TAGS:
            elem.unwrap()
            continue
        permitted = ALLOWED_ATTRS | ({"href"} if elem.name=="a" else ({"src","alt"} if elem.name=="img" else set()))
        for key in list(elem.attrs):
            if key not in permitted:
                del elem.attrs[key]
        if elem.has_attr("style") and re.search(r"url\s*\(|expression|@import|\\|[{}]|/\*",elem["style"],re.I):
            del elem["style"]
        for key, val in elem.attrs.items():
            if key != "href" and WORD.search(str(val)):
                notes.append("Переменные допустимы в тексте и в адресах ссылок.")
        if elem.name=="img":
            url = elem.get("src","")
            if not web_url(url) or not url.startswith("https://"):
                notes.append("Проверьте адрес изображения. Нужна полная ссылка HTTPS.")
                elem.decompose()
        if elem.name=="a":
            url = elem.get("href","").strip()
            allowed = web_url(url) or url in LINK_TOKENS or (url.startswith("mailto:") and valid_address(url[7:])) or re.fullmatch(r"tel:\+?[\d-]{3,22}",url)
            if not allowed:
                notes.append("Найдена пустая или некорректная ссылка. Проверьте адреса кнопок.")
                elem.unwrap()
                continue
            elem["href"] = url
            links.append(url)
    for field in URL_FIELDS:
        if (p[field] or "{"+field+"}" in raw) and not web_url(p[field]):
            notes.append("Укажите корректную ссылку для подстановки " + "{"+field+"}")
    if "{webversion_url}" in raw and not p["web_version"]:
        notes.append("Включите веб-версию или уберите её подстановку.")
    if any(s in subject for s in LINK_TOKENS):
        notes.append("Поместите ссылки в тело письма.")
    for token, field in (("{course}","courses"),("{batch}","batches")):
        if token in raw+subject and len(p[field])!=1:
            notes.append("Для " + token + " выберите одно значение в аудитории.")
    if any(m[0] not in VARIABLES and not m[1].startswith("datetime plus_days=") for m in WORD.finditer(raw+subject)):
        notes.append("Есть неизвестные переменные. Проверьте список подстановок.")
    if len(set(links))>200:
        notes.append("В письме больше 200 разных ссылок.")
    result = sanitize_html(str(doc), always_sanitize=True)
    if strict:
        require(subject.strip() and (doc.get_text(strip=True) or doc.img), "Заполните тему и текст письма.")
        require(not notes, " ".join(dict.fromkeys(notes)))
    return result, list(dict.fromkeys(notes)), list(dict.fromkeys(links))


def context(p):
    result = {k:p[k] for k in URL_FIELDS}
    result.update(url_personal=frappe.conf.host_name+"/lms", course="", batch="")
    for kind, dt, key in (("courses","LMS Course","course"),("batches","LMS Batch","batch")):
        if len(p[kind]) == 1:
            result[key] = frappe.db.get_value(dt,p[kind][0],"title") or ""
    return result


def personalize(subject, cleaned, variables, person=None):
    data = dict(variables)
    person = person or {}
    data.update(name=person.get("first_name") or "", last_name=person.get("last_name") or "",
                middle_name=person.get("middle_name") or "", full_name=person.get("full_name") or "",
                email=person.get("email_id") or "")
    def substitute(match):
        field = match[1]
        if field=="datetime" or field.startswith("datetime plus_days="):
            days = int(field.split("=")[1].strip('"')) if "=" in field else 0
            return (now_datetime()+timedelta(days=days)).strftime("%d.%m.%Y")
        val = str(data.get(field,match[0]))
        return re.sub(r"[\x00-\x1f{}]", "", val) if field in data else val
    title = WORD.sub(substitute, subject).strip()
    body = WORD.sub(lambda m:html.escape(substitute(m),quote=True), cleaned)
    return title,body
