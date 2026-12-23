"""Build an isolated IOMP registry using the verified MV numbering release.

Inputs: original profile package, production chunk directory, MV numbering
package and a separate output directory. No exports or customer data are read.
"""

import argparse
import json
from pathlib import Path
import re
import sys

import deploy_iomp as rollout


OPS = Path(__file__).resolve().parent
sys.path.insert(0, str(OPS / "ui"))
import build_admin
import iomp_registry


d = rollout.d
RUNNERS = {
    "deploy.py": "9224ac35a702a4cda8fe53b6071721661df2c04f6b21d57aa4e26d022c121181",
    "deploy_registry.py": "4c2e5b3e974fc3af342f4271234cbabce2b74947dee23371c6d6a7aee0a6518c",
}


def iomp_asset(original):
    d.require(d.digest(original) == rollout.PINNED[rollout.MV_JS], "Unexpected registry source")
    script = original.decode("utf-8")
    d.require(script.count("МВ") == 2, "Unexpected school labels")
    adapted = iomp_registry.adapt(script.replace("МВ", "ИОМП"))
    d.require(isinstance(adapted, str) and adapted.strip(), "Empty IOMP registry")
    data = adapted.replace("\r\n", "\n").encode("utf-8")
    return "mv-cert-iomp-" + d.digest(data)[:16] + ".js", data


def artifact_hashes(files):
    return {key: d.digest(value) for key, value in files.items()
            if key in ("mv_certificates.py", "_lms.html") or key.endswith(".js")}


def package(previous, production, numbering):
    old = rollout.previous_release(numbering, numbering, previous)
    files = build_admin.package(previous, production)
    for filename, digest in RUNNERS.items():
        d.require(d.digest(d.read(numbering / filename)) == digest and d.digest(files[filename]) == digest,
                  "Changed deployment helper: " + filename)
    d.require(files.get(rollout.MV_JS) == old[rollout.MV_JS] and files["_lms.html"] == old[d.HTML],
              "Local UI no longer matches the installed MV release")
    module = files["mv_certificates.py"]
    d.require(module != old[d.MODULE] and rollout.IOMP.encode() in module, "Missing dual-site backend")
    inflection = build_admin.text(build_admin.BACKEND / "iomp_inflect.py")
    d.require(re.search(r"(?m)^def inflect_person\s*\(", inflection), "Missing inflect_person function")
    files["mv_certificates.py"] = module + b"\n\n" + inflection.encode("utf-8")
    compile(files["mv_certificates.py"], "mv_certificates.py", "exec")
    name, script = iomp_asset(files.pop(rollout.MV_JS))
    files[name] = script
    files["_lms.html"] = rollout.iomp_html(old[d.HTML], name)
    runner = build_admin.text(OPS / "deploy_iomp.py")
    marker = "RELEASE_SHA256 = {}"
    d.require(runner.count(marker) == 1, "Unexpected deployment runner")
    pins = json.dumps(artifact_hashes(files), sort_keys=True)
    files["deploy_iomp.py"] = runner.replace(marker, "RELEASE_SHA256 = " + pins).encode("utf-8")
    compile(files["deploy_iomp.py"], "deploy_iomp.py", "exec")
    return files, old


def build(previous, production, numbering, output):
    d.require(not output.is_symlink() and output.resolve() not in
              {p.resolve() for p in (previous, production, numbering)}, "Use a separate output directory")
    files, old = package(previous, production, numbering)
    output.mkdir(parents=True, exist_ok=True)
    for path in output.iterdir():
        d.require(path.name in files and d.read(path) == files[path.name],
                  "Different files already exist in the output directory")
    for filename, data in files.items():
        path = output / filename
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(data)
    patch, _, name = rollout.candidate(output, old, artifact_hashes(files))
    print("Verified", patch.name, name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profiles", type=Path)
    parser.add_argument("production", type=Path)
    parser.add_argument("numbering", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.profiles, args.production, args.numbering, args.output)
