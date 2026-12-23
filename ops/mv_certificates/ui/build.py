"""Build the MV-only component for the audited LMS production release."""

import argparse
import hashlib
import json
import re
from pathlib import Path


ASSETS = "/assets/lms/frontend/assets/"
PROFILE = "ProfileCertificates-B-RLIXmX.js"
PROFILE_SHA256 = "81ce8dfe061e40e5a1c1f3825a23f5d26a340a61f84d31ed9e308a76dc47efda"
FORM = "ProfileEditForm-B9bpFvYc.js"
FORM_SHA256 = "cda7bd94c2d2c8814e1b99bcd63f27d60c2087c3499702b70f2d8e17dce60d86"
INDEX = "index-CJqLr70B.js"


def replace_once(js, before, after):
    if js.count(before) != 1:
        raise ValueError("Unexpected form structure. Review the production release.")
    return js.replace(before, after)


def edit_form(source):
    original = (source / FORM).read_text("utf-8").strip()
    if hashlib.sha256(original.encode()).hexdigest() != FORM_SHA256:
        raise ValueError("Changed profile editor. Review the new release before building.")
    # Keep the school's permission gate, language handling, forms and navigation.
    marker = 'l=B({first_name:'
    setup = (
        'mvField=mvMiddleName({ref:A,watch:h,account:()=>'
        '!u.value&&!g.profile?.loading&&s.value?.name===y.data?.name?(s.value?.name||""):""}),'
    )
    js = replace_once(original, marker, setup + marker)
    js = replace_once(js, 'user_image:l.image||null,...l}', 'user_image:l.image||null,...l,...mvField.fields()}')
    js = replace_once(js, '[_.value?', '[(_.value||mvField.changed())?')
    next_field = 't(n(i),{modelValue:l.headline'
    control = 't(n(i),mvField.control(),null,8,["modelValue","disabled","placeholder"]),'
    js = replace_once(js, next_field, control + next_field)
    return js + "\n" + Path(__file__).with_name("middle_name.mjs").read_text("utf-8")


def build(source, out):
    # The Vite aliases imported by the component are release-specific.
    original = (source / PROFILE).read_text("utf-8").strip()
    if hashlib.sha256(original.encode()).hexdigest() != PROFILE_SHA256:
        raise ValueError("Changed certificate component. Review the new release before building.")
    html = (source / "_lms.html").read_text("utf-8")
    maps = list(re.finditer(r'<script type="importmap">(.*?)</script>', html, re.S))
    if len(maps) != 1:
        raise ValueError("Expected one original school import map.")
    match = maps[0]
    mapping = json.loads(match[1])
    imports = mapping["imports"]
    if any(ASSETS + key in imports for key in (PROFILE, FORM)) or not imports.get(
        ASSETS + INDEX, ""
    ).startswith(ASSETS + "school-index-"):
        raise ValueError("Unexpected import map. Use the unmodified school release.")
    if out.resolve() == source.resolve():
        raise ValueError("Keep the original input separate from the build.")

    certificates = Path(__file__).with_name("certificates.mjs").read_text("utf-8")
    components = {PROFILE: certificates, FORM: edit_form(source)}
    out.mkdir(parents=True, exist_ok=True)
    for original_name, code in components.items():
        js = code.encode()
        name = "mv-cert-" + hashlib.sha256(js).hexdigest()[:16] + ".js"
        imports[ASSETS + original_name] = ASSETS + name
        (out / name).write_bytes(js)
        print(name)
    scoped = json.dumps(mapping, separators=(",", ":")).replace("<", r"\u003c")
    section = (
        "{% if boot.site_name == 'my-lk.mastervision.su' %}"
        f'<script type="importmap">{scoped}</script>'
        "{% else %}" + match[0] + "{% endif %}"
    )
    (out / "_lms.html").write_bytes((html[:match.start()] + section + html[match.end():]).encode())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input_dir", type=Path)
    cli.add_argument("output_dir", type=Path)
    args = cli.parse_args()
    build(args.input_dir, args.output_dir)
