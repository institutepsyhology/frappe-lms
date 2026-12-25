"""Offline release invariants. Set CABINET_BASE to verify the actual pinned artifact set too."""
import ast
import json
import os
from pathlib import Path
import re
import unittest

import build
import deploy_cabinet as rollout


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.patch = rollout.d.OVERLAYS / "cabinet-example"
        self.config = b"services:\n  backend:\n    volumes:\n" + b"".join(
            f"    - {src}:{dst}:ro\n".encode() for dst, src in rollout.mounts(None).items()
        ) + b"    - example:/unrelated:ro\n  worker:\n    volumes:\n    - worker:/other:ro\n"

    def test_only_backend_mounts_changed_and_reversible(self):
        result = rollout.change(self.config, self.patch, False)
        self.assertEqual(result.split(b"    - example:")[1], self.config.split(b"    - example:")[1])
        for name in rollout.TARGETS:
            self.assertEqual(result.count(str(self.patch / name).encode()), 1)
        self.assertEqual(result.count(str(self.patch / build.FOOTER).encode()), 1)
        self.assertEqual(rollout.change(result, self.patch, True), self.config)

    def test_drift_and_duplicate_mounts_fail_closed(self):
        for changed in (self.config.replace(b":ro", b":rw"), self.config.replace(
                b"    volumes:\n", b"    volumes:\n    - /other:" + rollout.d.HTML.encode() + b":ro\n", 1)):
            with self.assertRaises(ValueError):
                rollout.change(changed, self.patch, False)
        with self.assertRaises(ValueError):
            build.assemble({})

    def test_eager_guard_insertion(self):
        for text in ("def fn():\n\tquery()\n", "def fn(\n\tx: str,\n):\n\tquery()\n",
                     "def fn(x: str) -> int:\n\tquery()\n"):
            body = ast.parse(build.before_body(text, "fn", ["authorize()"])).body[0].body
            self.assertEqual([stmt.value.func.id for stmt in body], ["authorize", "query"])


