"""In-memory build and rollback checks for the certificate registry update."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import build_details as build
import deploy_details as release


d = release.d
prior = release.prior
PATCH = d.OVERLAYS / "registry-details-test"
INITIAL = (f"services:\n  backend:\n    volumes:\n    - {d.PREVIOUS / '_lms.html'}:{d.HTML}:ro\n"
           "    - same:/other\n  frontend:\n    volumes:\n    - same:/other\n").encode()
BEFORE = d.proposed(INITIAL, release.BASE)
AFTER = d.proposed(INITIAL, PATCH)


def site_map(script=None):
    imports = {"stock": "/ordinary.js"}
    if script:
        imports.update(profile=d.PREFIX + release.PROFILE_JS, editor=d.PREFIX + release.EDITOR_JS,
                       registry=d.PREFIX + script)
    return b'<script type="importmap">' + json.dumps({"imports": imports}).encode() + b"</script>"


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.profiles, self.png, self.out = map(Path, ("profiles", "png", "out"))
        self.old = {name: ("// " + name).encode() for name in release.PINNED if name.endswith(".js")}
        self.old[d.HTML] = site_map(release.MV_JS) + site_map(release.IOMP_JS) + site_map()
        self.old[d.MODULE] = b"previous = True"
        self.storage = {}
        for key, blob in self.old.items():
            path = self.profiles if key == release.EDITOR_JS else self.png
            self.storage[path / Path(key).name] = blob
        for name in build.RUNNERS:
            self.storage[self.png / name] = name.encode()
        source_text = Path.read_text

        def read_text(path, encoding):
            if path.parent == build.BACKEND:
                return f"# {path.name}\nmime = 'image/png'\n"
            return source_text(path, encoding=encoding)

        def assets(directory, pattern):
            return (path for path in self.storage if path.parent == directory and path.match(pattern))

        self.enterContext(patch.object(d, "read", self.storage.__getitem__))
        self.enterContext(patch.object(Path, "read_text", read_text))
        self.enterContext(patch.object(Path, "glob", assets))
        self.enterContext(patch.object(build, "RUNNERS", {n: d.digest(n.encode()) for n in build.RUNNERS}))
        self.enterContext(patch.object(release, "PINNED", {k: d.digest(v) for k, v in self.old.items()}))
        self.adapter = SimpleNamespace(adapt=lambda s: s + " format=png")
        self.enterContext(patch.dict(sys.modules, {"details_ui": self.adapter}))

    def package(self):
        files, old, hashes = build.package(self.profiles, self.png)
        self.storage.update({self.out / name: data for name, data in files.items()})
        return files, old, hashes

    def test_two_registries_preserve_both_profiles_and_third_school(self):
        files, old, hashes = self.package()
        self.assertEqual(self.package(), (files, old, hashes))
        self.assertEqual(len(files), 8)
        self.assertEqual(old, self.old)
        self.assertIn(("RELEASE_SHA256 = " + json.dumps(hashes, sort_keys=True)).encode(), files["deploy_details.py"])
        with patch.object(release, "RELEASE_SHA256", hashes):
            _, active, names = release.candidate(self.out, old)
        self.assertEqual(len(names), 2)
        markers = [line[2:].decode() for line in active[d.MODULE].splitlines() if line.startswith(b"# ")]
        self.assertEqual(markers, ["mv_certificates.py", "mv_certificate_admin.py", "iomp_inflect.py",
                                   "mv_certificate_details.py"])
        self.assertEqual(active[d.HTML], site_map(names[0]) + site_map(names[1]) + site_map())
        self.assertTrue(files[names[0]].startswith(self.old[release.MV_JS]))
        self.assertTrue(files[names[1]].startswith(self.old[release.IOMP_JS]))
        self.assertNotIn(release.EDITOR_JS, files)
        self.assertNotIn(release.PROFILE_JS, files)

    def test_source_or_runner_drift(self):
        for path, original in list(self.storage.items()):
            with self.subTest(name=path.name):
                self.storage[path] = b"changed"
                with self.assertRaisesRegex(ValueError, "Unexpected certificate source|Changed deployment helper"):
                    build.package(self.profiles, self.png)
                self.storage[path] = original

    def test_missing_png_controls(self):
        self.adapter.adapt = lambda src: src + " broken"
        with self.assertRaisesRegex(ValueError, "invalid registry"):
            build.package(self.profiles, self.png)

    def test_unpinned_files_other_map_changes_and_wrong_asset_names(self):
        _, old, hashes = self.package()
        with self.assertRaisesRegex(ValueError, "Unverified"):
            release.candidate(self.out, old)
        html = self.out / "_lms.html"
        original = self.storage[html]
        self.storage[html] = original.replace(site_map(), b"other")
        modified = {**hashes, html.name: d.digest(self.storage[html])}
        with self.assertRaisesRegex(ValueError, "template changes"):
            release.candidate(self.out, old, modified)
        self.storage[html] = original
        script = next(self.out.glob("*.js"))
        self.storage[script] = b"// format=png changed"
        modified = {**hashes, script.name: d.digest(self.storage[script])}
        with self.assertRaisesRegex(ValueError, "registry asset"):
            release.candidate(self.out, old, modified)


class RolloutTests(unittest.TestCase):
    def setUp(self):
        self.stored = {d.COMPOSE: BEFORE}
        self.old = {d.HTML: b"old html", d.MODULE: b"old module"}
        self.names = ("mv-cert-registry-test.js", "mv-cert-iomp-test.js")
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

    def test_concurrent_change_and_unknown_action_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown action"):
            release.deploy("other", PATCH)
        self.verify.side_effect = lambda *_: self.stored.update({d.COMPOSE: BEFORE + b"# concurrent"})
        with self.assertRaisesRegex(ValueError, "Concurrent"):
            release.deploy("install", PATCH)
        self.restart.assert_not_called()


if __name__ == "__main__":
    unittest.main()
