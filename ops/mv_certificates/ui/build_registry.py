"""Build the registry from the installed MV profile release and the production LMS chunk."""

import argparse
import json
from pathlib import Path
import re
import sys


UI = Path(__file__).resolve().parent
OPS = UI.parent
REPO = OPS.parent.parent
sys.path.insert(0, str(OPS))
import deploy as d
import deploy_registry as registry


PARTICIPANTS = "CertifiedParticipants-nqXpJF0l.js"
PARTICIPANTS_SHA256 = "49ba2d1d86750983904fa9701d856410650e836ce13ff1651ed03cf1ec51d8e3"
EXPORT = b"export{he as default};"
NATIVE_META = b'W(()=>({title:__("Certified Members"),icon:z.favicon})),'
CSS_MARKER = "__REGISTRY_CSS__"


def component(production):
    original = d.read(production / PARTICIPANTS)
    d.require(d.digest(original) == PARTICIPANTS_SHA256, "Changed production participants chunk")
    native = original.rstrip()
    d.require(native.endswith(EXPORT) and native.count(EXPORT) == 1, "Unexpected native default export")
    # The wrapper owns the page title across tabs. A nested usePageMeta would
    # keep the old directory title even after its component unmounts.
    d.require(native.count(NATIVE_META) == 1, "Unexpected directory metadata")
    native = native.replace(NATIVE_META, b"")
    source = (UI / "registry.mjs").read_text(encoding="utf-8")
    css = (UI / "registry.css").read_text(encoding="utf-8")
    d.require(css.strip() and source.count(CSS_MARKER) == 1, "Expected one registry stylesheet marker")
    script = source.replace(CSS_MARKER, json.dumps(css, ensure_ascii=False))
    return native[:-len(EXPORT)] + b"const Native=he;\n" + script.encode("utf-8")


def template(previous, name):
    html = d.read(previous / "_lms.html")
    d.require(d.digest(html) == registry.PINNED[d.HTML], "Expected the installed MV profile release")
    registry.verify_profile(html)
    marker = b"""{% if boot.site_name == 'my-lk.mastervision.su' %}<script type="importmap">"""
    matches = list(re.finditer(re.escape(marker) + rb"(.*?)</script>", html, re.S))
    d.require(len(matches) == 1, "Expected exactly one MV import map")
    match = matches[0]
    mapping = json.loads(match[1])
    imports = mapping["imports"]
    key = d.PREFIX + PARTICIPANTS
    d.require(registry.PROFILE.items() <= imports.items() and key not in imports, "Unexpected MV mappings")
    imports[key] = d.PREFIX + name
    changed = json.dumps(mapping, separators=(",", ":")).replace("<", r"\u003c").encode()
    return html[:match.start(1)] + changed + html[match.end(1):]


def build(previous, production, output):
    d.require(output.resolve() not in (previous.resolve(), production.resolve()), "Use a separate output folder")
    js = component(production)
    name = "mv-cert-registry-" + d.digest(js)[:16] + ".js"
    files = {name: js, "_lms.html": template(previous, name)}
    for source in (OPS / "deploy.py", OPS / "deploy_registry.py", REPO / "lms/lms/mv_certificates.py"):
        data = source.read_text(encoding="utf-8").encode("utf-8")
        compile(data, source.name, "exec")
        files[source.name] = data
    d.require(d.digest(files["mv_certificates.py"]) != registry.PINNED[d.MODULE], "Missing registry backend")
    d.require(all(b"\r" not in data for data in files.values()), "Expected LF line endings")
    output.mkdir(parents=True, exist_ok=True)
    for path in output.iterdir():
        d.require(path.name in files and d.read(path) == files[path.name],
                  "Another release already exists here. Choose a new output folder.")
    for filename, data in files.items():
        path = output / filename
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(data)
    print(name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("production", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.previous, args.production, args.output)
