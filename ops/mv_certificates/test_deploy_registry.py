"""Offline tests for the registry update on top of the learner release."""

import json
from pathlib import Path
import unittest
from unittest.mock import Mock, call, patch

import deploy as d
import deploy_registry as registry


BASE = (
    f"services:\n  backend:\n    volumes:\n"
    f"    - {d.PREVIOUS / '_lms.html'}:{d.HTML}:ro\n"
    "    - untouched:/somewhere\n  frontend:\n    volumes:\n    - untouched:/elsewhere\n"
).encode()
BEFORE = d.proposed(BASE, registry.PREVIOUS)
RELEASE = d.OVERLAYS / "new-registry"
AFTER = registry.proposed(BEFORE, RELEASE)
OLD_PAGE = ('<script type="importmap">' + json.dumps({"imports": registry.PROFILE}) + '</script>').encode()
OLD = {d.HTML: OLD_PAGE, d.MODULE: b"old", **{Path(k).name: b"asset" for k in registry.PROFILE.values()}}
NAME = "mv-cert-registry-" + d.digest(b"new")[:16] + ".js"
NEW = {d.MODULE: b"module", d.HTML: OLD_PAGE + (d.PREFIX + NAME).encode(), NAME: b"new"}


class RegistryTests(unittest.TestCase):
    def test_replaces_only_two_read_only_mounts(self):
        self.assertEqual(AFTER, d.proposed(BASE, RELEASE))
        self.assertEqual(AFTER.replace(str(RELEASE).encode(), str(registry.PREVIOUS).encode()), BEFORE)
        for invalid in (BASE, AFTER, BEFORE.replace(b":ro", b":rw", 1)):
            with self.assertRaises(ValueError):
                registry.proposed(invalid, RELEASE)

    def test_update_preserves_profile_release_and_replaces_both_prior_mounts(self):
        next_release = d.OVERLAYS / "corrected-registry"
        self.assertEqual(registry.proposed(AFTER, next_release, RELEASE),
                         registry.proposed(BEFORE, next_release))
        with self.assertRaises(ValueError):
            registry.proposed(BEFORE, next_release, RELEASE)

    def test_rejects_modified_asset_and_missing_profile_mappings(self):
        with patch.object(d, "package", return_value=(RELEASE, NEW)):
            _, files, name = registry.registry_release(RELEASE, OLD)
            self.assertEqual(files, {**OLD, **NEW})
            self.assertEqual(name, NAME)
        with patch.object(d, "package", return_value=(RELEASE, {**NEW, NAME: b"tampered"})):
            with self.assertRaisesRegex(ValueError, "digest"):
                registry.registry_release(RELEASE, OLD)
        for specifier in registry.PROFILE:
            with self.assertRaisesRegex(ValueError, "mappings"):
                registry.verify_profile(OLD_PAGE.replace(specifier.encode(), b"wrong"))

    def test_checks_all_four_previous_digests(self):
        self.assertEqual(len(registry.PINNED), 4)
        self.assertTrue(all(len(value) == 64 for value in registry.PINNED.values()))
        with patch.object(d, "read", return_value=b"changed"):
            with self.assertRaisesRegex(ValueError, "drift"):
                registry.previous_release()

    def simulate(self, failure):
        data = {d.COMPOSE: BEFORE}
        model = {"services": {"backend": {"image": "pinned"}}}
        restart = Mock(side_effect=[ValueError("health"), None] if failure else None)

        def swap(old, new):
            self.assertEqual(data[d.COMPOSE], old)
            data[d.COMPOSE] = new

        with patch.object(Path, "resolve", lambda p: p), \
                patch.object(Path, "exists", lambda p: p in data), patch.object(Path, "mkdir"), \
                patch.multiple(registry, previous_release=Mock(return_value=OLD),
                               verify_page=Mock(), restart=restart), \
                patch.multiple(d, package=Mock(return_value=(RELEASE, NEW)), read=data.__getitem__,
                               model=Mock(return_value=model), run=Mock(return_value=d.IMAGE.encode()),
                               verify_runtime=Mock(), verify_sites=Mock(), replace_config=swap,
                               preserve=lambda path, blob, mode: data.setdefault(path, blob)):
            registry.deploy("check", RELEASE)
            self.assertEqual(data, {d.COMPOSE: BEFORE})
            if failure:
                with self.assertRaisesRegex(ValueError, "health"):
                    registry.deploy("install", RELEASE)
            else:
                registry.deploy("install", RELEASE)
                registry.deploy("install", RELEASE)
                self.assertEqual(data[d.COMPOSE], AFTER)
                self.assertEqual(data[RELEASE / "compose.before.yaml"], BEFORE)
                self.assertEqual([p for p in data if p.parent == d.ASSETS], [d.ASSETS / NAME])
                data[d.COMPOSE] += b"# another release"
                with self.assertRaisesRegex(ValueError, "Later configuration"):
                    registry.deploy("rollback", RELEASE)
                data[d.COMPOSE] = AFTER
                registry.deploy("rollback", RELEASE)
                registry.deploy("rollback", RELEASE)
            self.assertEqual(data[d.COMPOSE], BEFORE)
            self.assertEqual(restart.call_args_list, [
                call((RELEASE, {**OLD, **NEW})), call((registry.PREVIOUS, OLD))
            ])

    def test_repeat_install_and_rollback(self):
        self.simulate(False)

    def test_automatic_rollback(self):
        self.simulate(True)


if __name__ == "__main__":
    unittest.main()
