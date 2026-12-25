"""Reversible HTTP-only deployment. See README for the previous release and commands."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time

import build as b
import preview

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "mv_certificates"))
import deploy as d


CERT = d.OVERLAYS / "mv-certificates-7513115ac100d4013859"
PREVIOUS_ID = "dadcdc395b4e46b2e434"
PREVIOUS = d.OVERLAYS / ("cabinet-" + PREVIOUS_ID)
PREVIOUS_JS = ("cabinet-index-3c2418651f9af421.js", "cabinet-scripts-6efef7c1cf3e7384.js",
               "cabinet-progress-388dcee140cd5000.js",
               "cabinet-course-list-768f2f49c2193685.js", "cabinet-courses-525b1e6d11b40e18.js")
OLD = {
    b.HTML: CERT / b.HTML,
    "api.py": d.OVERLAYS / "certificate-group-scope/api.py",
    "utils.py": d.PREVIOUS / "utils.py",
}
TARGETS = {name: d.ROOT + "lms/" + name for name in ("api.py", "utils.py", b.POLICY, b.SCRIPTS)}
TARGETS[b.HTML] = d.HTML
MODULE = d.ROOT + "lms/" + b.FOOTER
MAP = re.compile(rb'<script type="importmap">(.*?)</script>', re.S)
ENTRY = re.compile(rb'<script type="module" crossorigin src="([^"]+)"></script>')
require = d.require


def mounts(patch):
    result = {target: (patch or PREVIOUS) / key for key, target in TARGETS.items()}
    if patch:
        result[MODULE] = patch / b.FOOTER
    return result


def previous_files():
    files = {key: d.read(PREVIOUS / key) for key in TARGETS}
    files.update({name: d.read(d.ASSETS / name) for name in PREVIOUS_JS})
    require(b.release_id(files) == PREVIOUS_ID, "Previous installation changed")
    return files


def change(config, patch, undo):
    before, after = (mounts(patch), mounts(None)) if undo else (mounts(None), mounts(patch))
    head, tail = config.split(b"\n  backend:\n")
    body, rest = re.split(rb"(?=\n  [a-z][\w-]*:\n)", tail, maxsplit=1)
    extra = f"    - {patch / b.FOOTER}:{MODULE}:ro\n".encode()
    require(body.count(MODULE.encode()) == int(undo), "Unexpected footer module")
    if undo:
        require(body.count(extra) == 1, "Unexpected footer mount")
        body = body.replace(extra, b"")
    for target in TARGETS.values():
        line = f"    - {before[target]}:{target}:ro\n".encode()
        require(body.count(line) == 1, "Unexpected backend mount " + target)
        replacement = f"    - {after[target]}:{target}:ro\n".encode()
        if not undo and target == d.HTML:
            replacement += extra
        body = body.replace(line, replacement)
        require(body.count(f":{target}:ro\n".encode()) == 1, "Duplicate mount " + target)
    return head + b"\n  backend:\n" + body + rest


def normalized(blob, patch):
    with NamedTemporaryFile(dir=d.RUNTIME, suffix=".yaml") as tmp:
        tmp.write(blob)
        tmp.flush()
        model = json.loads(d.run(*d.DOCKER, "-f", tmp.name, "config", "--format", "json"))
    backend = model["services"]["backend"]
    require(backend["image"] == d.IMAGE, "Unexpected backend version")
    remaining = mounts(patch)
    for vol in backend["volumes"][:]:
        if vol["target"] not in remaining:
            continue
        require(vol["type"] == "bind" and vol.get("read_only")
                and str(remaining.pop(vol["target"])) == vol["source"], "Unexpected mount")
        backend["volumes"].remove(vol)
    require(not remaining, "Missing mounts")
    return model


def runtime(patch, files):
    cid = d.run(*d.DOCKER, "ps", "-q", "backend").decode().strip()
    info = json.loads(d.run("docker", "inspect", cid))[0]
    config_hash = d.run(*d.DOCKER, "config", "--hash", "backend").decode().split()[-1]
    require(info["Image"] == d.IMAGE and info["Config"]["Labels"]["com.docker.compose.config-hash"] == config_hash,
            "Backend image or configuration changed")
    current = {m["Destination"]: m for m in info["Mounts"]}
    for path, source in {**mounts(patch), d.MODULE: CERT / "mv_certificates.py", d.PUBLIC: d.ASSETS.parent}.items():
        m = current.get(path)
        require(m and m["Type"] == "bind" and m["Source"] == str(source) and not m["RW"], "Mount mismatch " + path)
        if path in TARGETS.values() or path == MODULE:
            require(d.run("docker", "exec", cid, "cat", path) == files[source.name], "Live source mismatch")
    return cid


def verify_bench(cid, candidate=None):
    code = preview.program(candidate) if candidate else d.read(HERE / "verify_live.py")
    subprocess.run(["docker", "exec", "-i", "-w", d.BENCH + "sites", cid,
                    d.BENCH + "env/bin/python", "-B", "-"], input=code, check=True, timeout=120)


def sites(files):
    maps = MAP.findall(files[b.HTML])
    tags = ENTRY.findall(files[b.HTML])
    require(len(maps) == 3 and len(tags) == 1, "Unexpected HTML template")
    tag = tags[0]
    for pos, host in enumerate(b.SITES):
        require(json.loads(d.fetch(host, "/api/method/ping"))["message"] == "pong", "Unhealthy site")
        page = d.fetch(host, "/lms/courses")
        require(ENTRY.findall(page) == [tag] and list(map(json.loads, MAP.findall(page))) == [json.loads(maps[pos])],
                "Wrong site scripts for " + host)
        require(json.loads(maps[pos])["imports"][d.PREFIX + "index-CJqLr70B.js"] == tag.decode(), "Duplicate Vue")
        require((b".catalogue-login-button" in page) == (b".catalogue-login-button" in files[b.HTML]),
                "Login styles mismatch on " + host)
        for key, data in files.items():
            if key.endswith(".js"):
                require(d.fetch(host, d.PREFIX + key) == data, "Public asset changed")
        if b.SCRIPTS in files:
            url = "/api/method/lms.lms.cabinet_scripts."
            public = json.loads(d.fetch(host, url + "active"))["message"]
            require(isinstance(public, list) and all(set(row) == {"code", "kind", "placement", "pages"}
                                                     for row in public), "Unexpected published response")
            code = d.run("curl", "-sS", "--max-time", "12", "--resolve", host + ":443:127.0.0.1",
                         "-o", "/dev/null", "-w", "%{http_code}", "https://" + host + url + "settings")
            require(code in (b"401", b"403"), "Guest can open script settings")
        if b.FOOTER in files:
            url = "/api/method/lms.lms.cabinet_footer."
            footer = json.loads(d.fetch(host, url + "active"))["message"]
            require(set(footer) == {"main", "lesson"}, "Unexpected footer response")
            code = d.run("curl", "-sS", "--max-time", "12", "--resolve", host + ":443:127.0.0.1",
                         "-o", "/dev/null", "-w", "%{http_code}", "https://" + host + url + "settings")
            require(code in (b"401", b"403"), "Guest can open footer settings")
        menu = json.loads(d.fetch(host, "/api/method/lms.lms.api.get_sidebar_settings"))["message"]
        require(menu == [] or all(menu[key] == 0 for key in ("batches", "statistics", "jobs")),
                "Guest menu exposure on " + host)
        for method, expected in (("utils.get_batches", []), ("utils.get_batch_count", 0),
                                 ("api.get_job_opportunities", []), ("api.get_job_opportunities_count", 0)):
            require(json.loads(d.fetch(host, "/api/method/lms.lms." + method)).get("message") == expected,
                    "Unexpected guest data for " + method)
        for method in ("api.get_chart_details", "utils.get_chart_data?chart_name=New%20Signups",
                       "utils.get_course_completion_data", "cabinet_statistics.overview"):
            code = d.run("curl", "-sS", "--max-time", "12", "--resolve", host + ":443:127.0.0.1",
                         "-o", "/dev/null", "-w", "%{http_code}", "https://" + host + "/api/method/lms.lms." + method)
            require(code in (b"401", b"403"), "Guest access not denied for " + host + " " + method + " " + code.decode())
        print(host, "guest blocked for all three school APIs and personal overview", flush=True)


def restart(patch, files):
    d.run(*d.DOCKER, "up", "-d", "--no-deps", "--pull", "never", "--no-build", "backend")
    cid = runtime(patch, files)
    for attempt in range(18):
        try:
            sites(files)
            break
        except (ValueError, subprocess.CalledProcessError):
            if attempt == 17:
                raise
            time.sleep(2)
    if patch:
        verify_bench(cid)


def deploy(action, release):
    base = {key: d.read(OLD.get(key, d.ASSETS / key)) for key in b.PINS}
    files = b.assemble(base)
    require(release == b.release_id(files), "Local and server builds differ")
    patch = d.OVERLAYS / ("cabinet-" + release)
    require(patch.resolve() == patch and d.ASSETS.resolve() == d.ASSETS, "Overlay path changed")
    live = d.read(d.COMPOSE)
    active = str(patch / b.HTML).encode() in live
    target = change(live, patch, active)
    require(change(target, patch, not active) == live, "Mount change not reversible")
    prior = previous_files()
    require(all(files[name] == prior[name] for name in ("api.py", "utils.py", b.POLICY, b.SCRIPTS, *PREVIOUS_JS[2:])),
            "Existing APIs, statistics and guest catalogue must be unchanged")
    current, other = ((patch, files), (None, prior)) if active else ((None, prior), (patch, files))
    require(normalized(live, current[0]) == normalized(target, other[0]), "Unrelated configuration change")
    cid = runtime(*current)
    if action != "rollback" or not active:
        sites(current[1])
        verify_bench(cid, None if active else files)
    require(d.read(d.COMPOSE) == live, "Concurrent deployment")
    if action == "check" or active == (action == "install"):
        print("Verified release", release, "active:", active)
        return
    if not active:
        patch.mkdir(mode=0o700, exist_ok=True)
        for key, data in files.items():
            d.preserve((d.ASSETS if key.endswith(".js") else patch) / key, data, 0o644)
        stamp = "compose." + d.digest(live)[:16]
        d.preserve(patch / (stamp + ".before.yaml"), live, 0o600)
        d.preserve(patch / (stamp + ".after.yaml"), target, 0o600)
    d.replace_config(live, target)
    try:
        restart(*other)
    except BaseException:
        d.replace_config(target, live)
        restart(*current)
        print("Previous runtime restored and verified")
        raise
    print(action, "verified", release, flush=True)


if __name__ == "__main__":
    import fcntl
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("check", "install", "rollback"))
    parser.add_argument("release")
    args = parser.parse_args()
    with (d.RUNTIME / ".mail-47834.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(args.action, args.release)
