"""Run on the Docker host: python3 deploy.py check|install|rollback RELEASE_DIR.

Keep the same release input directory for rollback. Only the HTTP backend is
recreated. Immutable JS files stay available to already open browser tabs.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import NamedTemporaryFile
import time


RUNTIME = Path("/opt/company-lms/runtime")
COMPOSE = RUNTIME / "compose.yaml"
OVERLAYS = RUNTIME.parent / "overlays"
PREVIOUS = OVERLAYS / "personal-learning-97e0f940f"
ASSETS = PREVIOUS / "frontend/assets"
IMAGE = "sha256:146c0864008b265edc80732718bb56409a548f88d397a27b1c5a5664d25eb5c6"
OLD_HTML = "aead265fa1ebe20d892a12b5cd63423ee1c51b1ebe302b40c87ffd3d6da4e2d2"
BENCH = "/home/frappe/frappe-bench/"
ROOT = BENCH + "apps/lms/lms/"
HTML = ROOT + "www/_lms.html"
MODULE = ROOT + "lms/mv_certificates.py"
PUBLIC = ROOT + "public/frontend"
PREFIX = "/assets/lms/frontend/assets/"
SITE = "my-lk.mastervision.su"
SITES = (SITE, "my-lk.mv-centr.ru", "my-lk.iomp.ru")
DOCKER = ("docker", "compose", "--profile", "jobs")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def run(*args):
    return subprocess.check_output(args, cwd=RUNTIME)


def read(path):
    require(path.is_file() and not path.is_symlink(), f"Invalid file: {path.name}")
    return path.read_bytes()


def package(directory):
    js = sorted(directory.glob("mv-cert-*.js"))
    require(len(js) in (1, 2), "Expected one or two versioned JS files")
    files = {target: read(directory / Path(target).name) for target in (HTML, MODULE)}
    compile(files[MODULE], MODULE, "exec")
    for item in js:
        require(re.fullmatch(r"mv-cert-[A-Za-z0-9_][A-Za-z0-9_.-]*\.js", item.name), "Unsafe asset name")
        files[item.name] = read(item)
        if re.fullmatch(r"mv-cert-[0-9a-f]{16}\.js", item.name):
            require(item.stem == "mv-cert-" + digest(files[item.name])[:16], "JS digest mismatch")
    require(all(files.values()) and digest(files[HTML]) != OLD_HTML, "Missing or unchanged release")
    require(any((PREFIX + p.name).encode() in files[HTML] for p in js), "Missing JS reference")
    manifest = {Path(key).name: digest(data) for key, data in files.items()}
    stamp = digest(json.dumps(manifest, sort_keys=True).encode())[:20]
    print("Release", stamp, json.dumps(manifest, sort_keys=True), flush=True)
    return OVERLAYS / ("mv-certificates-" + stamp), files


def preserve(path, blob, mode):
    """Publish without replacing an existing immutable file, even on retry."""
    if not path.exists():
        with NamedTemporaryFile(dir=path.parent) as tmp:
            os.fchmod(tmp.fileno(), mode)
            tmp.write(blob)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, path)
    require(read(path) == blob, "Conflicting file: " + path.name)


def bindings(patch):
    if patch is None:
        return {HTML: PREVIOUS / "_lms.html"}
    return {HTML: patch / "_lms.html", MODULE: patch / "mv_certificates.py"}


def proposed(before, patch):
    marker = b"\n  backend:\n"
    require(before.count(marker) == 1, "Unexpected backend layout")
    head, tail = before.split(marker)
    lines = tail.splitlines(keepends=True)
    end = next((i for i, line in enumerate(lines)
                if line.strip() and not line.startswith((b"    ", b"#"))), len(lines))
    section = lines[:end]
    anchor = b"    volumes:\n"
    require(section.count(anchor) == 1 and not any(MODULE.encode() in line for line in section),
            "Unexpected backend mounts")
    old = f"    - {bindings(None)[HTML]}:{HTML}:ro\n".encode()
    require(section.count(old) == 1, "Unexpected original template source")
    section[section.index(old)] = b"".join(
        f"    - {source}:{target}:ro\n".encode() for target, source in bindings(patch).items()
    )
    return head + marker + b"".join(section + lines[end:])


def model(blob, patch):
    with NamedTemporaryFile(dir=RUNTIME, suffix=".yaml") as f:
        f.write(blob)
        f.flush()
        result = json.loads(run(*DOCKER, "-f", f.name, "config", "--format", "json"))
    service = result["services"]["backend"]
    volumes = service["volumes"]
    for target, source in bindings(patch).items():
        matches = [v for v in volumes if v["target"] == target]
        require(len(matches) == 1 and matches[0].get("type") == "bind" and matches[0].get("read_only")
                and matches[0]["source"] == str(source), "Unexpected proposed mount")
        volumes.remove(matches[0])
    require(not any(v["target"] == MODULE for v in volumes), "Existing module override")
    return result


def fetch(host, path):
    return run("curl", "--fail", "--silent", "--show-error", "--max-time", "12",
               "--resolve", host + ":443:127.0.0.1", "https://" + host + path)


def verify_sites(files, installed):
    for host in SITES:
        require(json.loads(fetch(host, "/api/method/ping")).get("message") == "pong", host + " is down")
        page = fetch(host, "/lms/courses")
        require(b'type="module"' in page, "Missing LMS page on " + host)
        visible = installed and host == SITE
        require((b"mv-cert-" in page) == visible, "Incorrect site scope: " + host)
        if visible:
            for name, data in files.items():
                if not name.endswith(".js"):
                    continue
                path = PREFIX + name
                if path.encode() in files[HTML]:
                    require(path.encode() in page, "Missing script mapping: " + name)
                require(fetch(host, path) == data, "Wrong public asset: " + name)


def verify_runtime(patch, files):
    for svc in ("backend", "frontend"):
        cid = run(*DOCKER, "ps", "-q", svc).decode().strip()
        container = json.loads(run("docker", "inspect", cid))[0]
        require(container["Image"] == IMAGE, "Unexpected image: " + svc)
        mounts = {m["Destination"]: m for m in container["Mounts"]}
        expected = {PUBLIC: ASSETS.parent}
        if svc == "backend":
            config_hash = run(*DOCKER, "config", "--hash", svc).decode().split()[-1]
            require(container["Config"]["Labels"]["com.docker.compose.config-hash"] == config_hash,
                    "Backend configuration drift")
            expected.update(bindings(patch))
            if patch is None:
                run("docker", "exec", cid, "test", "!", "-e", MODULE)
            for target in bindings(patch):
                data = run("docker", "exec", cid, "cat", target)
                require(data == files[target] if patch else digest(data) == OLD_HTML, "Active source mismatch")
            if patch:
                run("docker", "exec", "-w", BENCH + "sites", cid, BENCH + "env/bin/python",
                    "-B", "-c", "import lms.lms.mv_certificates")
        for target, source in expected.items():
            m = mounts.get(target)
            require(m and m["Source"] == str(source) and m["Type"] == "bind" and not m["RW"],
                    "Unexpected mount on " + svc + ": " + target)


def replace_config(previous, replacement):
    with NamedTemporaryFile(dir=RUNTIME, suffix=".yaml", delete=False) as tmp:
        path = Path(tmp.name)
        try:
            tmp.write(replacement)
            tmp.flush()
            os.fsync(tmp.fileno())
            shutil.copystat(COMPOSE, path)
            require(read(COMPOSE) == previous, "Compose changed concurrently")
            os.replace(path, COMPOSE)
        finally:
            path.unlink(missing_ok=True)


def restart(patch, files):
    run(*DOCKER, "up", "-d", "--no-deps", "--pull", "never", "--no-build", "backend")
    verify_runtime(patch, files)
    for attempt in range(18):
        try:
            verify_sites(files, patch is not None)
            return
        except (ValueError, subprocess.CalledProcessError):
            if attempt == 17:
                raise
            time.sleep(2)


def deploy(action, directory):
    patch, files = package(directory)
    require(patch.resolve() == patch and ASSETS.resolve(strict=True) == ASSETS, "Unexpected overlay path")
    snapshot, candidate = patch / "compose.before.yaml", patch / "compose.after.yaml"
    live = read(COMPOSE)
    before = read(snapshot) if snapshot.exists() else live
    after = proposed(before, patch)
    require(live in (before, after), "Later configuration detected; refusing to overwrite it")
    active = live == after
    if active or action == "rollback":
        require(read(candidate) == after and read(snapshot) == before, "Invalid rollback snapshots")
    require(digest(read(bindings(None)[HTML])) == OLD_HTML, "Original template changed")
    baseline = model(before, None)
    require(model(after, patch) == baseline, "Unrelated Compose change")
    image = baseline["services"]["backend"]["image"]
    require(run("docker", "image", "inspect", "-f", "{{.Id}}", image).decode().strip() == IMAGE,
            "Backend image tag changed")
    verify_runtime(patch if active else None, files)
    if action != "rollback":
        verify_sites(files, active)
        for name, blob in files.items():
            if name.endswith(".js") and (ASSETS / name).exists():
                require(read(ASSETS / name) == blob, "Versioned JS collision")
    if action == "check" or active == (action == "install"):
        if action == "rollback":
            verify_sites(files, False)
        print("Preflight OK; active:", active)
        return
    if action == "install":
        patch.mkdir(mode=0o700, exist_ok=True)
        preserve(snapshot, before, 0o600)
        preserve(candidate, after, 0o600)
        for name, blob in files.items():
            dest = ASSETS / name if name.endswith(".js") else patch / Path(name).name
            preserve(dest, blob, 0o644)
    target = before if active else after
    replace_config(live, target)
    try:
        restart(None if active else patch, files)
    except BaseException:
        replace_config(target, live)
        restart(patch if active else None, files)
        print("Previous runtime restored and verified")
        raise
    print(action, "verified on all three sites")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "install", "rollback"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    import fcntl

    with (RUNTIME / ".mail-47834.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(args.action, args.directory)
