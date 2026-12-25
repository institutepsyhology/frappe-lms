"""Run the real site and audience rules against disposable footer settings."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
from tempfile import gettempdir
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import school_footers as school


SOURCE = Path(__file__).resolve().parents[2] / "lms" / "lms"
SITES = {"my-lk.mastervision.su": "Master Vision", "my-lk.iomp.ru": "ИОМП", "my-lk.mv-centr.ru": "МВ-Центр"}


def block(variant, kind):
    return next(item for item in variant["blocks"] if item["type"] == kind)


class FooterTests(unittest.TestCase):
    def setUp(self):
        modules = {name: ModuleType(name) for name in (
            "frappe", "fcntl", "lms", "lms.lms", "lms.lms.personal_learning", "lms.lms.staff_policy",
            "lms.lms.cabinet_statistics", "lms.lms.cabinet_scripts", "lms.lms.cabinet_footer",
        )}
        scope = patch.dict(sys.modules, modules)
        scope.start()
        self.addCleanup(scope.stop)
        self.lock = modules["fcntl"].flock = Mock()
        modules["fcntl"].LOCK_EX = 2
        self.personal = modules["lms.lms.personal_learning"].is_personal_learning = Mock(return_value=False)
        self.position = modules["lms.lms.staff_policy"].assigned_position = Mock(return_value=None)
        self.f = f = modules["frappe"]
        f.local = SimpleNamespace(response_headers={}, site=next(iter(SITES)))
        f.session = SimpleNamespace(user="Administrator")
        f.get_roles = Mock(return_value=["LMS Student"])
        f.PermissionError = PermissionError
        f.ValidationError = type("ValidationError", (Exception,), {})
        f.TimestampMismatchError = type("TimestampMismatchError", (Exception,), {})
        self.exposed = {}

        def whitelist(**options):
            def register(fn):
                self.exposed[fn.__name__] = options
                return fn
            return register

        f.whitelist = whitelist
        for name in ("cabinet_statistics", "cabinet_scripts", "cabinet_footer"):
            self.exposed.clear()
            path = SOURCE / (name + ".py")
            exec(compile(path.read_text("utf8"), str(path), "exec"), modules["lms.lms." + name].__dict__)
        self.api = modules["lms.lms.cabinet_footer"]
        self.scripts = modules["lms.lms.cabinet_scripts"]
        self.root = Path(gettempdir()) / ("footer-test-" + uuid4().hex)
        self.root.mkdir(mode=0o777 if sys.platform == "win32" else 0o700)
        self.addCleanup(shutil.rmtree, self.root)
        for site in SITES:
            (self.root / site / "private").mkdir(parents=True)
        f.get_site_path = Mock(side_effect=lambda *parts: str(self.root.joinpath(f.local.site, *parts)))

    def test_school_content_and_scripts_round_trip(self):
        data = {"phones": ["+0 123"], "email": "info@example.invalid", "max": "https://example.invalid/max",
                "address": "Address", "company": "Company"}
        cookie = Path(__file__).with_name("school_cookies.js").read_text("utf8")
        for site in school.SITES:
            self.f.local.site = site
            institute = site == school.IOMP
            initial = self.api.settings()
            footer = school.school_footer(site, initial, data)
            for name in ("staff", "lesson"):
                self.assertEqual(footer["variants"][name], initial["variants"][name])
            self.api.save(json.dumps(footer))
            script_state = school.school_scripts(site, self.scripts.settings(), cookie)
            self.scripts.save(json.dumps(script_state))
            with self.assertRaises(ValueError):
                school.school_footer(site, self.api.settings(), data)
            with self.assertRaises(ValueError):
                school.school_scripts(site, self.scripts.settings(), cookie)
            self.assertEqual(self.scripts.active(), [])
            for user in ("Guest", "student"):
                self.f.session.user = user
                variant = self.api.active()["main"]
                docs = block(variant, "documents")["links"]
                self.assertEqual(len(docs), 7 if institute else 6)
                self.assertNotIn("подпис", json.dumps(variant, ensure_ascii=False).lower())
                self.assertEqual(any(b["type"] == "custom" for b in variant["blocks"]), user == "Guest")
                rows = self.scripts.active()
                self.assertEqual([row["kind"] for row in rows], ["js", "html"] if institute else ["js"])
                self.assertNotIn("/* school */ null", rows[0]["code"])
                for doc in docs[-2:]:
                    self.assertIn(doc["url"], rows[0]["code"])
                self.assertEqual("tg-links-widget.js" in json.dumps(rows), institute)
            self.f.session.user = "Administrator"

    def test_no_school_import_on_other_sites_or_paused_scripts(self):
        other = "my-lk.mv-centr.ru"
        with self.assertRaises(ValueError):
            school.school_footer(other, self.api.settings(), {})
        state = self.scripts.settings()
        for site, config in ((other, state), (school.MV, dict(state, paused=True))):
            with self.assertRaises(ValueError):
                school.school_scripts(site, config, "/* school */ null")

    def test_http_contract_and_session_boundary(self):
        self.assertEqual(self.exposed, {
            "settings": {"methods": ["GET"]}, "save": {"methods": ["POST"]},
            "active": {"methods": ["GET"], "allow_guest": True},
        })
        for key in ("audience", "site", "user"):
            with self.assertRaises(TypeError):
                self.api.active(**{key: "staff"})
        self.f.get_roles.return_value = ["System Manager"]
        for user in ("Guest", None, "student", "manager", "Administrator"):
            self.f.session.user = user
            self.personal.return_value = user == "Administrator"
            with self.assertRaises(PermissionError):
                self.api.settings()
            with self.assertRaises(PermissionError):
                self.api.save("invalid")
        self.personal.return_value = False
        self.f.local.site = "other.invalid"
        for method, args in ((self.api.active, ()), (self.api.settings, ()), (self.api.save, ({},))):
            with self.assertRaises(PermissionError):
                method(*args)
        self.f.get_site_path.assert_not_called()

    def test_defaults_and_persistent_isolation_from_scripts_and_other_sites(self):
        for i, (site, title) in enumerate(SITES.items()):
            self.f.local.site = site
            state = self.api.settings()
            self.assertEqual(state["revision"], "")
            variants = state["variants"]
            self.assertFalse(variants["staff"]["enabled"])
            self.assertFalse(variants["lesson"]["enabled"])
            for name, padding in (("guest", 24), ("learner", 16)):
                row = variants[name]
                self.assertTrue(row["enabled"])
                self.assertEqual((row["columns"], row["padding"]), (2, padding))
                self.assertEqual((row["background"], row["color"], row["linkColor"]),
                                 ("#f7f8fa", "#253248", "#234986"))
                self.assertEqual([b["type"] for b in row["blocks"] if b["enabled"]], ["logo", "custom"])
                logo = block(row, "logo")
                self.assertEqual((logo["title"], logo["image"], logo["url"]), (title, "", "/lms/courses"))
                links = [("Курсы", "/lms/courses")]
                if name == "guest":
                    links.append(("Войти в кабинет", "/login?redirect-to=%2Flms%2Fcourses"))
                self.assertEqual([(v["label"], v["url"]) for v in block(row, "custom")["links"]], links)
            variants["guest"]["padding"] = 8 + i
            saved = self.api.save(json.dumps(state))
            path = self.root / site / "private" / "lms-site-footer.json"
            self.assertEqual(json.loads(path.read_text("utf8")), saved)
            self.assertEqual(self.scripts.settings(), {"paused": False, "scripts": [], "revision": ""})
        self.f.session.user = "Guest"
        for i, site in enumerate(SITES):
            self.f.local.site = site
            self.assertEqual(self.api.active()["main"]["padding"], 8 + i)
        self.assertEqual(self.lock.call_count, 3)

    def test_only_current_audience_and_independent_lesson(self):
        self.assertEqual(self.api.active(), {"main": None, "lesson": None})
        state = self.api.settings()
        for name, row in state["variants"].items():
            row["enabled"] = True
            block(row, "logo").update(title=name, enabled=True)
        self.api.save(state)
        for user, personal, position, expected in (
                ("Guest", False, None, "guest"), ("student", False, None, "learner"),
                ("Administrator", False, None, "staff"), ("Administrator", True, None, "learner"),
                ("employee", False, {"active": True}, "staff"), ("employee", False, {"active": False}, "learner")):
            self.f.session.user = user
            self.personal.return_value = personal
            self.position.return_value = position
            self.f.local.response_headers.clear()
            active = self.api.active()
            self.assertEqual(set(active), {"main", "lesson"})
            self.assertEqual(block(active["main"], "logo")["title"], expected)
            self.assertEqual(block(active["lesson"], "logo")["title"], "lesson")
            self.assertIn("no-store", self.f.local.response_headers["Cache-Control"])

    def test_order_and_public_field_filtering(self):
        state = self.api.settings()
        row = state["variants"]["guest"]
        row["blocks"].reverse()
        block(row, "company")["text"] = "private draft"
        block(row, "custom").update(image="/image.png", url="https://example.invalid", text="<b>HTML</b>")
        link = dict(label="Ссылка", url="https://example.invalid", icon="/icon.svg")
        for kind in ("support", "social"):
            block(row, kind).update(enabled=True, image="/unused.png", url="/unused", links=[link])
        saved = self.api.save(state)
        self.assertEqual(self.api.settings(), saved)
        self.f.session.user = "Guest"
        public = self.api.active()["main"]
        self.assertEqual([b["type"] for b in public["blocks"]], ["custom", "social", "support", "logo"])
        self.assertNotIn("private draft", json.dumps(public))
        self.assertEqual(block(public, "custom")["text"], "<b>HTML</b>")
        self.assertEqual(block(public, "custom")["image"], "/image.png")
        self.assertEqual(block(public, "social")["links"], [link])
        self.assertEqual(block(public, "support")["links"], [{"label": link["label"], "url": link["url"]}])
        for kind in ("social", "support"):
            self.assertNotIn("image", block(public, kind))
            self.assertNotIn("url", block(public, kind))

    def test_join_is_optional_and_public_only_for_enabled_blocks(self):
        state = self.api.settings()
        guest = state["variants"]["guest"]
        block(guest, "custom")["join"] = True
        block(guest, "contacts")["join"] = True
        self.api.save(state)
        self.f.session.user = "Guest"
        rows = self.api.active()["main"]["blocks"]
        self.assertEqual([(b["type"], b.get("join")) for b in rows], [("logo", None), ("custom", True)])

    def test_revision_conflict_and_failed_write_retain_previous_footer(self):
        initial = self.api.settings()
        first = self.api.save(initial)
        self.assertTrue(first["revision"])
        latest = self.api.save(first)
        self.assertNotEqual(first["revision"], latest["revision"])
        for stale in (initial, first):
            with self.assertRaises(self.f.TimestampMismatchError):
                self.api.save(stale)
        folder = self.root / self.f.local.site / "private"
        files = set(folder.iterdir())
        with patch.object(self.api.os, "replace", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                self.api.save(latest)
        self.assertEqual(set(folder.iterdir()), files)
        self.assertEqual(self.api.settings(), latest)

    def test_reject_incomplete_duplicate_and_malformed_content_including_disabled_rows(self):
        initial = self.api.settings()
        bad = ["{", None, {}, dict(initial, site="other"), dict(initial, revision=1), dict(initial, variants={})]
        draft = initial["variants"]["lesson"]
        rows = draft["blocks"]
        for change in (dict(columns=True), dict(columns=5), dict(columns=0), dict(enabled=1),
                       dict(padding=7), dict(padding=65), dict(padding=12.0), dict(color="#2222"),
                       dict(background="red"), dict(linkColor="#aaaaaa;"), dict(blocks=rows[1:]),
                       dict(blocks=rows[1:] + rows[1:2]), dict(blocks=[{}] + rows[1:])):
            state = deepcopy(initial)
            state["variants"]["lesson"].update(change)
            bad.append(state)
        for change in (dict(type="unknown"), dict(title="x" * 121), dict(text="x" * 15001),
                       dict(image="data:image/png,abc"), dict(url="mailto:contact@example.invalid"),
                       dict(links=[{}] * 21), dict(enabled=1), dict(unknown=True), dict(join=1)):
            state = deepcopy(initial)
            block(state["variants"]["lesson"], "logo").update(change)
            bad.append(state)
        for i, payload in enumerate(bad):
            with self.subTest(index=i), self.assertRaises(self.f.ValidationError):
                self.api.save(payload)
        self.lock.assert_not_called()

    def test_link_validation_and_inclusive_size_limits(self):
        state = self.api.settings()
        row = state["variants"]["guest"]
        link = block(row, "custom")["links"][0]
        for url in ("", "//example.invalid", "/\\example.invalid", "javascript:alert(1)", "http://example.invalid",
                    "https://", "https://[", "https://example.invalid:99999", "tel:", "t\nel:123", "/" + "a" * 2048):
            link["url"] = url
            with self.subTest(url=url[:30]), self.assertRaises(self.f.ValidationError):
                self.api.save(state)
        link["url"] = "tel:+123"
        for change in (dict(label=" "), dict(label="a" * 121), dict(icon="tel:+123"), dict(icon="invalid")):
            other = deepcopy(state)
            block(other["variants"]["guest"], "custom")["links"][0].update(change)
            with self.assertRaises(self.f.ValidationError):
                self.api.save(other)
        row.update(columns=4, padding=64, background="#aBc123")
        links = [dict(label="x" * 120, url="mailto:contact@example.invalid", icon="https://example.invalid/img")] * 19
        block(row, "social").update(links=[link] + links, title="a" * 120, text="x" * 15000)
        block(row, "logo")["image"] = "/" + "a" * 2047
        self.assertEqual(self.api.save(state)["variants"], state["variants"])


if __name__ == "__main__":
    unittest.main()
