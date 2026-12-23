"""Synthetic rollout tests, without Docker, credentials or live site requests."""

import json
from pathlib import Path
import unittest
from unittest.mock import Mock, call, patch

import deploy as d


ASSET = "mv-cert-abcdef.js"
PAGE = b'<script type="module"></script>'
PAGE_MV = PAGE + (d.PREFIX + ASSET).encode()
FILES = {d.HTML: PAGE_MV, d.MODULE: b"pass", ASSET: b"js"}
RELEASE = d.OVERLAYS / "test"
BEFORE = (
    f"services:\n  backend:\n    volumes:\n"
    f"    - {d.PREVIOUS / '_lms.html'}:{d.HTML}:ro\n"
    "    - untouched:/somewhere\n  frontend:\n    volumes:\n    - untouched:/elsewhere\n"
).encode()


class DeploymentTests(unittest.TestCase):
    def test_transform_changes_only_two_backend_binds(self):
        after = d.proposed(BEFORE, RELEASE)
        self.assertIn(f"{RELEASE / 'mv_certificates.py'}:{d.MODULE}:ro".encode(), after)
        self.assertIn(f"{RELEASE / '_lms.html'}:{d.HTML}:ro".encode(), after)
        self.assertEqual(after[after.index(b"    - untouched"):], BEFORE[BEFORE.index(b"    - untouched"):])
        with self.assertRaises(ValueError):
            d.proposed(after, RELEASE)
        with self.assertRaises(ValueError):
            d.proposed(BEFORE.replace(b"personal-learning", b"other"), RELEASE)

    def test_hash_and_scope_for_three_sites(self):
        pages = {host: PAGE for host in d.SITES}
        responses = {"/api/method/ping": json.dumps({"message": "pong"}).encode(),
                     d.PREFIX + ASSET: FILES[ASSET]}
        with patch.object(d, "fetch", side_effect=lambda host, path: responses.get(path, pages[host])):
            d.verify_sites(FILES, False)
            pages[d.SITE] = PAGE_MV
            d.verify_sites(FILES, True)
            pages[d.SITES[-1]] = PAGE_MV
            with self.assertRaisesRegex(ValueError, "scope"):
                d.verify_sites(FILES, True)
            pages[d.SITES[-1]] = PAGE
            responses[d.PREFIX + ASSET] = b"wrong"
            with self.assertRaisesRegex(ValueError, "asset"):
                d.verify_sites(FILES, True)

    def simulate(self, restart):
        data = {d.COMPOSE: BEFORE, d.PREVIOUS / "_lms.html": PAGE}
        model = {"services": {"backend": {"image": "checked"}}}

        def swap(old, new):
            self.assertEqual(data[d.COMPOSE], old)
            data[d.COMPOSE] = new

        with patch.object(Path, "resolve", lambda p, **_: p), \
                patch.object(Path, "exists", lambda p: p in data), patch.object(Path, "mkdir"), \
                patch.multiple(d, package=Mock(return_value=(RELEASE, FILES)), read=data.__getitem__,
                               model=Mock(return_value=model), run=Mock(return_value=d.IMAGE.encode()),
                               OLD_HTML=d.digest(PAGE), verify_runtime=Mock(), verify_sites=Mock(),
                               replace_config=swap, restart=restart,
                               preserve=lambda path, blob, mode: data.setdefault(path, blob)):
            d.deploy("check", RELEASE)
            self.assertEqual(len(data), 2)
            if restart.side_effect:
                with self.assertRaisesRegex(ValueError, "health"):
                    d.deploy("install", RELEASE)
                self.assertEqual(data[d.COMPOSE], BEFORE)
                return
            d.deploy("install", RELEASE)
            d.deploy("install", RELEASE)
            self.assertEqual(data[d.COMPOSE], d.proposed(BEFORE, RELEASE))
            data[d.COMPOSE] += b"# another rollout"
            with self.assertRaisesRegex(ValueError, "Later configuration"):
                d.deploy("rollback", RELEASE)
            data[d.COMPOSE] = d.proposed(BEFORE, RELEASE)
            d.deploy("rollback", RELEASE)
            self.assertEqual(data[d.COMPOSE], BEFORE)

    def test_repeat_install_and_rollback(self):
        restart = Mock()
        self.simulate(restart)
        self.assertEqual(restart.call_args_list, [call(RELEASE, FILES), call(None, FILES)])

    def test_failed_health_check_restores_previous_config(self):
        restart = Mock(side_effect=[ValueError("health"), None])
        self.simulate(restart)
        self.assertEqual(restart.call_args_list, [call(RELEASE, FILES), call(None, FILES)])


if __name__ == "__main__":
    unittest.main()
