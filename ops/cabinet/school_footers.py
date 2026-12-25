"""Prepare editable variants from public school footers. See README for the private inputs."""
from copy import deepcopy
import json


MV = "my-lk.mastervision.su"
IOMP = "my-lk.iomp.ru"
SITES = (MV, IOMP)
LEGAL = (
    "Политика конфиденциальности", "Публичная оферта",
    "Политика в отношении обработки персональных данных", "Согласие на обработку персональных данных",
    "Политика обработки файлов cookie", "Согласие на обработку файлов cookie",
)


def link(label, url, icon=""):
    return {"label": label, "url": url, "icon": icon}


def disk(key):
    return "https://disk.yandex.ru/i/" + key


def documents(site):
    if site == IOMP:
        policy = disk("Ew7S_oUmwV_Qug")
        values = (policy, disk("rFZrN1xPvIDSMw"), policy, disk("Cno4PSbLyN66iQ"),
                  disk("TO77GQC8BVj-dg"), disk("hwGt9SxuhYNiQg"))
        first = [link("Сведения об образовательной организации", "https://iomp.ru/institute")]
    elif site == MV:
        values = ("https://mastervision.su/privacy", "https://mastervision.su/public-offer",
                  disk("dOUdpzDXWAhQ1w"), disk("zc50ZSDN2ADj3Q"),
                  disk("yOIunSw_g9M4jA"), disk("DWYxG8t_IsIlOQ"))
        first = []
    else:
        raise ValueError("Unknown school")
    return first + [link(name, url) for name, url in zip(LEGAL, values, strict=True)]


def public_links(site):
    if site == MV:
        return [link("Магазин курсов", "https://mastervision.su/shop"),
                link("Партнерская программа", "https://mastervision.su/partnership-program/")]
    return [link("Расписание", "https://iomp.ru/#rec2267035301"),
            link("Преподаватели", "https://iomp.ru/#rec2145983571"),
            link("Программы", "https://iomp.ru/#rec2145847021"),
            link("Отзывы", "https://iomp.ru/#rec2183756551"),
            link("Блог", "https://blog.iomp.ru/"), link("База специалистов", "https://psy.iomp.ru/")]


def school_footer(site, state, data):
    """Only replace the original guest and learner defaults. Never overwrite manual edits."""
    if site not in SITES or state["revision"]:
        raise ValueError("Expected a new footer on the target school")
    result = deepcopy(state)
    institute = site == IOMP
    home = "https://iomp.ru/" if institute else "https://mastervision.su/"
    mark = ("https://static.tildacdn.com/tild6565-3834-4839-b964-643431623661/_.svg" if institute else
            "https://api2.mastervision.su/public/storage/all/logo-white.svg")
    payments = ("https://static.tildacdn.com/tild3938-6633-4133-b264-623037373066/wewer.png" if institute else
                "https://api2.mastervision.su/public/storage/uploads/footer/f382mgU2UZivy4LADXDkHrgb8VxonI5riSoeW9kd.png")
    width = 161 if institute else 79
    icons = f'<img src="{payments}" width="{width}" alt="Visa, Mastercard, МИР">'
    contacts = [link(label, "tel:+" + "".join(c for c in label if c.isdigit())) for label in data["phones"]]
    contacts.append(link(data["email"], "mailto:" + data["email"]))
    for name in ("guest", "learner"):
        guest = name == "guest"
        view = result["variants"][name]
        view.update(enabled=True, columns=3, padding=40 if guest else 24,
                    background="#0e2f46" if institute else "#2e2e2e", color="#ffffff", linkColor="#ffffff")
        blocks = {row["type"]: row for row in view["blocks"]}
        for row in blocks.values():
            row.update(title="", text="", image="", url="", links=[], enabled=False)
        nav = public_links(site) if guest else []
        blocks["logo"].update(enabled=True, image=mark, url=home, links=[] if institute else nav)
        blocks["contacts"].update(enabled=True, text=data["address"], links=contacts, join=institute)
        blocks["company"].update(enabled=True, text=data["company"], links=nav if institute else [],
                                 join=not institute)
        blocks["documents"].update(enabled=True, links=documents(site))
        if guest:
            blocks["custom"].update(enabled=True, text=icons, join=True)
        if institute:
            blocks["social"].update(enabled=True, join=True, links=[link(
                "MAX", data["max"], "https://static.tildacdn.com/tild6536-3964-4863-b838-343739653233/photo.svg")])
            order = ("logo", "social", "contacts", "company", "custom", "documents", "support")
        else:
            order = ("logo", "custom", "contacts", "company", "documents", "support", "social")
        view["blocks"] = [blocks[key] for key in order]
    return result


def school_scripts(site, state, cookie_source):
    """Seed only an untouched script list. Keep the school's two controls independent."""
    if site not in SITES or state != {"revision": "", "scripts": [], "paused": False}:
        raise ValueError("Expected an empty script editor on the target school")
    marker = "/* school */ null"
    if cookie_source.count(marker) != 1:
        raise ValueError("Unexpected cookie template")
    config = {"institute": site == IOMP,
              "documents": [[item["label"], item["url"]] for item in documents(site)[-2:]]}

    def snippet(title, kind, code):
        return {"title": title, "kind": kind, "code": code, "enabled": True,
                "placement": "body", "audiences": ["guest", "learner"], "pages": []}

    rows = [snippet("Настройки cookie" if site == IOMP else "Уведомление о cookie", "js",
                    cookie_source.replace(marker, json.dumps(config, ensure_ascii=False)))]
    if site == IOMP:
        rows.append(snippet("Виджет поддержки ИОМП", "html", (
            '<script async src="https://abramova.iomp.ru/widget/tg-links-widget.js" '
            'referrerpolicy="no-referrer" data-bottom="84" data-z="2147483200"></script>')))
    return {**state, "scripts": rows}
