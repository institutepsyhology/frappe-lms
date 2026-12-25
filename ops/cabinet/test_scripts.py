"""Offline checks for per-school snippets and the Administrator-only editor."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import gettempdir
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4


SOURCE = Path(__file__).resolve().parents[2] / "lms" / "lms"
SITES = ("my-lk.mastervision.su", "my-lk.iomp.ru", "my-lk.mv-centr.ru")


def snippet(**changes):
    return dict({
        "title": "Поддержка",
        "code": "<script>/* привет */</script>",
        "kind": "html",
        "placement": "body",
        "enabled": True,
        "audiences": ["guest"],
        "pages": ["catalog"],
    }, **changes)


def state(*scripts):
    return {"revision": "", "paused": False, "scripts": list(scripts)}


class ScriptTests(unittest.TestCase):
    def setUp(self):
        modules = {name: ModuleType(name) for name in (
            "frappe", "fcntl", "lms", "lms.lms", "lms.lms.personal_learning",
            "lms.lms.staff_policy", "lms.lms.cabinet_statistics", "lms.lms.cabinet_scripts",
        )}
        scope = patch.dict(sys.modules, modules)
        scope.start()
        self.addCleanup(scope.stop)
        self.lock = modules["fcntl"].flock = Mock()
        modules["fcntl"].LOCK_EX = 2
        self.personal = modules["lms.lms.personal_learning"].is_personal_learning = Mock(return_value=False)
        self.position = modules["lms.lms.staff_policy"].assigned_position = Mock(return_value=None)
        self.f = f = modules["frappe"]
        f.local = SimpleNamespace(response_headers={}, site=SITES[0])
        f.session = SimpleNamespace(user="Administrator")
        f.get_roles = Mock(return_value=["LMS Student"])
        f.PermissionError = PermissionError
        f.ValidationError = type("ValidationError", (Exception,), {})
        f.TimestampMismatchError = type("TimestampMismatchError", (Exception,), {})
        self.exposed = {}

        def whitelist(**kwargs):
            def register(fn):
                self.exposed[fn.__name__] = kwargs
                return fn
            return register

        f.whitelist = whitelist
        for name in ("cabinet_statistics", "cabinet_scripts"):
            path = SOURCE / (name + ".py")
            self.exposed.clear()
            exec(compile(path.read_text("utf8"), str(path), "exec"), modules["lms.lms." + name].__dict__)
        self.api = modules["lms.lms.cabinet_scripts"]
        # Use inherited ACLs on Windows so sandboxed workers retain access.
        self.root = Path(gettempdir()) / ("cabinet-test-" + uuid4().hex)
        self.root.mkdir(mode=0o777 if sys.platform == "win32" else 0o700)
        self.addCleanup(shutil.rmtree, self.root)
        for site in SITES:
            (self.root / site / "private").mkdir(parents=True)
        f.get_site_path = Mock(side_effect=lambda *parts: str(self.root.joinpath(f.local.site, *parts)))

    def test_http_contract_and_no_caller_supplied_identity(self):
        self.assertEqual(self.exposed, {
            "settings": {"methods": ["GET"]},
            "save": {"methods": ["POST"]},
            "active": {"methods": ["GET"], "allow_guest": True},
        })
        for arg in ("site", "user", "audience", "role"):
            with self.assertRaises(TypeError):
                self.api.active(**{arg: "staff"})
        self.f.session.user = "Guest"
        self.assertEqual(self.api.active(), [])
        self.assertIn("no-store", self.f.local.response_headers["Cache-Control"])

    def test_editor_denies_non_admin_and_personal_mode_before_reading_files(self):
        self.f.get_roles.return_value = list(self.api.STAFF)
        self.position.return_value = {"active": True}
        for user in ("Guest", None, "student", "manager", "Administrator"):
            self.f.session.user = user
            self.personal.return_value = user == "Administrator"
            for method, args in ((self.api.settings, ()), (self.api.save, ("invalid",))):
                self.f.local.response_headers.clear()
                with self.subTest(user=user, endpoint=method.__name__), self.assertRaises(PermissionError):
                    method(*args)
                self.assertIn("no-store", self.f.local.response_headers["Cache-Control"])
        self.f.get_site_path.assert_not_called()

    def test_unrelated_sites_rejected_before_storage(self):
        for site in ("unrelated.invalid", None):
            self.f.local.site = site
            for method, args in ((self.api.active, ()), (self.api.settings, ()), (self.api.save, (state(),))):
                with self.assertRaises(PermissionError):
                    method(*args)
        self.f.get_site_path.assert_not_called()

    def test_three_schools_store_independent_private_files(self):
        for i, site in enumerate(SITES):
            self.f.local.site = site
            self.assertEqual(self.api.settings(), state())
            new = self.api.save(json.dumps(state(snippet(code=f"/* school {i} */"))))
            self.assertTrue(new["revision"])
            path = self.root / site / "private" / "lms-site-scripts.json"
            self.assertEqual(json.loads(path.read_text("utf8")), new)
        self.f.session.user = "Guest"
        for i, site in enumerate(SITES):
            self.f.local.site = site
            self.assertEqual([row["code"] for row in self.api.active()], [f"/* school {i} */"])

    def test_published_rows_preserve_order_and_page_scope_without_drafts_or_private_fields(self):
        shared = snippet(code="/* shared */", kind="js", placement="head", audiences=["guest", "learner"], pages=[])
        guest = snippet(pages=["catalog", "courses"])
        self.api.save(state(shared, snippet(enabled=False, code="draft"), guest,
                            snippet(audiences=["staff"], code="staff-only")))
        self.f.session.user = "Guest"
        self.assertEqual(self.api.active(), [
            {"code": row["code"], "kind": row["kind"], "placement": row["placement"], "pages": row["pages"]}
            for row in (shared, guest)
        ])

    def test_session_drives_audience_and_assignment_overrides_native_roles(self):
        self.api.save(state(*(snippet(audiences=[a], code=a) for a in ("guest", "learner", "staff"))))
        cases = [
            ("Guest", [], None, True, "guest"), (None, [], None, False, "guest"),
            ("student", ["LMS Student"], None, False, "learner"),
            ("employee", [], {"active": True}, False, "staff"),
            ("employee", ["Moderator"], {"active": False}, False, "learner"),
            ("employee", ["Moderator"], {"active": True}, True, "learner"),
            ("Administrator", [], None, False, "staff"), ("Administrator", [], None, True, "learner"),
        ]
        cases.extend(("employee", [role], None, False, "staff")
                     for role in ("Moderator", "Course Creator", "Batch Evaluator", "System Manager"))
        for user, roles, position, personal, expected in cases:
            self.f.session.user = user
            self.f.get_roles.return_value = roles
            self.position.return_value = position
            self.personal.return_value = personal
            with self.subTest(user=user, roles=roles, position=position, personal=personal):
                self.assertEqual([row["code"] for row in self.api.active()], [expected])

    def test_edit_pause_resume_and_delete_last_row(self):
        saved = self.api.save(state(snippet(audiences=["staff"])))
        self.assertEqual(self.api.settings(), saved)
        self.assertEqual(self.api.active()[0]["code"], snippet()["code"])
        changed = self.api.save(dict(saved, paused=True, scripts=[snippet(audiences=["staff"], code="changed")]))
        self.assertNotEqual(changed["revision"], saved["revision"])
        self.assertEqual(self.api.active(), [])
        self.assertEqual(self.api.settings(), changed)
        resumed = self.api.save(dict(changed, paused=False))
        self.assertEqual(self.api.active()[0]["code"], "changed")
        deleted = self.api.save(dict(resumed, scripts=[]))
        self.assertEqual(self.api.active(), [])
        self.assertEqual(self.api.settings(), deleted)
        self.assertNotEqual(deleted["revision"], "")
        self.assertEqual(self.lock.call_count, 4)

    def test_stale_revision_cannot_overwrite_changes(self):
        initial = self.api.save(state(snippet()))
        tab = self.api.settings()
        current = self.api.save(dict(initial, paused=True))
        for stale in (tab, state()):
            with self.assertRaises(self.f.TimestampMismatchError):
                self.api.save(stale)
            self.assertEqual(self.api.settings(), current)

    def test_failed_file_replacement_keeps_previous_revision_and_discards_temp_file(self):
        saved = self.api.save(state(snippet()))
        directory = self.root / SITES[0] / "private"
        before = set(directory.iterdir())
        with patch.object(self.api.os, "replace", side_effect=OSError("write error")):
            with self.assertRaises(OSError):
                self.api.save(dict(saved, scripts=[]))
        self.assertEqual(self.api.settings(), saved)
        self.assertEqual(set(directory.iterdir()), before)

    def test_invalid_payloads_rejected_without_persisting(self):
        bad = ["{", None, [], {}, dict(state(), paused=1), dict(state(), revision=None),
               dict(state(), site=SITES[1]), dict(state(), scripts={}), state(None), state({}),
               state(*[snippet()] * 41)]
        for override in (dict(title=" "), dict(title="x" * 101), dict(code="x" * 100001), dict(code="\0"),
                         dict(code=1), dict(kind="php"), dict(placement="footer"), dict(enabled=1),
                         dict(audiences=[]), dict(audiences=["guest", "guest"]), dict(audiences="guest"),
                         dict(audiences=["unknown"]), dict(pages=["unknown"]), dict(pages=[{}]),
                         dict(pages=["catalog", "catalog"]), dict(site=SITES[1])):
            bad.append(state(snippet(**override)))
        for index, payload in enumerate(bad):
            with self.subTest(index=index), self.assertRaises(self.f.ValidationError):
                self.api.save(payload)
        self.lock.assert_not_called()
        self.assertEqual(self.api.settings(), state())


if __name__ == "__main__":
    unittest.main()
