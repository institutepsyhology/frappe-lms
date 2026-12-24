"""Synthetic package and Compose checks. No live files, Docker or network."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import build_png as build
import deploy_png as release


d = release.d
prior = release.prior
PATCH = d.OVERLAYS / "png-test"
INITIAL = (f"services:\n  backend:\n    volumes:\n    - {d.PREVIOUS / '_lms.html'}:{d.HTML}:ro\n"
           "    - same:/other\n  frontend:\n    volumes:\n    - same:/other\n").encode()
BEFORE = d.proposed(INITIAL, release.BASE)
AFTER = d.proposed(INITIAL, PATCH)


def site_map(script):
    imports = {"stock": "/ordinary.js"}
    if script:
        imports.update(profile=d.PREFIX + release.PROFILE_JS, registry=d.PREFIX + script)
    return b'<script type="importmap">' + json.dumps({"imports": imports}).encode() + b"</script>"


class PackageTests(unittest.TestCase):
    def setUp(self):
        profiles, numbering, iomp = map(Path, ("profiles", "mv", "iomp"))
        self.inputs = (profiles, numbering, iomp)
        self.out = Path("out")
        self.storage = {}
        self.old = {name: ("// " + name).encode() for name in release.PINNED if name.endswith(".js")}
        self.old[d.HTML] = site_map(prior.MV_JS) + site_map(release.IOMP_JS) + site_map(None)
        self.old[d.MODULE] = b"previous = True"
        for key, blob in self.old.items():
            source = {prior.MV_JS: numbering, release.IOMP_JS: iomp}.get(key, profiles)
            if not key.endswith(".js"):
                source = iomp
            self.storage[source / Path(key).name] = blob
        for name in build.RUNNERS:
            self.storage[iomp / name] = name.encode()
        source_text = Path.read_text

        def read_text(path, encoding):
            if path.parent == build.BACKEND:
                return "mime = 'image/png'\n"
            return source_text(path, encoding=encoding)

        def assets(directory, pattern):
            return (path for path in self.storage if path.parent == directory and path.match(pattern))

        self.enterContext(patch.object(d, "read", self.storage.__getitem__))
        self.enterContext(patch.object(Path, "read_text", read_text))
        self.enterContext(patch.object(Path, "glob", assets))
        self.enterContext(patch.object(build, "RUNNERS", {n: d.digest(n.encode()) for n in build.RUNNERS}))
        self.enterContext(patch.object(release, "PINNED", {k: d.digest(v) for k, v in self.old.items()}))
        self.enterContext(patch.dict(sys.modules, {"png_ui": SimpleNamespace(adapt=lambda s: s + " format=png")}))

    def package(self):
        files, old, hashes = build.package(*self.inputs)
        self.storage.update({self.out / name: data for name, data in files.items()})
        return files, old, hashes

    def test_reproducible_build_and_school_scope(self):
        files, old, hashes = self.package()
        self.assertEqual(len(files), 9)
        self.assertEqual(build.package(*self.inputs), (files, old, hashes))
        self.assertEqual(old, self.old)
        self.assertIn(("RELEASE_SHA256 = " + json.dumps(hashes, sort_keys=True)).encode(), files["deploy_png.py"])
        with patch.object(release, "RELEASE_SHA256", hashes):
            _, active, names = release.candidate(self.out, old)
        self.assertEqual(len(names), 3)
        self.assertEqual(active[d.MODULE].count(b"image/png"), 3)
        self.assertNotIn(b"\r", active[d.MODULE])
        maps = [json.loads(raw)["imports"] for raw in prior.MAP.findall(active[d.HTML])]
        self.assertEqual(maps[0]["profile"], maps[1]["profile"])
        for index, name in enumerate(names):
            key = "profile" if index == 0 else "registry"
            self.assertEqual(maps[max(0, index - 1)][key], d.PREFIX + name)
        self.assertEqual(maps[2], {"stock": "/ordinary.js"})

    def test_source_and_runner_drift(self):
        for folder, name in zip(self.inputs, release.ASSETS):
            path = folder / name
            with self.subTest(name=name):
                self.storage[path] = b"changed"
                with self.assertRaisesRegex(ValueError, "Unexpected certificate source"):
                    build.package(*self.inputs)
                self.storage[path] = self.old[name]
        self.storage[self.inputs[2] / "deploy.py"] = b"changed"
        with self.assertRaisesRegex(ValueError, "helper"):
            build.package(*self.inputs)

    def test_reject_unpinned_or_modified_files_and_other_map_changes(self):
        _, old, hashes = self.package()
        with self.assertRaisesRegex(ValueError, "Unverified"):
            release.candidate(self.out, old)
        html = self.out / "_lms.html"
        original = self.storage[html]
        self.storage[html] = original + b"other changes"
        modified = {**hashes, html.name: d.digest(self.storage[html])}
        with self.assertRaisesRegex(ValueError, "template changes"):
            release.candidate(self.out, old, modified)
        self.storage[html] = original
        self.storage[next(self.out.glob("*.js"))] = b"// format=png changed"
        with self.assertRaisesRegex(ValueError, "asset"):
            release.candidate(self.out, old, hashes)


class RolloutTests(unittest.TestCase):
    def setUp(self):
        self.stored = {d.COMPOSE: BEFORE}
        self.old = {d.HTML: b"old html", d.MODULE: b"old module"}
        self.names = tuple(release.ASSETS)
        self.new = {d.HTML: b"new html", d.MODULE: b"new module", **{k: k.encode() for k in self.names}}
        self.restart = Mock()
        self.verify = Mock()
        model = {"services": {"backend": {"image": "pinned"}}}

        def swap(old, new):
            self.assertEqual(self.stored[d.COMPOSE], old)
            self.stored[d.COMPOSE] = new

        self.enterContext(patch.object(Path, "resolve", lambda p: p))
        self.enterContext(patch.object(Path, "exists", lambda p: p in self.stored))
        self.enterContext(patch.object(Path, "mkdir"))
        self.enterContext(patch.multiple(release, previous_release=Mock(return_value=self.old),
                                         candidate=Mock(return_value=(PATCH, self.new, self.names))))
        self.enterContext(patch.multiple(prior, restart=self.restart, verify_sites=self.verify))
        self.enterContext(patch.multiple(d, model=Mock(return_value=model), run=Mock(return_value=d.IMAGE.encode()),
                                         read=self.stored.__getitem__, replace_config=swap, verify_runtime=Mock(),
                                         preserve=lambda path, data, mode: self.stored.setdefault(path, data)))

    def test_idempotent_install_and_rollback_keep_unrelated_changes_and_assets(self):
        release.deploy("check", PATCH)
        self.assertEqual(self.stored, {d.COMPOSE: BEFORE})
        self.verify.assert_called_once_with(self.old, True)
        release.deploy("install", PATCH)
        release.deploy("install", PATCH)
        self.verify.assert_called_with(self.new, True)
        self.assertEqual(self.stored[d.COMPOSE], AFTER)
        self.stored[d.COMPOSE] += b"# unrelated\n"
        release.deploy("rollback", PATCH)
        release.deploy("rollback", PATCH)
        self.assertEqual(self.stored[d.COMPOSE], BEFORE + b"# unrelated\n")
        self.assertEqual([p.name for p in self.stored if p.parent == d.ASSETS], list(self.names))
        self.assertEqual(self.restart.call_args_list, [call(PATCH, self.new), call(release.BASE, self.old)])

    def test_failed_restart_restores_prior_version(self):
        self.restart.side_effect = [ValueError("health"), None]
        with self.assertRaisesRegex(ValueError, "health"):
            release.deploy("install", PATCH)
        self.assertEqual(self.stored[d.COMPOSE], BEFORE)
        self.restart.assert_called_with(release.BASE, self.old)

    def test_collision_or_drift_rejected_before_changes(self):
        for name in self.names:
            self.stored[d.ASSETS / name] = b"conflict"
            with self.assertRaisesRegex(ValueError, "collision"):
                release.deploy("install", PATCH)
            del self.stored[d.ASSETS / name]
        self.assertEqual(self.stored, {d.COMPOSE: BEFORE})
        self.stored[d.COMPOSE] = INITIAL
        with self.assertRaisesRegex(ValueError, "mount"):
            release.deploy("install", PATCH)
        self.restart.assert_not_called()


if __name__ == "__main__":
    unittest.main()
