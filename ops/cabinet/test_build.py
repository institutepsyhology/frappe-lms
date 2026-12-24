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
        self.assertEqual(rollout.change(result, self.patch, True), self.config)

    def test_drift_and_duplicate_mounts_fail_closed(self):
        for changed in (self.config.replace(b":ro", b":rw"), self.config.replace(
                b"    volumes:\n", b"    volumes:\n    volumes:\n")):
            with self.assertRaises(ValueError):
                rollout.change(changed, self.patch, False)
        with self.assertRaises(ValueError):
            build.assemble({})

    def test_eager_guard_insertion(self):
        for text in ("def fn():\n\tquery()\n", "def fn(\n\tx: str,\n):\n\tquery()\n"):
            body = ast.parse(build.before_body(text, "fn", ["authorize()"])).body[0].body
            self.assertEqual([stmt.value.func.id for stmt in body], ["authorize", "query"])


@unittest.skipUnless(os.environ.get("CABINET_BASE"), "Set CABINET_BASE to the five pinned source files")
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
        self.assertEqual(old[2], new[2])
        for i in (0, 1):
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


if __name__ == "__main__":
    unittest.main()
