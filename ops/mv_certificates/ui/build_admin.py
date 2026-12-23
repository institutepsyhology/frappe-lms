"""Build the MV registry and its administration tools into one JS and one Python module.

Use deploy_registry.py with --from-registry pointing to the installed registry
package for check, install and rollback. Its files are not build inputs.
"""

import argparse
import json
from pathlib import Path
import re

import build_registry as base


d = base.d
UI = base.UI
BACKEND = base.REPO / "lms/lms"


def text(path):
    # Universal newlines keep build output identical on Linux and Windows.
    return path.read_text(encoding="utf-8")


def component(production):
    # Keep the same pinned native directory, metadata handling and Vue imports.
    script = base.component(production).decode("utf-8")
    css = text(UI / "registry.css")
    extra = text(UI / "admin.css")
    admin = text(UI / "admin.mjs")
    d.require(extra.strip() and re.search(r"\bfunction\s+mvAdmin\s*\(", admin),
              "Missing administration styles or mvAdmin function")
    d.require(not re.search(r"(?m)^\s*(?:import|export)\b", admin),
              "The administration script must share the registry imports and export")
    marker = json.dumps(css, ensure_ascii=False)
    d.require(script.count(marker) == 1, "Unexpected registry stylesheet")
    combined = json.dumps(css + "\n" + extra, ensure_ascii=False)
    return (script.replace(marker, combined) + "\n\n" + admin).encode("utf-8")


def package(previous, production):
    js = component(production)
    name = "mv-cert-registry-" + d.digest(js)[:16] + ".js"
    extension = text(BACKEND / "mv_certificate_admin.py")
    d.require(extension.strip(), "Missing administration backend")
    backend = text(BACKEND / "mv_certificates.py") + "\n\n" + extension
    files = {
        name: js,
        "_lms.html": base.template(previous, name),
        "mv_certificates.py": backend.encode("utf-8"),
        "deploy.py": text(base.OPS / "deploy.py").encode("utf-8"),
        "deploy_registry.py": text(base.OPS / "deploy_registry.py").encode("utf-8"),
    }
    for filename, data in files.items():
        d.require(b"\r" not in data, "Expected LF line endings: " + filename)
        if filename.endswith(".py"):
            compile(data, filename, "exec")
    return files


def build(previous, production, output):
    d.require(output.resolve() not in (previous.resolve(), production.resolve(), (production / "final").resolve()),
              "Use a new directory for the administration release")
    files = package(previous, production)
    output.mkdir(parents=True, exist_ok=True)
    for path in output.iterdir():
        d.require(path.name in files and d.read(path) == files[path.name],
                  "Another release already exists here. Choose a new output folder.")
    for filename, data in files.items():
        path = output / filename
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(data)
    # The production deployment reader checks the script digest, both profile
    # mappings and the backend. Its output includes the stable release ID.
    _, _, name = base.registry.registry_release(output, {d.MODULE: d.read(previous / "mv_certificates.py")})
    print(name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("production", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.previous, args.production, args.output)
