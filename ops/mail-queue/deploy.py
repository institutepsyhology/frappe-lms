"""Host deployment. Run python3 -B deploy.py check|install|rollback --sites A B C."""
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

from patch_queue import patch


HERE = Path(__file__).resolve().parent
RUNTIME = Path("/opt/company-lms/runtime")
COMPOSE = RUNTIME / "compose.yaml"
OVERLAYS = RUNTIME.parent / "overlays"
IMAGE = "sha256:146c0864008b265edc80732718bb56409a548f88d397a27b1c5a5664d25eb5c6"
ORIGINAL = "ac42eb9ce537fc48be413daf03265f48bcd16c0bda273bc9bbea0824fd5cd80b"
SOURCE = "ec207ed0842ef71ebe12203f63b01f3798f12490213aeb6811a003811273f6b0"
BENCH = "/home/frappe/frappe-bench/"
MODULE = BENCH + "apps/lms/lms/lms/mail_open.py"
QUEUE = BENCH + "apps/frappe/frappe/email/doctype/email_queue/email_queue.py"
SERVICES = ("backend", "queue-short", "queue-long", "scheduler")
DOCKER = ("docker", "compose", "--profile", "jobs")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def read(path):
    require(path.is_file() and not path.is_symlink(), "Invalid file " + path.name)
    return path.read_bytes()


def run(*args, data=None):
    return subprocess.check_output(args, cwd=RUNTIME, input=data, timeout=150)


def preserve(path, blob, mode):
    if not path.exists():
        with NamedTemporaryFile(dir=path.parent) as tmp:
            os.fchmod(tmp.fileno(), mode)
            tmp.write(blob)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, path)
    require(read(path) == blob, "Conflicting file " + path.name)


def replace_config(previous, replacement):
    with NamedTemporaryFile(dir=RUNTIME, suffix=".yaml", delete=False) as tmp:
        path = Path(tmp.name)
        try:
            tmp.write(replacement)
            tmp.flush()
            os.fsync(tmp.fileno())
            shutil.copystat(COMPOSE, path)
            require(read(COMPOSE) == previous, "Concurrent Compose change")
            os.replace(path, COMPOSE)
        finally:
            path.unlink(missing_ok=True)


def bindings(directory):
    return {t: directory / Path(t).name for t in (MODULE, QUEUE)}


def proposed(before, directory):
    delta = b"".join(f"    - {p}:{t}:ro\n".encode() for t, p in bindings(directory).items())
    out = before
    for svc in SERVICES:
        marker = f"\n  {svc}:\n".encode()
        require(out.count(marker) == 1, "Unexpected service layout " + svc)
        head, tail = out.split(marker)
        lines = tail.splitlines(keepends=True)
        end = next((i for i, s in enumerate(lines) if s.strip() and not s.startswith((b"    ", b"#"))),
                   len(lines))
        anchor = b"    volumes:\n"
        require(lines[:end].count(anchor) == 1, "Unexpected volume layout " + svc)
        lines.insert(lines.index(anchor) + 1, delta)
        out = head + marker + b"".join(lines)
    return out


def model(blob, directory):
    with NamedTemporaryFile(dir=RUNTIME, suffix=".yaml") as tmp:
        tmp.write(blob)
        tmp.flush()
        result = json.loads(run(*DOCKER, "-f", tmp.name, "config", "--format", "json"))
    for svc in SERVICES:
        obj = result["services"][svc]
        require(run("docker", "image", "inspect", "-f", "{{.Id}}", obj["image"]).decode().strip() == IMAGE,
                "Unexpected configured image " + svc)
        vols = obj["volumes"]
        for target in (MODULE, QUEUE):
            found = [v for v in vols if v["target"] == target]
            require(len(found) == int(bool(directory)), "Unexpected mount count " + svc)
            if directory:
                vol = found[0]
                require(vol.get("type") == "bind" and vol.get("read_only")
                        and vol["source"] == str(bindings(directory)[target]), "Unexpected mount " + svc)
                vols.remove(vol)
    return result


