"""Local checks for the isolated IOMP release, without Docker or network."""

import json
from pathlib import Path
import unittest
from unittest.mock import Mock, call, patch

import build_iomp as build
import deploy_iomp as release


d = release.d
OLD_SCRIPT = "Нумерация МВ. Школа МВ.".encode()
ASSET = "mv-cert-iomp-" + d.digest(OLD_SCRIPT.replace("МВ".encode(), "ИОМП".encode()))[:16] + ".js"
PROFILE_JS = "mv-cert-profile.js"
PROFILE = {d.PREFIX + "Profile.js": d.PREFIX + PROFILE_JS}
STOCK = {d.PREFIX + "index.js": d.PREFIX + "school-index.js"}
MV = {**STOCK, **PROFILE, d.PREFIX + "Participants.js": d.PREFIX + release.MV_JS}
IOMP = {**STOCK, **PROFILE, d.PREFIX + "Participants.js": d.PREFIX + ASSET}


def script(mapping):
    data = json.dumps({"imports": mapping}, separators=(",", ":")).encode()
    return b'<script type="importmap">' + data + b'</script>'


OLD_HTML = (b"{% if boot.site_name == 'my-lk.mastervision.su' %}" + script(MV) + b"{% else %}"
            + script(STOCK) + b"{% endif %}")
NEW_HTML = OLD_HTML.replace(b"{% else %}", b"{% elif boot.site_name == 'my-lk.iomp.ru' %}"
                            + script(IOMP) + b"{% else %}")
OLD = {d.HTML: OLD_HTML, d.MODULE: b"old = True", release.MV_JS: OLD_SCRIPT, PROFILE_JS: b"profile"}
NEW = {d.HTML: NEW_HTML, d.MODULE: b"site = 'my-lk.iomp.ru'", ASSET: "Нумерация ИОМП. Школа ИОМП.".encode()}
PINNED = {key: d.digest(data) for key, data in OLD.items()}
PATCH = d.OVERLAYS / "iomp-test"
INITIAL = (f"services:\n  backend:\n    volumes:\n    - {d.PREVIOUS / '_lms.html'}:{d.HTML}:ro\n"
           "    - stable:/unrelated\n  frontend:\n    volumes:\n    - stable:/unrelated\n").encode()
BEFORE = d.proposed(INITIAL, release.BASE)
AFTER = d.proposed(INITIAL, PATCH)


class IompTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(release, "PINNED", PINNED))
        self.enterContext(patch.object(release, "RELEASE_SHA256",
                                       {Path(k).name: d.digest(v) for k, v in NEW.items()}))

    def test_build_changes_only_the_iomp_labels_and_map(self):
        files = {release.MV_JS: OLD_SCRIPT, "_lms.html": OLD_HTML, "mv_certificates.py": NEW[d.MODULE]}
        read = build.build_admin.text
        fragment = "def inflect_person(name):\n    return name\n"
        def source(path):
            return fragment if path.name == "iomp_inflect.py" else read(path)
        with patch.object(release, "previous_release", return_value=OLD), \
                patch.object(build.build_admin, "package", side_effect=lambda *_: dict(files)), \
                patch.object(build.build_admin, "text", side_effect=source), \
                patch.object(build.iomp_registry, "adapt", side_effect=lambda script: script) as adapt, \
                patch.object(build, "RUNNERS", {}):
            result, _ = build.package(None, None, None)
            self.assertEqual(result[ASSET], NEW[ASSET])
            self.assertEqual(result["_lms.html"], NEW_HTML)
            self.assertNotIn(release.MV_JS, result)
            adapt.assert_called_once_with(NEW[ASSET].decode("utf-8"))
            self.assertEqual(result["mv_certificates.py"], NEW[d.MODULE] + b"\n\n" + fragment.encode())
            self.assertNotIn("iomp_inflect.py", result)
            pins = json.dumps(build.artifact_hashes(result), sort_keys=True)
            self.assertIn(("RELEASE_SHA256 = " + pins).encode(), result["deploy_iomp.py"])
            adapt.side_effect = lambda script: script + "\n// IOMP-specific editor"
            changed, _ = build.package(None, None, None)
            filename = next(k for k in changed if k.endswith(".js"))
            self.assertNotEqual(filename, ASSET)
            self.assertEqual(changed["_lms.html"].replace(filename.encode(), ASSET.encode()), NEW_HTML)
            self.assertNotEqual(result["deploy_iomp.py"], changed["deploy_iomp.py"])
            files[release.MV_JS] += b"changed"
            with self.assertRaisesRegex(ValueError, "Local UI"):
                build.package(None, None, None)

    def test_unexpected_release_sources_are_rejected(self):
        with self.assertRaises(ValueError):
            release.iomp_html(OLD_HTML + b"changed", ASSET)
        for key in NEW:
            with patch.object(d, "package", return_value=(PATCH, {**NEW, key: b"bad"})):
                with self.assertRaises(ValueError):
                    release.candidate(PATCH, OLD)

    def test_three_host_checks_distinguish_both_registries_and_stock_site(self):
        assets = {**OLD, **NEW}
        maps = {host: STOCK for host in d.SITES}
        maps[d.SITE] = MV

        def fetch(host, address):
            if address == "/api/method/ping":
                return b'{"message":"pong"}'
            if address == "/lms/courses":
                return script(maps[host]) + b'<script type="module"></script>'
            return assets[address[len(d.PREFIX):]]

        with patch.object(d, "fetch", side_effect=fetch):
            release.verify_sites(OLD, False)
            maps[release.IOMP] = IOMP
            release.verify_sites({**OLD, **NEW}, True)
            for host, wrong in ((release.IOMP, MV), (d.SITE, IOMP), ("my-lk.mv-centr.ru", IOMP)):
                with patch.dict(maps, {host: wrong}), self.assertRaisesRegex(ValueError, "import map"):
                    release.verify_sites({**OLD, **NEW}, True)
            assets[ASSET] = b"bad asset"
            with self.assertRaisesRegex(ValueError, "Wrong JS"):
                release.verify_sites({**OLD, **NEW}, True)

    def test_transition_requires_both_exact_sources_and_an_unchanged_compose_model(self):
        config = {"services": {"backend": {"image": "pinned"}}}
        with patch.object(d, "model", return_value=config), patch.object(d, "run", return_value=d.IMAGE.encode()):
            self.assertEqual(release.transition(BEFORE, PATCH), (False, AFTER))
            self.assertEqual(release.transition(AFTER, PATCH), (True, BEFORE))
            for wrong in (INITIAL, BEFORE.replace(b":ro", b":rw", 1), BEFORE.replace(b"_lms.html", b"other")):
                with self.assertRaises(ValueError):
                    release.transition(wrong, PATCH)
        with patch.object(d, "model", side_effect=[config, {**config, "changed": True}]):
            with self.assertRaisesRegex(ValueError, "Unrelated"):
                release.transition(BEFORE, PATCH)

    def setup_runtime(self):
        stored = {d.COMPOSE: BEFORE}
        model = {"services": {"backend": {"image": "pinned"}}}
        restart = Mock()

        def swap(old, new):
            self.assertEqual(stored[d.COMPOSE], old)
            stored[d.COMPOSE] = new

        self.enterContext(patch.object(Path, "resolve", lambda p: p))
        self.enterContext(patch.object(Path, "exists", lambda p: p in stored))
        self.enterContext(patch.object(Path, "mkdir"))
        self.enterContext(patch.multiple(release, previous_release=Mock(return_value=OLD),
                                         verify_sites=Mock(), restart=restart))
        self.enterContext(patch.multiple(d, package=Mock(return_value=(PATCH, NEW)), read=stored.__getitem__,
                                         model=Mock(return_value=model), run=Mock(return_value=d.IMAGE.encode()),
                                         verify_runtime=Mock(), replace_config=swap,
                                         preserve=lambda path, data, mode: stored.setdefault(path, data)))
        return stored, restart

    def test_repeated_update_and_rollback_preserve_newer_unrelated_configuration(self):
        stored, restart = self.setup_runtime()
        release.deploy("check", PATCH)
        self.assertEqual(stored, {d.COMPOSE: BEFORE})
        release.deploy("install", PATCH)
        release.deploy("install", PATCH)
        self.assertEqual(stored[d.COMPOSE], AFTER)
        self.assertEqual([p for p in stored if p.parent == d.ASSETS], [d.ASSETS / ASSET])
        stored[d.COMPOSE] += b"# unrelated change\n"
        release.deploy("rollback", PATCH)
        release.deploy("rollback", PATCH)
        self.assertEqual(stored[d.COMPOSE], BEFORE + b"# unrelated change\n")
        self.assertEqual(restart.call_args_list, [call(PATCH, {**OLD, **NEW}), call(release.BASE, OLD)])

    def test_failed_health_restores_previous_running_release(self):
        stored, restart = self.setup_runtime()
        restart.side_effect = [ValueError("health"), None]
        with self.assertRaisesRegex(ValueError, "health"):
            release.deploy("install", PATCH)
        self.assertEqual(stored[d.COMPOSE], BEFORE)
        restart.assert_called_with(release.BASE, OLD)

    def test_asset_collision_leaves_configuration_untouched(self):
        stored, restart = self.setup_runtime()
        stored[d.ASSETS / ASSET] = b"changed"
        with self.assertRaisesRegex(ValueError, "collision"):
            release.deploy("install", PATCH)
        self.assertEqual(stored[d.COMPOSE], BEFORE)
        restart.assert_not_called()


if __name__ == "__main__":
    unittest.main()
