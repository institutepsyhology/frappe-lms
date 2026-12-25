"""Offline tests of the session boundary, course visibility and response schema."""

import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[2] / "lms" / "lms" / "cabinet_statistics.py"
MV = "my-lk.mastervision.su"
IOMP = "my-lk.iomp.ru"
MVC = "my-lk.mv-centr.ru"


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        names = ("frappe", "lms", "lms.lms", "lms.lms.personal_learning", "lms.lms.staff_policy",
                 "lms.lms.access_presentation", "lms.lms.avo_course_routes", "lms.lms.utils")
        modules = {name: ModuleType(name) for name in names}
        scope = patch.dict(sys.modules, modules)
        scope.start()
        self.addCleanup(scope.stop)
        self.f = f = modules["frappe"]
        f.local = SimpleNamespace(response_headers={})
        f.session = SimpleNamespace(user="student")
        f.PermissionError = PermissionError
        f.get_roles = Mock(return_value=["LMS Student"])
        f.whitelist = Mock(return_value=lambda fn: fn)
        f.get_all = Mock(side_effect=self.read_rows)
        self.position = modules["lms.lms.staff_policy"].assigned_position = Mock(return_value=None)
        self.personal = modules["lms.lms.personal_learning"].is_personal_learning = Mock(return_value=False)
        self.can_view = modules["lms.lms.utils"].can_view_course = Mock(return_value=True)
        self.notice = modules["lms.lms.access_presentation"].course_notice = Mock(
            return_value={"visible": True, "available": True})
        self.annotate = modules["lms.lms.avo_course_routes"].annotate_course_ids = Mock(
            side_effect=lambda rows: [dict(r, avo_course_id="42") if r["name"] == "mapped" else r for r in rows])
        self.enrollments = []
        self.courses = {}
        self.stats = ModuleType("lms.lms.cabinet_statistics")
        exec(compile(SOURCE.read_text("utf-8"), str(SOURCE), "exec"), self.stats.__dict__)
        f.local.site = MV

    def read_rows(self, doctype, *, filters, fields, limit_page_length):
        self.assertEqual(limit_page_length, 0)
        if doctype == "LMS Enrollment":
            self.assertEqual(filters, {"member": self.f.session.user})
            self.assertEqual(fields, ["course", "progress"])
            return [{"course": course, "progress": value} for user, course, value in self.enrollments
                    if user == filters["member"]]
        self.assertEqual(doctype, "LMS Course")
        self.assertEqual(fields, ["name", "title", "custom_avo_account"])
        self.assertEqual(filters["name"][0], "in")
        return [dict(name=name, title=title, custom_avo_account=account)
                for name, (title, account) in self.courses.items() if name in filters["name"][1]]

    def assert_private(self):
        self.assertEqual(self.f.local.response_headers["Cache-Control"], "private, no-store, max-age=0")

    def test_only_overview_exposed_read_only_without_identity_arguments(self):
        self.f.whitelist.assert_called_once_with(methods=["GET"])
        for key in ("user", "member", "mode", "site", "course"):
            with self.assertRaises(TypeError):
                self.stats.overview(**{key: "another"})
        self.f.get_all.assert_not_called()

    def test_request_site_is_not_cached_and_unrelated_sites_keep_existing_charts(self):
        for site in (MV, IOMP, MVC):
            self.f.local.site = site
            self.assertTrue(self.stats.scoped())
        for site in ("other", None):
            self.f.local.site = site
            self.f.local.response_headers.clear()
            self.assertFalse(self.stats.scoped())
            self.stats.require_general()
            self.assertEqual(self.f.local.response_headers, {})
            self.f.session.user = "Administrator"
            with self.assertRaises(PermissionError):
                self.stats.overview()
        self.f.get_all.assert_not_called()

    def test_menu_and_student_access_across_all_schools(self):
        for site in (MV, IOMP, MVC):
            self.f.local.site = site
            for user in ("Guest", "student", "Administrator"):
                self.f.session.user = user
                for own in (True, False):
                    self.personal.return_value = own
                    personal_view = user != "Guest" and site != MVC
                    admin = user == "Administrator" and not own
                    self.assertEqual(self.stats.sections(), {
                        "batches": admin, "statistics": admin or personal_view, "personal_statistics": personal_view,
                    })
                    if not admin and not personal_view:
                        with self.assertRaises(PermissionError):
                            self.stats.overview()
                    else:
                        self.assertEqual(self.stats.overview()["mode"], "school" if admin else "personal")
                    if not admin:
                        with self.assertRaises(PermissionError):
                            self.stats.require_general()

    def test_batch_staff_do_not_get_general_statistics(self):
        for role in ("Moderator", "Course Creator", "Batch Evaluator"):
            self.f.get_roles.return_value = ["LMS Student", role]
            self.position.return_value = None
            self.assertTrue(self.stats.show_batches())
            with self.assertRaises(PermissionError):
                self.stats.require_general()
            self.position.return_value = dict(active=False, roles={role})
            self.assertFalse(self.stats.show_batches())
            self.position.return_value = dict(active=True, roles={"LMS Student"})
            self.assertFalse(self.stats.show_batches())
            self.position.return_value = dict(active=True, roles={role})
            self.assertTrue(self.stats.show_batches())
            self.personal.return_value = True
            self.assertFalse(self.stats.show_batches())
            self.personal.return_value = False

    def test_guest_cannot_read_personal_or_school_statistics(self):
        for user in ("Guest", None, ""):
            self.f.session.user = user
            for endpoint in (self.stats.overview, self.stats.require_general):
                self.f.local.response_headers.clear()
                with self.assertRaises(PermissionError):
                    endpoint()
                self.assert_private()
        self.f.get_all.assert_not_called()

    def test_student_and_content_roles_have_no_global_access(self):
        for role in ("LMS Student", "Course Creator", "Moderator", "Batch Evaluator"):
            self.f.get_roles.return_value = [role]
            with self.assertRaises(PermissionError):
                self.stats.require_general()
            self.assert_private()
            self.assertEqual(self.stats.overview(), {"mode": "personal", "courses": []})
        self.position.assert_not_called()

    def test_admin_and_system_manager_and_their_personal_mode(self):
        for user, roles in (("Administrator", []), ("manager", ["System Manager", "LMS Student"])):
            self.f.session.user = user
            self.f.get_roles.return_value = roles
            self.personal.return_value = False
            self.f.get_all.reset_mock()
            self.stats.require_general()
            self.assert_private()
            self.assertEqual(self.stats.overview(), {"mode": "school"})
            self.f.get_all.assert_not_called()
            self.personal.return_value = True
            with self.assertRaises(PermissionError):
                self.stats.require_general()
            self.assertEqual(self.stats.overview(), {"mode": "personal", "courses": []})

    def test_assignment_limits_supersede_native_role(self):
        self.f.session.user = "manager"
        self.f.get_roles.return_value = ["System Manager"]
        full = dict(active=True, scope="All", permissions={("contacts", "read"), ("course_access", "read")})
        self.position.return_value = full
        self.assertEqual(self.stats.overview(), {"mode": "school"})
        self.stats.require_general()
        for change in (dict(active=False), dict(scope="Owned"), dict(permissions={("contacts", "read")}),
                       dict(permissions={("course_access", "read")})):
            self.position.return_value = {**full, **change}
            with self.assertRaises(PermissionError):
                self.stats.require_general()
            self.assertEqual(self.stats.overview(), {"mode": "personal", "courses": []})

    def test_own_enrollments_only_sorted_and_minimal_on_both_sites(self):
        self.enrollments = [("other", "mapped", 100), ("other", "foreign", 100),
                            ("student", "mapped", 75.1256), ("student", "name /#?", 100),
                            ("student", None, 39), ("student", "deleted", 99)]
        for site, source in ((MV, "mastervision"), (IOMP, "iomp")):
            self.f.local.site = site
            self.courses = {"mapped": ("Язык", source), "name /#?": ("Абетка", None),
                            "foreign": ("Private", source)}
            self.assertEqual(self.stats.overview(), {"mode": "personal", "courses": [
                {"title": "Абетка", "url": "/lms/courses/name%20%2F%23%3F?personalLearning=1", "progress": 100.0},
                {"title": "Язык", "url": "/lms/courses/avo/42?personalLearning=1", "progress": 75.13},
            ]})
            self.assert_private()
        self.f.session.user = "unrelated"
        self.assertEqual(self.stats.overview(), {"mode": "personal", "courses": []})

    def test_access_and_school_filters_run_before_route_resolution(self):
        names = ["blocked", "hidden", "expired", "inaccessible", "retained", "wrong-school"]
        self.enrollments = [("student", name, 42) for name in names]
        self.courses = {name: (name, "iomp" if name == "wrong-school" else "") for name in names}
        self.can_view.side_effect = lambda name: name != "inaccessible"
        self.notice.side_effect = lambda name: dict(visible=name != "hidden", available=name == "hidden",
                                                     retained_access=name == "retained")
        self.assertEqual(self.stats.overview()["courses"], [
            {"title": "retained", "url": "/lms/courses/retained?personalLearning=1", "progress": 42.0}])
        self.assertEqual([row["name"] for row in self.annotate.call_args.args[0]], ["retained"])

    def test_progress_rounding_preserves_completion_boundary(self):
        for value, expected in ((100, 100.0), ("100.00", 100.0), ("99.99999999999999999", 99.99),
                                (0.0001, 0.01), (0, 0.0), (-1, 0.0), (110, 0.0),
                                (None, 0.0), ("NaN", 0.0), ("Infinity", 0.0), ("bad", 0.0)):
            with self.subTest(value=value):
                self.assertEqual(self.stats._progress(value), expected)


if __name__ == "__main__":
    unittest.main()