def runtime(svc, directory, files):
    cid = run(*DOCKER, "ps", "-q", svc).decode().strip()
    require(bool(re.fullmatch(r"[a-f0-9]{12,64}", cid)), "Missing service " + svc)
    container = json.loads(run("docker", "inspect", cid))[0]
    require(container["Image"] == IMAGE and container["State"]["Running"], "Image or state drift " + svc)
    expected = run(*DOCKER, "config", "--hash", svc).decode().split()[-1]
    require(container["Config"]["Labels"]["com.docker.compose.config-hash"] == expected,
            "Compose drift " + svc)
    mounts = {m["Destination"]: m for m in container["Mounts"]}
    if directory:
        for target, source in bindings(directory).items():
            m = mounts.get(target)
            require(m and m["Source"] == str(source) and m["Type"] == "bind" and not m["RW"],
                    "Incorrect bind mount " + svc)
            require(run("docker", "exec", cid, "cat", target) == files[target], "Wrong module " + svc)
    else:
        require(MODULE not in mounts and QUEUE not in mounts, "Unexpected old mount " + svc)
        run("docker", "exec", cid, "test", "!", "-e", MODULE)
        require(digest(run("docker", "exec", cid, "cat", QUEUE)) == SOURCE, "Original queue changed " + svc)
    imports = "import frappe; import frappe.email.doctype.email_queue.email_queue"
    if directory:
        imports += "; import lms.lms.mail_open"
    run("docker", "exec", "-w", BENCH + "sites", cid, BENCH + "env/bin/python", "-B", "-c", imports)
    return cid


def ping(sites, retries=1):
    for attempt in range(retries):
        try:
            for host in sites:
                reply = run("curl", "--noproxy", "*", "--fail", "--silent", "--max-time", "8",
                            "--resolve", host + ":443:127.0.0.1", "https://" + host + "/api/method/ping")
                require(json.loads(reply).get("message") == "pong", "Unhealthy site " + host)
            return
        except (ValueError, subprocess.CalledProcessError):
            if attempt + 1 == retries:
                raise
            time.sleep(2)


def switch(directory, files, sites):
    for svc in SERVICES:
        run(*DOCKER, "up", "-d", "--no-deps", "--pull", "never", "--no-build", svc)
        if svc == "backend":
            ping(sites, 18)
        runtime(svc, directory, files)
        print(svc, "verified", flush=True)
    ping(sites)


def deploy(action, sites):
    require(len(set(sites)) == 3 and all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*\.[a-zA-Z]+", host)
                                        for host in sites), "Supply three distinct host names")
    live = read(COMPOSE)
    module = read(HERE / "mail_open.py")
    stamp = digest(module + read(HERE / "patch_queue.py") + SOURCE.encode())[:20]
    directory = OVERLAYS / ("mail-queue-" + stamp)
    require(directory.resolve() == directory, "Overlay path changed")
    snapshot, candidate = directory / "compose.before.yaml", directory / "compose.after.yaml"
    old_source = directory / "email_queue.before.py"
    active = digest(live) != ORIGINAL
    before = read(snapshot) if active else live
    require(digest(before) == ORIGINAL, "Unexpected Compose baseline")
    after = proposed(before, directory)
    require(not active or live == after == read(candidate), "Refusing to overwrite later configuration")
    require(model(before, None) == model(after, directory), "Unrelated Compose change")
    if active:
        original = read(old_source)
    else:
        original = run("docker", "exec", runtime("backend", None, {}), "cat", QUEUE)
    require(digest(original) == SOURCE, "Unexpected queue source")
    files = {QUEUE: patch(original), MODULE: module}
    require(module and files[QUEUE] != original, "Empty or unchanged release")
    current = directory if active else None
    for svc in SERVICES:
        cid = runtime(svc, current, files)
        if svc == "backend":
            for code in files.values():
                run("docker", "exec", "-i", cid, BENCH + "env/bin/python", "-B", "-c",
                    "import sys; compile(sys.stdin.buffer.read(), '<candidate>', 'exec')", data=code)
    if action != "rollback" or not active:
        ping(sites)
    require(read(COMPOSE) == live, "Concurrent deployment")
    print("Release", stamp, "preflight OK, active:", active, flush=True)
    if action == "check" or active == (action == "install"):
        return
    if not active:
        directory.mkdir(mode=0o700, exist_ok=True)
        preserve(snapshot, before, 0o600)
        preserve(candidate, after, 0o600)
        preserve(old_source, original, 0o600)
        for target, dest in bindings(directory).items():
            preserve(dest, files[target], 0o644)
    desired = before if active else after
    replace_config(live, desired)
    try:
        switch(None if active else directory, files, sites)
    except BaseException:
        replace_config(desired, live)
        switch(current, files, sites)
        print("Previous runtime restored and verified", flush=True)
        raise
    print(action, "verified on all three sites")


if __name__ == "__main__":
    import fcntl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "install", "rollback"))
    parser.add_argument("--sites", nargs=3, required=True)
    args = parser.parse_args()
    with (RUNTIME / ".mail-47834.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(args.action, args.sites)
