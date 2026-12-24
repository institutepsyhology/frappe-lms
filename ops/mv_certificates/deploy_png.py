"""Roll out PNG downloads over the verified two-school release.

Use the packaged runner on the Docker host:
    python3 -B deploy_png.py check|install|rollback RELEASE_DIR
"""

import argparse
import json
from pathlib import Path

import deploy as d
import deploy_iomp as prior
import deploy_registry as registry


BASE = d.OVERLAYS / "mv-certificates-dae7e60879783f36378c"
PROFILE_JS = "mv-cert-e8c1d661c9b81e50.js"
IOMP_JS = "mv-cert-iomp-0535105f7d0b5cf1.js"
ASSETS = {
    PROFILE_JS: "mv-cert-profile-",
    prior.MV_JS: "mv-cert-registry-",
    IOMP_JS: "mv-cert-iomp-",
}
PINNED = {
    **prior.PINNED,
    d.HTML: "9a40c683c5ce7c6809517403f8afcde2312e233a89a11f038b09176cbcc0dcfd",
    d.MODULE: "77d5b0b0d245e14ccb65d81e05f6042f8d43a3d37fc7714d08c5ba51289232fd",
    IOMP_JS: "0535105f7d0b5cf1e81bf19d15c19db517ef23698ef84f4e8d9f6aee83bae9d1",
}
# Filled by build_png.py only in the packaged runner.
RELEASE_SHA256 = {}


def previous_release(base, profiles, numbering, iomp):
    sources = d.bindings(base)
    for key in PINNED:
        if key.endswith(".js"):
            source = {prior.MV_JS: numbering, IOMP_JS: iomp}.get(key, profiles)
            sources[key] = source / key
    files = {key: d.read(path) for key, path in sources.items()}
    for key, sha in PINNED.items():
        d.require(d.digest(files[key]) == sha, "Unexpected certificate source: " + Path(key).name)
    return files


def template(original, names):
    d.require(d.digest(original) == PINNED[d.HTML] and names.keys() == ASSETS.keys(),
              "Unexpected template source or scripts")
    for old, new in names.items():
        marker = (d.PREFIX + old).encode()
        d.require(original.count(marker) == (2 if old == PROFILE_JS else 1), "Unexpected import map")
        original = original.replace(marker, (d.PREFIX + new).encode())
    return original


def manifest(files):
    return {Path(key).name: d.digest(blob) for key, blob in files.items()}


def candidate(directory, old, expected=None):
    files = {key: d.read(directory / Path(key).name) for key in (d.HTML, d.MODULE)}
    scripts = sorted(directory.glob("*.js"))
    d.require(len(scripts) == len(ASSETS), "Expected exactly three JS assets")
    names = {}
    for key, prefix in ASSETS.items():
        matches = [path for path in scripts if path.name.startswith(prefix)]
        d.require(len(matches) == 1, "Missing or duplicate asset: " + prefix)
        path = matches[0]
        blob = d.read(path)
        d.require(path.name == prefix + d.digest(blob)[:16] + ".js" and b"format=png" in blob,
                  "Unexpected PNG asset: " + path.name)
        names[key] = path.name
        files[path.name] = blob
    hashes = manifest(files)
    d.require(hashes == (RELEASE_SHA256 if expected is None else expected), "Unverified PNG package")
    d.require(files[d.HTML] == template(old[d.HTML], names), "Unexpected template changes")
    compile(files[d.MODULE], d.MODULE, "exec")
    d.require(files[d.MODULE] != old[d.MODULE] and b"image/png" in files[d.MODULE],
              "Missing PNG backend")
    stamp = d.digest(json.dumps(hashes, sort_keys=True).encode())[:20]
    print("Release", stamp, json.dumps(hashes, sort_keys=True), flush=True)
    return d.OVERLAYS / ("mv-certificates-" + stamp), {**old, **files}, tuple(names.values())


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
    old = previous_release(BASE, d.ASSETS, d.ASSETS, d.ASSETS)
    patch, files, names = candidate(directory, old)
    # Both releases use the three-map verifier in deploy_iomp.restart.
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
            if (d.ASSETS / name).exists():
                d.require(d.read(d.ASSETS / name) == files[name], "Asset collision: " + name)
    d.require(d.read(d.COMPOSE) == live, "Concurrent Compose change")
    if action == "check" or active == (action == "install"):
        print("Preflight OK; PNG active:", active)
        return

    if not active:
        patch.mkdir(mode=0o700, exist_ok=True)
        for key, path in d.bindings(patch).items():
            d.preserve(path, files[key], 0o644)
        for name in names:
            d.preserve(d.ASSETS / name, files[name], 0o644)
    # Reverse only our two mounts in live Compose, even after unrelated updates.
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
    args = parser.parse_args()
    import fcntl

    with (d.RUNTIME / ".mail-47834.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(args.action, args.directory)
