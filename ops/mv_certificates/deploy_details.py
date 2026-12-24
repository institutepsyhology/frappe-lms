"""Install the two registry components and shared HTTP backend over the PNG release.

Use the packaged runner on the Docker host after preparing both site schemas:
    python3 -B deploy_details.py check|install|rollback RELEASE_DIR

This runner never modifies database records. Rollback keeps schema additions
and immutable JS assets for browsers that already loaded a registry.
"""

import argparse
from pathlib import Path

import deploy as d
import deploy_iomp as prior
import deploy_registry as registry


BASE = d.OVERLAYS / "mv-certificates-f607466c7c42b903e53d"
PROFILE_JS = "mv-cert-profile-cbc9586791c12845.js"
EDITOR_JS = "mv-cert-f6e6117c73552ef2.js"
MV_JS = "mv-cert-registry-a16a476b4517f4e6.js"
IOMP_JS = "mv-cert-iomp-e98795ce6a54a189.js"
ASSETS = {MV_JS: "mv-cert-registry-", IOMP_JS: "mv-cert-iomp-"}
PINNED = {
    d.HTML: "a25ceaba97570df14965f4852cd22891a8543c599d368f2356cff28a13d8e63b",
    d.MODULE: "8f7a89256e687716a61d50a65c68522599843cef088cb884b820c177f620adc9",
    PROFILE_JS: "cbc9586791c128455e0c7a1ee6edc004331a25271e401d6243be4ff3fe0794e0",
    EDITOR_JS: registry.PINNED[EDITOR_JS],
    MV_JS: "a16a476b4517f4e6a12778b6ebf4310b723a5e3d5b19a743a1d280c358c6b572",
    IOMP_JS: "e98795ce6a54a189fd412c834e943612d840c08704453d9146a81966e5ad595d",
}
# Filled only in the packaged runner.
RELEASE_SHA256 = {}
INITIAL_DETAILS = d.OVERLAYS / "mv-certificates-5b9fad3097b58e63ae0d"


def from_initial_details():
    """Pin the already installed backend for the UI-only fix and its rollback."""
    global BASE, ASSETS, PINNED
    BASE = INITIAL_DETAILS
    mv = "mv-cert-registry-57136d97b50976d0.js"
    iomp = "mv-cert-iomp-489dbbcb9cb5bfb1.js"
    ASSETS = {mv: "mv-cert-registry-", iomp: "mv-cert-iomp-"}
    PINNED = {
        d.HTML: "81adc73d59368c618a5d388fbdc5d3b51d6e77faee9ace01f19ef8b224e0ad8a",
        d.MODULE: "190899c1efdb36250b2b827f567d73d4bc5d2c76a3412014d06d70d6ab236dea",
        PROFILE_JS: PINNED[PROFILE_JS], EDITOR_JS: PINNED[EDITOR_JS],
        mv: "57136d97b50976d0910844b798f8e3199641cc4d8d5e9457cf8709d5e656efaa",
        iomp: "489dbbcb9cb5bfb1842cb15400eda4854a31becfc8e8559200f56a4fb9dbdac2",
    }


def previous_release(base, profiles, png):
    sources = d.bindings(base)
    for key in PINNED:
        if key.endswith(".js"):
            sources[key] = (profiles if key == EDITOR_JS else png) / key
    files = {key: d.read(path) for key, path in sources.items()}
    for key, sha in PINNED.items():
        d.require(d.digest(files[key]) == sha, "Unexpected certificate source: " + Path(key).name)
    return files


def template(original, names):
    d.require(d.digest(original) == PINNED[d.HTML] and names.keys() == ASSETS.keys(),
              "Unexpected template source or scripts")
    for old, new in names.items():
        marker = (d.PREFIX + old).encode()
        d.require(original.count(marker) == 1, "Unexpected registry import map")
        original = original.replace(marker, (d.PREFIX + new).encode())
    return original


def manifest(files):
    return {Path(key).name: d.digest(blob) for key, blob in files.items()}


def candidate(directory, old, expected=None):
    patch, files = d.package(directory)
    d.require(manifest(files) == (RELEASE_SHA256 if expected is None else expected),
              "Unverified registry package")
    names = {}
    for key, prefix in ASSETS.items():
        matches = [name for name in files if name.startswith(prefix)]
        d.require(len(matches) == 1, "Missing or duplicate registry asset: " + prefix)
        name, = matches
        blob = files[name]
        d.require(name == prefix + d.digest(blob)[:16] + ".js" and blob != old[key] and b"format=png" in blob,
                  "Unexpected registry asset: " + name)
        names[key] = name
    d.require(files[d.HTML] == template(old[d.HTML], names), "Unexpected template changes")
    d.require((files[d.MODULE] == old[d.MODULE]) == (BASE == INITIAL_DETAILS)
              and b"image/png" in files[d.MODULE], "Unexpected backend change")
    return patch, {**old, **files}, tuple(names.values())


def transition(live, patch):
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
    d.require(action in ("check", "install", "rollback"), "Unknown action")
    old = previous_release(BASE, d.ASSETS, d.ASSETS)
    patch, files, names = candidate(directory, old)
    # Both releases use all three import maps checked by deploy_iomp.restart.
    d.require(patch not in (BASE, prior.BASE) and all(p.resolve() == p for p in (BASE, patch, d.ASSETS)),
              "Unexpected overlay path")
    live = d.read(d.COMPOSE)
    active, target = transition(live, patch)
    releases = ((BASE, old), (patch, files))
    current = releases[active]
    d.verify_runtime(*current)
    if action != "rollback" or not active:
        prior.verify_sites(current[1], True)
        for name in names:
            path = d.ASSETS / name
            if path.exists():
                d.require(d.read(path) == files[name], "Asset collision: " + name)
    d.require(d.read(d.COMPOSE) == live, "Concurrent Compose change")
    if action == "check" or active == (action == "install"):
        print("Preflight OK, registry details active:", active)
        return

    if not active:
        patch.mkdir(mode=0o700, exist_ok=True)
        for key, path in d.bindings(patch).items():
            d.preserve(path, files[key], 0o644)
        for name in names:
            d.preserve(d.ASSETS / name, files[name], 0o644)
    # Only reverse our mounts in the live configuration, preserving unrelated changes.
    before, after = (target, live) if active else (live, target)
    stamp = "compose." + d.digest(before)[:20]
    d.preserve(patch / (stamp + ".before.yaml"), before, 0o600)
    d.preserve(patch / (stamp + ".after.yaml"), after, 0o600)
    d.replace_config(live, target)
    try:
        prior.restart(*releases[not active])
    except BaseException:
        d.replace_config(target, live)
        prior.restart(*current)
        print("Previous runtime restored and verified")
        raise
    print(action, "verified on all three sites")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "install", "rollback"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--from-initial-details", action="store_true")
    args = parser.parse_args()
    if args.from_initial_details:
        from_initial_details()
    import fcntl

    with (d.RUNTIME / ".mail-47834.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(args.action, args.directory)
