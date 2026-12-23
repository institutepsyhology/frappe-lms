"""Update the existing MV learner release. Run next to deploy.py on the Docker host.

Usage: python3 deploy_registry.py check|install|rollback RELEASE_DIR [--from-registry PRIOR_DIR]
The new directory holds the backend module, the template and only the new JS.
Rollback restores the learner release and leaves its own rollback files intact.
"""

import argparse
import json
from pathlib import Path
import re

import deploy as d


PREVIOUS = d.OVERLAYS / "mv-certificates-ed3eb4e1577fdd6a58fb"
PINNED = {
    d.HTML: "7a3615e73e033075e5f7e3f5a4d292d417974f7764a43581eb80b31d7dc8bffe",
    d.MODULE: "cfe3d11dd8743dd8b83bed710c4b2685f495aa5cb35ba006edfd8d9fcab618af",
    "mv-cert-e8c1d661c9b81e50.js": "e8c1d661c9b81e50d2517c41574a204ae6105eadae91fa3bce901899904ad6fc",
    "mv-cert-f6e6117c73552ef2.js": "f6e6117c73552ef2982ae167308ec20134d0c5a257d550f459d53517ddf82188",
}
PROFILE = {
    d.PREFIX + "ProfileCertificates-B-RLIXmX.js": d.PREFIX + "mv-cert-e8c1d661c9b81e50.js",
    d.PREFIX + "ProfileEditForm-B9bpFvYc.js": d.PREFIX + "mv-cert-f6e6117c73552ef2.js",
}


def verify_profile(page):
    maps = re.findall(rb'<script type="importmap">(.*?)</script>', page, re.S)
    imports = [json.loads(raw)["imports"] for raw in maps]
    d.require(sum(PROFILE.items() <= mapping.items() for mapping in imports) == 1,
              "Existing MV profile mappings changed")


def previous_release():
    files = {}
    for key, expected in PINNED.items():
        source = d.ASSETS / key if key.endswith(".js") else d.bindings(PREVIOUS)[key]
        files[key] = d.read(source)
        d.require(d.digest(files[key]) == expected, "Previous release drift: " + Path(key).name)
    return files


def registry_release(directory, previous):
    patch, files = d.package(directory)
    scripts = [key for key in files if key.endswith(".js")]
    d.require(len(scripts) == 1, "Expected only one new registry asset")
    name = scripts[0]
    d.require(name == "mv-cert-registry-" + d.digest(files[name])[:16] + ".js", "Registry JS digest mismatch")
    d.require(files[d.MODULE] != previous[d.MODULE], "Unchanged backend module")
    verify_profile(files[d.HTML])
    # Include both old scripts in the shared HTTP checks, without republishing them.
    return patch, {**previous, **files}, name


def proposed(before, patch, base=PREVIOUS):
    marker = b"\n  backend:\n"
    d.require(before.count(marker) == 1, "Unexpected backend layout")
    head, tail = before.split(marker)
    lines = tail.splitlines(keepends=True)
    end = next((i for i, line in enumerate(lines)
                if line.strip() and not line.startswith((b"    ", b"#"))), len(lines))
    for target, source in d.bindings(base).items():
        old = f"    - {source}:{target}:ro\n".encode()
        d.require(lines[:end].count(old) == 1, "Unexpected previous backend mount")
        lines[lines.index(old)] = f"    - {d.bindings(patch)[target]}:{target}:ro\n".encode()
    return head + marker + b"".join(lines)


def verify_page(active):
    page = d.fetch(d.SITE, "/lms/courses")
    verify_profile(page)
    d.require((b"mv-cert-registry-" in page) == active, "Incorrect registry rollout state")


def restart(release):
    d.restart(*release)
    verify_page(release[0] != PREVIOUS)


def deploy(action, directory, prior=None):
    profile = previous_release()
    base, old = PREVIOUS, profile
    if prior is not None:
        base, old, _ = registry_release(prior, profile)
    patch, files, name = registry_release(directory, profile)
    d.require(base != patch and all(p.resolve() == p for p in (patch, base, PREVIOUS, d.ASSETS)),
              "Unexpected overlay path")
    snapshot, candidate = patch / "compose.before.yaml", patch / "compose.after.yaml"
    live = d.read(d.COMPOSE)
    before = d.read(snapshot) if snapshot.exists() else live
    after = proposed(before, patch, base)
    d.require(live in (before, after), "Later configuration detected; refusing to overwrite it")
    active = live == after
    if active or action == "rollback":
        d.require(d.read(candidate) == after and d.read(snapshot) == before, "Invalid rollback snapshots")

    baseline = d.model(before, base)
    d.require(d.model(after, patch) == baseline, "Unrelated Compose change")
    image = baseline["services"]["backend"]["image"]
    image_id = d.run("docker", "image", "inspect", "-f", "{{.Id}}", image).decode().strip()
    d.require(image_id == d.IMAGE, "Backend image tag changed")
    releases = ((base, old), (patch, files))
    current = releases[active]
    d.verify_runtime(*current)
    if action != "rollback" or not active:
        d.verify_sites(current[1], True)
        verify_page(current[0] != PREVIOUS)
        if (d.ASSETS / name).exists():
            d.require(d.read(d.ASSETS / name) == files[name], "Registry JS collision")
    if action == "check" or active == (action == "install"):
        print("Preflight OK; registry active:", active)
        return
    if action == "install":
        patch.mkdir(mode=0o700, exist_ok=True)
        d.preserve(snapshot, before, 0o600)
        d.preserve(candidate, after, 0o600)
        for key, path in d.bindings(patch).items():
            d.preserve(path, files[key], 0o644)
        d.preserve(d.ASSETS / name, files[name], 0o644)
    target = before if active else after
    d.replace_config(live, target)
    try:
        restart(releases[not active])
    except BaseException:
        d.replace_config(target, live)
        restart(current)
        print("Previous runtime restored and verified")
        raise
    print(action, "verified on all three sites")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "install", "rollback"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--from-registry", type=Path)
    args = parser.parse_args()
    import fcntl

    with (d.RUNTIME / ".mail-47834.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(args.action, args.directory, args.from_registry)
