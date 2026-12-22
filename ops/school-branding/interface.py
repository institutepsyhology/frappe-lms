"""Versioned overlay for the audited LMS 2.64 web build. Run on the Docker host."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


ENTRY = "index-CJqLr70B.js"
BASE = "/assets/lms/frontend/assets/"
BACKUP = "_lms.before-school.html"
STAMP = "6f9b29eb2374a762"


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def digest(data):
    return hashlib.sha256(data).hexdigest()[:16]


def replace(text, old, new, expected=1):
    require(text.count(old) == expected, "Unrecognised build near " + old[:60])
    return text.replace(old, new)


def splice(text, start, end, replacement):
    require(text.count(start) == 1, "Unrecognised component " + start)
    i = text.index(start)
    j = text.index(end, i + len(start))
    return text[:i] + replacement + text[j:]


def examples(text, count):
    for old, new in (
        ("<p>Dear {{ member_name }},</p>\n\n<p>You have been enrolled in our upcoming batch {{ batch_name }}.</p>\n\n<p>Thanks,</p>\n<p>Frappe Learning</p>",
         "<p>Здравствуйте, {{ member_name }}!</p><p>Вы зачислены в группу «{{ batch_name }}».</p>"),
        ("Dear {{ member_name }},\n\nYou have been enrolled in our upcoming batch {{ batch_name }}.\n\nThanks,\nFrappe Learning",
         "Здравствуйте, {{ member_name }}!\n\nВы зачислены в группу «{{ batch_name }}»."),
    ):
        text = replace(text, old, new, count)
    return text


def entry(code):
    require(digest(code.encode()) == "23db56344df3fabb", "Unsupported entry asset")
    code = examples(code, 2)
    # Use the site's icon on the initial paint, before the branding RPC resolves.
    icon = 'document.querySelector("link[rel=icon]").getAttribute("href")'
    code = splice(code, "function n2t(t,e){", "const wxe=Gn(e2t,",
                  'function n2t(t,e){return R(),z("img",{src:' + icon + ',alt:""})}')
    code = replace(code, '"/assets/lms/frontend/learning.svg"', icon)
    code = replace(code, 'e.logo=s.app_logo,', 'e.logo=s.app_logo||s.banner_image,')
    code = replace(code, 're(y.__("Learning"))', 're(y.__("Личный кабинет"))')
    # Omit the lightning-bolt referral, the hosted-service prompt and vendor onboarding.
    code = splice(code, ',J(S(Jn),{text:Y.__("Powered by Frappe Learning")}', '],2),J(S(Jn),{text:S(n).isSidebarCollapsed', '')
    code = replace(code, ',Q=()=>{rv("https://frappe.io/learning")}', '')
    code = splice(code, 'X=()=>{var Y;(Y=e.data)!=null&&Y.is_system_manager&&(k=qq("learning")', ';Oe(e,async()=>', 'X=()=>{}')
    code = splice(code, 'g.value&&S(Rc)?(R(),G(S(G2t),', ':ne("",!0),', 'false?null')
    code = splice(code, '{icon:Obt,label:__("Login to Frappe Cloud")', '{icon:"lucide-log-out",label:', '')
    code = splice(code, 'async function GYe(){return await cn("frappe.client.get_single_value",', 'let ck=b3e(',
                  'async function GYe(){return false}')
    code = replace(code, 'Install Frappe Learning', 'Установить личный кабинет', 2)
    code = replace(code, 'Get the app on your device for easy access & a better experience!',
                   'Добавьте личный кабинет на главный экран устройства.')
    code = replace(code, 'Get the app on your iPhone for easy access & a better experience',
                   'Добавьте личный кабинет на экран «Домой».')
    code = replace(code, 'the course "A guide  to Frappe Learning"', 'the demonstration course')
    require('Powered by Frappe' not in code and 'Frappe Learning' not in code, "Remaining LMS label")
    return code


def persona(text):
    # Keep submitted choice identifiers intact. Do not relabel real account data.
    return (text.replace('How did you hear about Frappe Learning?', 'Как вы узнали о платформе?')
            .replace('Where will you be using Frappe Learning?', 'Где вы будете использовать платформу?')
            .replace('label:__("Already using Frappe / ERPNext")', 'label:__("Уже работаю с платформой")')
            .replace('label:__("Frappe Cloud Marketplace")', 'label:__("Каталог приложений")'))


def syntax_check(code):
    result = subprocess.run(["docker", "exec", "-i", "-u", "frappe", "company-lms-backend-1",
                             "/home/frappe/.nvm/current/bin/node", "--input-type=module", "--check"],
                            input=code.encode(), capture_output=True, timeout=20)
    require(result.returncode == 0, "Node syntax check failed: " + result.stderr[-450:].decode(errors="ignore"))


def prepare(root, desk):
    assets = root / "frontend" / "assets"
    target = root / "_lms.html"
    backup = root / BACKUP
    source = (backup if backup.exists() else target).read_bytes()
    require(digest(source) == STAMP and not target.is_symlink(), "Unexpected LMS shell")
    shell = source.decode()
    changes = {
        ENTRY: entry,
        "EmailTemplateForm-Bt-MtvsV.js": lambda c: examples(c, 1),
        "PersonaForm-BuOtVJxq.js": persona,
        "ProfileEvaluationSchedule-D-hN56DV.js": lambda c: replace(c, "Frappe, Neelkanth Business Park", "Адрес встречи"),
        "CourseDetail.vue_vue_type_script_setup_true_lang-6Ra0WNGt.js": lambda c: replace(
            c, "Selling a paid course or certificate needs the Payments app. Install it from the Frappe Marketplace, then turn on pricing here.",
            "Чтобы назначить цену курса или сертификата, установите приложение Payments."),
    }
    mapping = {}
    files = {}
    for name, transform in changes.items():
        raw = (assets / name).read_text()
        js = transform(raw)
        require(raw != js, "No change for " + name)
        syntax_check(js)
        revised = "school-" + name.split("-")[0] + "-" + digest(js.encode()) + ".js"
        mapping[BASE + name] = BASE + revised
        files[assets / revised] = js.encode()
    syntax_check(desk)
    desk_name = "school-desk-" + digest(desk.encode()) + ".js"
    files[assets / desk_name] = desk.encode()
    shell = replace(shell, 'src="' + BASE + ENTRY + '"', 'src="' + mapping[BASE + ENTRY] + '"')
    # Existing lazy chunks import the original entry. Resolve them to the same module instance.
    match = re.search(r'<script type="importmap">(.+?)</script>', shell)
    imports = json.loads(match[1])
    require(not set(imports["imports"]).intersection(mapping), "Import map collision")
    imports["imports"].update(mapping)
    shell = replace(shell, match[1], json.dumps(imports, separators=(",", ":")))
    shell, n = re.subn(r'<link\s+rel="apple-touch-startup-image"[^>]+/>', '', shell)
    require(n > 20, "Unexpected Apple startup images")
    shell = replace(shell, '/assets/lms/frontend/assets/apple-icon-180-D_n3lJOH.png', '{{ favicon | e }}')
    shell = replace(shell, '/api/method/lms.lms.api.get_pwa_manifest',
                    """{{ (favicon | replace('-192.png', '.json') | e) if favicon and favicon.startswith('/files/school-') else '/api/method/lms.lms.api.get_pwa_manifest' }}""")
    shell = replace(shell, '>Know More</a>', '>Подробнее</a>')
    require('apple-splash-' not in shell, "Unexpected splash asset")
    print("Changed modules", len(changes), "startup images removed", n,
          "desk", BASE + desk_name, "shell", digest(shell.encode()))
    return files, source, shell.encode()


def install(root, desk, mode):
    target = root / "_lms.html"
    backup = root / BACKUP
    files, source, revised = prepare(root, desk)
    current = target.read_bytes()
    require(current in (source, revised), "The shell has changed. Review before deploying.")
    for path, data in files.items():
        if path.exists():
            require(not path.is_symlink() and path.read_bytes() == data, "Asset conflict " + path.name)
        elif mode in ("stage", "apply"):
            with path.open("xb") as out:
                out.write(data)
            path.chmod(0o644)
        elif mode == "verify":
            raise RuntimeError("Missing asset " + path.name)
    if mode == "verify":
        require(current == revised and backup.read_bytes() == source, "Unexpected installed version")
    if mode not in ("apply", "rollback"):
        return
    if not backup.exists():
        with backup.open("xb") as out:
            out.write(source)
        backup.chmod(0o600)
    content = revised if mode == "apply" else source
    if current != content:
        # The live read-only file bind mount keeps the old inode after rename.
        with target.open("r+b", buffering=0) as out:
            require(out.read() == current, "Concurrent shell change")
            def write(value):
                out.seek(0)
                require(out.write(value) == len(value), "Short write")
                out.truncate()
                os.fsync(out.fileno())
            try:
                write(content)
                require(target.read_bytes() == content, "Shell verification failed")
            except BaseException:
                write(current)
                raise
    print("Active shell", digest(target.read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("mode", choices=("check", "stage", "apply", "verify", "rollback"))
    args = parser.parse_args()
    install(args.root, Path(__file__).with_name("desk.js").read_text().strip(), args.mode)
