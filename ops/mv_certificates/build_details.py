"""Build the MV and IOMP registry update from the profile and PNG releases."""

import argparse
import json
from pathlib import Path
import sys

import deploy_details as rollout


OPS = Path(__file__).resolve().parent
BACKEND = OPS.parent.parent / "lms/lms"
sys.path.insert(0, str(OPS / "ui"))
d = rollout.d
RUNNERS = {
    "deploy.py": "9224ac35a702a4cda8fe53b6071721661df2c04f6b21d57aa4e26d022c121181",
    "deploy_registry.py": "4c2e5b3e974fc3af342f4271234cbabce2b74947dee23371c6d6a7aee0a6518c",
    "deploy_iomp.py": "3305139082883b7b96c1326ea2fc02d8f35fad660464fb79c438f5397bc62f1a",
}
MODULES = ("mv_certificates.py", "mv_certificate_admin.py", "iomp_inflect.py", "mv_certificate_details.py")


def package(profiles, png):
    from details_ui import adapt

    old = rollout.previous_release(png, profiles, png)
    sources = [(BACKEND / name).read_text(encoding="utf-8") for name in MODULES]
    d.require(all(src.strip() for src in sources), "Missing backend source")
    module = "\n\n".join(sources)
    compile(module, "mv_certificates.py", "exec")
    files = {"mv_certificates.py": module.encode("utf-8")}
    names = {}
    for key, prefix in rollout.ASSETS.items():
        data = adapt(old[key].decode("utf-8")).encode("utf-8")
        d.require(data != old[key] and b"format=png" in data and b"\r" not in data,
                  "Unchanged or invalid registry: " + key)
        names[key] = prefix + d.digest(data)[:16] + ".js"
        files[names[key]] = data
    files["_lms.html"] = rollout.template(old[d.HTML], names)
    hashes = rollout.manifest(files)
    for name, digest in RUNNERS.items():
        files[name] = d.read(png / name)
        d.require(d.digest(files[name]) == digest, "Changed deployment helper: " + name)
    runner = (OPS / "deploy_details.py").read_text(encoding="utf-8")
    marker = "RELEASE_SHA256 = {}"
    d.require(runner.count(marker) == 1, "Unexpected deployment runner")
    runner = runner.replace(marker, "RELEASE_SHA256 = " + json.dumps(hashes, sort_keys=True))
    compile(runner, "deploy_details.py", "exec")
    files["deploy_details.py"] = runner.encode("utf-8")
    return files, old, hashes


def build(profiles, png, output):
    d.require(not output.is_symlink() and output.resolve() not in {profiles.resolve(), png.resolve()},
              "Use a separate output directory")
    files, old, hashes = package(profiles, png)
    output.mkdir(parents=True, exist_ok=True)
    for path in output.iterdir():
        d.require(path.name in files and d.read(path) == files[path.name],
                  "Different files already exist in the output directory")
    for name, data in files.items():
        path = output / name
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(data)
    patch, _, names = rollout.candidate(output, old, hashes)
    print("Verified", patch.name, *names)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profiles", type=Path)
    parser.add_argument("png", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.profiles, args.png, args.output)
