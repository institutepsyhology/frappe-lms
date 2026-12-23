"""Add IOMP to the pinned MV certificate release on the Docker host.

Run with deploy.py and deploy_registry.py beside this file:
    python3 -B deploy_iomp.py check|install|rollback RELEASE_DIR

Only two read-only HTTP backend mounts are switched. A rollback reverses
those exact mounts in the current Compose file and retains immutable assets.
This script does not create or import any site records.
"""

import argparse
import json
from pathlib import Path
import re
import subprocess
import time

import deploy as d
import deploy_registry as registry


BASE = d.OVERLAYS / "mv-certificates-cb8c9d204b3e697fb45c"
# build_iomp.py pins both customized artifacts in the packaged runner. The
# deployment host does not need the UI adapter or separate inflection module.
RELEASE_SHA256 = {}
IOMP = "my-lk.iomp.ru"
MV_JS = "mv-cert-registry-0b8c6db3f81fb6b7.js"
PINNED = {
    d.HTML: "d59bd5e4e412ba6fcc71527ad2d5de1eed4f02854ab1061d7ad6b750e94c3423",
    d.MODULE: "5db9ead242c482dd9b019234dcf1d6fe7f36957e46981aa69bf3a3cefcfc93b9",
    MV_JS: "0b8c6db3f81fb6b786d9b96774e43e6e7d241f0a57546d159d7ff05090f1037a",
    **{key: value for key, value in registry.PINNED.items() if key.endswith(".js")},
}
MAP = re.compile(rb'<script type="importmap">(.*?)</script>', re.S)


def previous_release(base, assets, profiles=None):
    files = {}
    for key, sha in PINNED.items():
        if key.endswith(".js"):
            source = (assets if key == MV_JS or profiles is None else profiles) / key
        else:
            source = d.bindings(base)[key]
        files[key] = d.read(source)
        d.require(d.digest(files[key]) == sha, "Unexpected MV source: " + source.name)
    return files


def iomp_html(original, name):
    d.require(d.digest(original) == PINNED[d.HTML], "Unexpected MV template")
    mv, fallback = MAP.finditer(original)
    d.require(original[mv.end():fallback.start()] == b"{% else %}" and
              mv[0].count(MV_JS.encode()) == 1, "Unexpected site switch")
    school = ("{% elif boot.site_name == '" + IOMP + "' %}").encode()
    return original[:mv.end()] + school + mv[0].replace(MV_JS.encode(), name.encode()) + original[mv.end():]


def candidate(directory, old, expected=None):
    patch, files = d.package(directory)
    approved = RELEASE_SHA256 if expected is None else expected
    d.require(approved == {Path(key).name: d.digest(data) for key, data in files.items()},
              "Unverified package. Use the deploy_iomp.py from the matching build")
    name = "mv-cert-iomp-" + d.digest(next(data for key, data in files.items() if key.endswith(".js")))[:16] + ".js"
    d.require(files.keys() == {d.MODULE, d.HTML, name}, "Unexpected IOMP registry asset")
    d.require(files[d.HTML] == iomp_html(old[d.HTML], name), "Unexpected template changes")
    d.require(files[d.MODULE] != old[d.MODULE] and IOMP.encode() in files[d.MODULE],
              "Missing IOMP backend")
    return patch, {**old, **files}, name


def verify_sites(files, active):
    maps = MAP.findall(files[d.HTML])
    d.require(len(maps) == (3 if active else 2), "Unexpected site import maps")
    for host in d.SITES:
        pong = json.loads(d.fetch(host, "/api/method/ping"))
        d.require(pong.get("message") == "pong", host + " is down")
        page = d.fetch(host, "/lms/courses")
        current = MAP.findall(page)
        expected = maps[0] if host == d.SITE else maps[1] if active and host == IOMP else maps[-1]
        d.require(b'type="module"' in page and len(current) == 1 and json.loads(current[0]) == json.loads(expected),
                  "Wrong LMS import map on " + host)
        for address in json.loads(expected)["imports"].values():
            if address.startswith(d.PREFIX + "mv-cert-"):
                name = address[len(d.PREFIX):]
                d.require(name in files and d.fetch(host, address) == files[name], "Wrong JS on " + host)


def restart(patch, files):
    d.run(*d.DOCKER, "up", "-d", "--no-deps", "--pull", "never", "--no-build", "backend")
    d.verify_runtime(patch, files)
    for attempt in range(18):
        try:
            verify_sites(files, patch != BASE)
            return
        except (ValueError, subprocess.CalledProcessError):
            if attempt == 17:
                raise
            time.sleep(2)


def transition(live, patch):
    # Derive the inverse from the live file. Never restore stale Compose bytes
    # over unrelated runtime settings added after the certificate release.
    active = str(d.bindings(patch)[d.HTML]).encode() in live
    current, other = (patch, BASE) if active else (BASE, patch)
    target = registry.proposed(live, other, current)
    d.require(registry.proposed(target, current, other) == live, "Irreversible mount change")
    model = d.model(live, current)
    d.require(d.model(target, other) == model, "Unrelated Compose change")
    image = model["services"]["backend"]["image"]
    image_id = d.run("docker", "image", "inspect", "-f", "{{.Id}}", image).decode().strip()
    d.require(image_id == d.IMAGE, "Backend image changed")
    return active, target


def deploy(action, directory):
    old = previous_release(BASE, d.ASSETS)
    patch, files, name = candidate(directory, old)
    d.require(patch != BASE and all(p.resolve() == p for p in (BASE, patch, d.ASSETS)),
              "Unexpected overlay path")
    live = d.read(d.COMPOSE)
    active, target = transition(live, patch)
    releases = ((BASE, old), (patch, files))
    current = releases[active]
    d.verify_runtime(*current)
    if action != "rollback" or not active:
        verify_sites(current[1], active)
        if (d.ASSETS / name).exists():
            d.require(d.read(d.ASSETS / name) == files[name], "IOMP asset collision")
    d.require(d.read(d.COMPOSE) == live, "Concurrent Compose change")
    if action == "check" or active == (action == "install"):
        print("Preflight OK; IOMP active:", active)
        return

    if not active:
        patch.mkdir(mode=0o700, exist_ok=True)
        for key, path in d.bindings(patch).items():
            d.preserve(path, files[key], 0o644)
        d.preserve(d.ASSETS / name, files[name], 0o644)
    # Keep an immutable private snapshot of each distinct before/after pair.
    before, after = (target, live) if active else (live, target)
    stamp = "compose." + d.digest(before)[:20]
    d.preserve(patch / (stamp + ".before.yaml"), before, 0o600)
    d.preserve(patch / (stamp + ".after.yaml"), after, 0o600)
    d.replace_config(live, target)
    try:
        restart(*releases[not active])
    except BaseException:
        d.replace_config(target, live)
        restart(*current)
        print("Previous runtime restored and verified")
        raise
    print(action, "verified on all three sites")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "install", "rollback"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    import fcntl

    with (d.RUNTIME / ".mail-47834.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(args.action, args.directory)