@unittest.skipUnless(os.environ.get("CABINET_BASE"), "Set CABINET_BASE to the pinned source files")
class PinnedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.environ["CABINET_BASE"])
        cls.src = {name: (root / name).read_bytes() for name in build.PINS}
        cls.release = build.assemble(cls.src)

    def test_site_scope_and_certificates(self):
        def mappings(files):
            return [json.loads(value)["imports"] for value in rollout.MAP.findall(files[build.HTML])]
        old, new = mappings(self.src), mappings(self.release)
        self.assertEqual(len(new), 3)
        for i in (0, 1, 2):
            self.assertEqual(old[i].keys(), new[i].keys())
            changed = [k for k in old[i] if old[i][k] != new[i][k]]
            self.assertEqual(changed, [rollout.d.PREFIX + "index-CJqLr70B.js"])
            self.assertEqual(new[i][changed[0]], rollout.ENTRY.findall(self.release[build.HTML])[0].decode())

    def test_all_routes_and_no_jobs_in_navigation(self):
        main = next(v.decode() for k, v in self.release.items() if k.startswith("cabinet-index"))
        self.assertEqual(len(re.findall(r'name:"Job(?:s|Form|Applications|Detail)",redirect:{name:"Courses"}', main)), 4)
        for key in ('label:"Jobs"', 'listRoute:"Jobs"', 'allow_job_posting', '"Job Opportunity"', 'import("./Job'):
            self.assertNotIn(key, main)
        self.assertIn('name:"Statistics",meta:{requiresAuth:!0}', main)
        self.assertIn('"SCORMChapter","Statistics"]', main)
        page = next(v.decode() for k, v in self.release.items() if k.startswith("cabinet-progress"))
        self.assertNotIn("cache:[", page)
        self.assertEqual(page.count("export default"), 1)

    def test_school_data_calls_guarded_before_queries(self):
        for file, names in (("api.py", ["get_chart_details"]),
                            ("utils.py", ["get_course_completion_data", "get_chart_data"])):
            module = ast.parse(self.release[file])
            funcs = {f.name: f.body for f in module.body if isinstance(f, ast.FunctionDef)}
            for name in names:
                self.assertEqual(funcs[name][0].module, "lms.lms.cabinet_statistics")
                self.assertEqual(funcs[name][1].value.func.id, "require_general")

    def test_preexisting_statistics_asset_is_unchanged(self):
        self.assertIn("cabinet-progress-388dcee140cd5000.js", self.release)

    def test_footer_settings_and_rendering_are_separate(self):
        self.assertIn(build.FOOTER, self.release)
        by_asset = lambda prefix: next((k, v.decode()) for k, v in self.release.items() if k.startswith(prefix))
        _, main = by_asset("cabinet-index-")
        editor_name, editor = by_asset("cabinet-footer-")
        shared, renderer = by_asset("cabinet-view-")
        self.assertTrue('name:"CabinetAppearance",meta:{requiresAuth:!0}' in main)
        self.assertTrue('import("./' + editor_name + '")' in main)
        self.assertEqual(main.count("J(SchoolFooter)"), 1)
        self.assertTrue(shared in main and shared in editor)
        self.assertTrue("cabinet_footer.active" in renderer and "saveFooter" not in renderer)
        self.assertIn("X-Frappe-CSRF-Token", editor)
        self.assertIn("Показывать подвал", editor)
        self.assertIn(b".school-footer", self.release[build.HTML])

    def test_scripts_have_one_recovery_route_and_separate_editor(self):
        self.assertIn(build.SCRIPTS, self.release)
        main = next(v.decode() for k, v in self.release.items() if k.startswith("cabinet-index"))
        key, editor = next((k, v.decode()) for k, v in self.release.items() if k.startswith("cabinet-scripts-"))
        self.assertTrue('name:"CabinetScripts",meta:{requiresAuth:!0}' in main)
        self.assertTrue('import("./' + key + '")' in main)
        self.assertTrue('condition:()=>o.data?.name==="Administrator"' in main)
        self.assertEqual(main.count('installCabinetScripts(ck);Sa.use(ck);'), 1)
        self.assertTrue('cabinet_scripts.active' in main)
        self.assertFalse('scriptSettingsRequest' in main)
        self.assertIn('X-Frappe-CSRF-Token', editor)
        self.assertNotIn('innerHTML', editor)
        self.assertNotIn('eval(', editor)
        for alias in ("gt as cI", "U as E", "F as H", "xt as A", "Dn as ao", "ac as K", "x7e as B"):
            self.assertTrue(alias in main)

    def test_only_courses_preloads_and_uses_the_new_slot(self):
        def pair(prefix):
            return next((k, v.decode()) for k, v in self.release.items() if k.startswith(prefix))
        _, main = pair("cabinet-index-")
        courses, page = pair("cabinet-courses-")
        layout, slots = pair("cabinet-course-list-")
        self.assertEqual(main.count(courses), 2)
        self.assertEqual(main.count(layout), 1)
        self.assertIn('import("./' + courses + '")', main)
        self.assertIn('from"./' + layout + '"', page)
        self.assertNotIn(build.LIST, page)
        self.assertIn(build.LIST, main)
        self.assertEqual(slots.replace('d(e.$slots,"beforeBody"),', '').encode(), self.src[build.LIST])
        self.assertLess(slots.index('d(e.$slots,"actions")'), slots.index('d(e.$slots,"beforeBody")'))
        self.assertLess(slots.index('d(e.$slots,"beforeBody")'), slots.index('w(G,{title:t.title'))
        self.assertIn('beforeBody:c(()=>[p(CatalogueLogin)])', page)
        self.assertIn('actions:c(()=>[p(CatalogueLogin,{compact:true}),o.value!=="enrolled"', page)
        self.assertIn("Войти в кабинет", page)
        self.assertIn(b".catalogue-login-button", self.release[build.HTML])
        exports = main.rsplit("export{", 1)[1].split("}", 1)[0].split(",")
        for alias in ("gt as cI", "qa as ei", "Mg as z", "ac as K"):
            self.assertIn(alias, exports)

    def test_batch_navigation_gates(self):
        main = next(v.decode() for k, v in self.release.items() if k.startswith("cabinet-index"))
        self.assertNotIn('activeFor:["Batches","BatchDetail"]', main)
        self.assertIn('condition:()=>cabinetVisible(e.data,"batches")', main)
        self.assertIn('condition:()=>cabinetVisible(e.data,"statistics")', main)
        self.assertIn('"LMS Batch":t=>cabinetVisible(qa().userResource.data,"batches")?', main)
        self.assertIn('cabinetRedirect(t,o?r.data:null)', main)
        self.assertNotIn('cache:"Sidebar Settings"', main)

    def test_batch_summaries_are_guarded_but_course_roles_untouched(self):
        for file, names in (("api.py", ["get_my_batches", "get_created_batches"]),
                            ("utils.py", ["get_batches", "get_batch_count", "get_batch_details", "get_batch_courses"])):
            def funcs(data):
                return {f.name: f for f in ast.parse(data).body if isinstance(f, ast.FunctionDef)}
            old, new = funcs(self.src[file]), funcs(self.release[file])
            for name in names:
                body = new[name].body
                index = int(ast.get_docstring(new[name]) is not None)
                self.assertEqual(body[index].module, "lms.lms.cabinet_statistics")
                self.assertEqual(ast.unparse(body[index + 1].test), "not show_batches()")
                self.assertIsInstance(body[index + 1].body[0], ast.Return)
            if file == "utils.py":
                for name in ("can_view_course", "get_membership", "is_member_of_batch",
                             "create_enrollment", "enroll_in_batch", "get_batch_student_progress"):
                    self.assertEqual(ast.dump(new[name]), ast.dump(old[name]))


if __name__ == "__main__":
    unittest.main()
