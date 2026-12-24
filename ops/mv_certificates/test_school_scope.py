"""Offline certificate scope tests. No installed Frappe, network or production fixtures."""

import hashlib
import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch


BACKEND = Path(__file__).resolve().parents[2] / "lms" / "lms"
BASE = (BACKEND / "mv_certificates.py").read_text("utf-8")
ADMIN = (BACKEND / "mv_certificate_admin.py").read_text("utf-8")
INFLECTION = (BACKEND / "iomp_inflect.py").read_text("utf-8")
DETAILS = (BACKEND / "mv_certificate_details.py").read_text("utf-8")
MV = "my-lk.mastervision.su"
IOMP = "my-lk.iomp.ru"
STAMP = "2020-02-29 23:59:59"


class Row(dict):
    __getattr__ = dict.get


class TextContext:
    """Small Cairo double with non-zero bearings and size-dependent glyph bounds."""

    def __init__(self):
        self.drawn = []

    def select_font_face(self, family, slant, weight):
        self.face = (family, weight)

    def set_source_rgb(self, *color):
        self.color = color

    def set_font_size(self, size):
        self.size = size

    def text_extents(self, line):
        return (-0.06 * self.size, -0.7 * self.size, len(line) * 0.5 * self.size, 0.8 * self.size, 0, 0)

    def move_to(self, x, y):
        self.origin = x, y

    def show_text(self, text):
        x, y, width, height, _, _ = self.text_extents(text)
        self.drawn.append(Row(text=text, size=self.size, center=self.origin[0] + x + width / 2,
                              width=width, top=self.origin[1] + y, bottom=self.origin[1] + y + height))


def learner(account, name="student", contact="135"):
    return Row(name=name, enabled=1, user_type="Website User", first_name="Тест", last_name="Пример",
               middle_name="А", custom_avo_account=account, custom_avo_contact_id=contact)


class SchoolTests(unittest.TestCase):
    def setUp(self):
        names = ("frappe", "lms", "lms.lms", "lms.lms.personal_learning", "lms.lms.staff_policy",
                 "lms.lms.mv_certificates", "lms.lms.mv_certificate_admin", "combined_certificates",
                 "lms.lms.mv_certificate_details", "lms.lms.staff_authority")
        modules = {name: ModuleType(name) for name in names}
        scope = patch.dict(sys.modules, modules)
        scope.start()
        self.addCleanup(scope.stop)
        f = self.f = modules["frappe"]
        # No school is active at module load time.
        f.session = SimpleNamespace(user="Administrator")
        f.local = SimpleNamespace(response_headers={}, response={})
        f.utils = SimpleNamespace(now_datetime=datetime.now)
        f.whitelist = lambda **options: lambda fn: fn
        f.PermissionError, f.ValidationError, f.TimestampMismatchError = PermissionError, ValueError, RuntimeError
        f.get_roles = lambda *args: ["System Manager"] if f.session.user == "manager" else []
        f.has_permission = Mock(return_value=True)
        modules["lms.lms.personal_learning"].is_personal_learning = lambda: False
        modules["lms.lms.staff_policy"].assigned_position = lambda: None
        modules["lms.lms.staff_authority"].has_capability = lambda section, action: True
        f.db = SimpleNamespace(get_value=self.get_value, sql=self.sql, count=self.count)
        f.get_list = f.get_all = self.rows
        f.get_doc = self.new_document
        f.delete_doc = Mock()
        self.series = {}
        self.base, self.admin = modules["lms.lms.mv_certificates"], modules["lms.lms.mv_certificate_admin"]
        self.cert = modules["combined_certificates"]
        # Test both source imports and the single HTTP overlay.
        for mod, src in ((self.base, BASE), (self.admin, ADMIN), (modules["lms.lms.mv_certificate_details"], DETAILS),
                         (self.cert, "\n\n".join((BASE, ADMIN, INFLECTION, DETAILS)))):
            exec(compile(src, mod.__name__, "exec"), mod.__dict__)
            if hasattr(mod, "_ORIGINAL_TITLES"):
                mod._ORIGINAL_TITLES["12"] = hashlib.sha256(b"Same title").hexdigest()[:16]

    def enter(self, site):
        self.f.local.site = site
        self.f.session.user = "Administrator"
        self.account = "iomp" if site == IOMP else "mastervision"
        prefix = "IOMP" if site == IOMP else "MV"
        self.series_key = prefix + " Certificate:" + self.account + ":issue"
        self.template_type, self.issue_type = prefix + " Certificate Template", prefix + " Certificate Issue"
        self.person = learner(self.account)
        self.template = Row(name="12", title="Same title", modified="v1", design_width=600, artwork=prefix,
                            name_block='{"visible":true}', date_block='{"visible":true,"format":"%d.%m.%Y"}',
                            number_block='{"visible":true,"pattern":"{0000}"}')
        self.issue = Row(name="22", certificate_template="12", member="student", contact=None,
                         name_override="", date_override="", creation="2026-01-01 00:00:00",
                         issue_source=None, issued_by=None,
                         source_contact_id="135", issued_at=STAMP, certificate_number="", modified="v1")
        if site == IOMP:
            self.issue.update(name_override="Индивидуальная надпись", date_override="12.03.2021")
        self.table = {self.template_type: self.template, self.issue_type: self.issue, "User": self.person}

    def rows(self, kind, **options):
        row = self.table[kind]  # A foreign DocType must never be requested.
        if kind == self.issue_type:
            self.assertTrue(set(options["fields"]) <= row.keys())
        return [(row.name, row.title)] if options.get("as_list") else [row]

    def get_value(self, kind, key, fields, **options):
        row = self.table[kind]
        if key != row.name:
            return None
        if isinstance(fields, str):
            return row[fields]
        if kind == self.issue_type:
            self.assertTrue(set(fields) <= row.keys())
        return Row({field: row.get(field) for field in fields})

    def count(self, kind, filters):
        self.assertEqual(kind, self.issue_type)
        return 1

    def sql(self, query, args, **options):
        if "tabUser" in query:
            self.assertEqual(args[0], self.account)
            return [self.person]
        self.assertIn("tabSeries", query)
        self.assertIn(self.series_key, args)
        if query.startswith("INSERT"):
            self.series[args[0]] = max(self.series.get(args[0], 0), args[1])
        elif query.startswith("SELECT"):
            self.assertIn("FOR UPDATE", query)
            return [(self.series[args[0]],)]
        else:
            self.assertTrue(query.startswith("UPDATE"))
            self.series[args[1]] = args[0]

    def new_document(self, data):
        def insert(set_name, **options):
            doc.name = set_name
            self.inserted = data
        doc = SimpleNamespace(insert=insert)
        return doc

    def test_same_worker_and_same_ids(self):
        for base, admin in ((self.base, self.admin), (self.cert, self.cert)):
            self.assertEqual((base.SITE, base.ACCOUNT, base.TEMPLATE, base.ISSUE, base._IMPORT_END),
                             (MV, "mastervision", "MV Certificate Template", "MV Certificate Issue", 175))
            for site in (IOMP, MV, IOMP, MV):
                self.enter(site)
                cfg = base.current_config()
                self.assertEqual((cfg.site, cfg.account, cfg.template, cfg.issue, cfg.issue_series),
                                 (site, self.account, self.template_type, self.issue_type, self.series_key))
                self.f.has_permission.reset_mock()
                self.f.session.user = "manager"
                self.assertTrue(base._can_read_registry())
                self.assertEqual([c.args[0] for c in self.f.has_permission.call_args_list],
                                 [self.issue_type, self.template_type])
                self.f.session.user = "Administrator"
                expected = base.LEARNER_TITLES["12"] if site == MV else "Same title"
                self.assertEqual(base.registry()["issues"][0]["title"], expected)
                self.assertEqual(admin.template_detail("12")["count"], 1)
                self.assertEqual(admin.search_students("135")[0]["contact_id"], "135")
                self.f.session.user = "student"
                self.assertEqual(base.my_issues("135")[0]["title"], expected)
                self.assertEqual(base.my_middle_name(), "А")
                self.person["custom_avo_account"] = "mastervision" if site == IOMP else "iomp"
                self.assertFalse(base.my_issues("135"))
                self.assertEqual(base.registry()["mode"], "native")
                with self.assertRaises(PermissionError):
                    base.pdf("22")
                with self.assertRaises(PermissionError):
                    base.my_middle_name()
                with self.assertRaises(ValueError):
                    admin._student("student")

    def test_independent_series_urls_and_delete(self):
        for site, expected in ((MV, "176"), (IOMP, "6743"), (MV, "177"), (IOMP, "6744")):
            self.enter(site)
            saved = self.cert.save_issue(json.dumps(dict(template="12", member="student", issued_at=STAMP)))
            self.assertEqual(saved["id"], expected)
            self.assertEqual(self.inserted["doctype"], self.issue_type)
            url = "https://" + site + "/api/method/lms.lms.mv_certificates."
            self.assertEqual(self.inserted["preview_url"], url + "pdf?issue=" + expected)
            template = self.cert._write(self.template_type, None, {})
            self.assertEqual(self.inserted["preview_url"], url + "preview?template=" + template["id"])
            self.cert.delete_issue("22", "v1")
            self.f.delete_doc.assert_called_with(self.issue_type, "22", ignore_permissions=True)
            other = self.cert._SCHOOLS[MV if site == IOMP else IOMP]
            with self.assertRaises(PermissionError):
                self.cert._write(other.issue, None, {})
        self.assertEqual(len(self.series), 2)

    def test_unknown_site_and_guest(self):
        c = self.cert
        for site, actor in (("other.invalid", "Administrator"), (IOMP, "Guest"), (MV, "Guest")):
            self.f.local.site, self.f.session.user = site, actor
            for fn, args in ((c.registry, ()), (c.pdf, ("22",)), (c.preview, ("12",)), (c.my_issues, ("135",)),
                             (c.my_middle_name, ()), (c.search_students, ("135",)), (c.template_detail, ("12",)),
                             (c.issue_detail, ("22",)), (c.save_template, ("{}",)), (c.save_issue, ("{}",)),
                             (c.delete_issue, ("22", "v1"))):
                with self.assertRaises(PermissionError):
                    fn(*args)

    def test_private_print_fields_are_not_shared(self):
        c = self.cert
        self.enter(IOMP)
        staff = c.registry()["issues"][0]
        self.assertTrue(staff["has_name_override"] and staff["has_date_override"])
        self.assertEqual(staff["recipient"], "Пример Тест А")
        self.f.session.user = "student"
        own = c.registry()["issues"][0]
        self.assertEqual(set(own), {"id", "title", "issued_at"})
        self.assertEqual(own["issued_at"], STAMP)
        with patch.object(c, "render", return_value=b"pdf") as render:
            c.pdf("22")
            self.assertEqual(staff["printed_date"], self.issue.date_override)
            self.assertNotIn(self.issue.name_override, json.dumps(staff, ensure_ascii=False))
            for key in ("name_override", "date_override"):
                self.assertNotIn(self.issue[key], json.dumps(own, ensure_ascii=False))
                self.assertNotIn(key, staff)
                self.assertEqual(render.call_args.kwargs[key], self.issue[key])
            self.enter(MV)
            self.assertFalse(c.registry()["issues"][0]["has_name_override"])
            c.pdf("22")
            self.assertEqual(render.call_args.kwargs, {"serial_id": "22", "output_format": "pdf",
                                                       "name_override": "", "date_override": ""})

    def test_student_download_formats_are_private_and_read_only(self):
        c = self.cert
        for site in (MV, IOMP):
            self.enter(site)
            self.f.session.user = "student"
            with patch.object(c, "render", return_value=b"generated") as render:
                for fmt, mime in (("png", "image/png"), ("pdf", "application/pdf")):
                    c.pdf("22", download="1", format=fmt)
                    self.assertEqual(self.f.local.response, {
                        "type": "download", "content_type": mime, "display_content_as": "attachment",
                        "filecontent": b"generated", "filename": "certificate-22." + fmt,
                    })
                    self.assertIn("no-store", self.f.local.response_headers["Cache-Control"])
                    self.assertEqual(render.call_args.kwargs["output_format"], fmt)
                    self.assertEqual(render.call_args.kwargs["serial_id"], "22")
                    self.assertEqual(render.call_args.args[2:], (STAMP, ""))
                    for field in c.current_config().override_fields:
                        self.assertEqual(render.call_args.kwargs[field], self.issue[field])
                c.pdf("22")
                self.assertEqual(self.f.local.response["display_content_as"], "inline")
                self.assertEqual(self.f.local.response["content_type"], "application/pdf")
                self.assertFalse(self.series)

    def test_png_rejects_other_recipients_and_invalid_parameters_before_render(self):
        c = self.cert
        for site in (MV, IOMP):
            self.enter(site)
            with patch.object(c, "render") as render:
                for actor in ("Guest", "other"):
                    self.f.session.user = actor
                    with self.assertRaises(PermissionError):
                        c.pdf("22", download="1", format="png")
                self.f.session.user = "student"
                for value in ("", "svg", "png\r\nX:1", "../png", ["png"], None):
                    with self.assertRaises(PermissionError):
                        c.pdf("22", download="1", format=value)
                with self.assertRaises(PermissionError):
                    c.pdf("22", download="2", format="png")
                self.person["enabled"] = 0
                with self.assertRaises(PermissionError):
                    c.pdf("22", download="1", format="png")
                render.assert_not_called()

    def test_issue_detail_is_management_only_at_both_schools(self):
        c = self.cert
        self.enter(IOMP)
        self.assertEqual(c.issue_detail("22"), dict(id="22", modified="v1",
                         name_override=self.issue.name_override, date_override=self.issue.date_override))
        self.assertIn("no-store", self.f.local.response_headers["Cache-Control"])
        self.issue.update(name_override=None, date_override=None)
        self.assertEqual(c.issue_detail("22"), dict(id="22", modified="v1", name_override="", date_override=""))
        for key in ("0", "bad", "123"):
            with self.assertRaises(ValueError):
                c.issue_detail(key)
        with patch.object(sys.modules["lms.lms.personal_learning"], "is_personal_learning", return_value=True):
            with self.assertRaises(PermissionError):
                c.issue_detail("22")
        self.f.session.user = "student"
        with self.assertRaises(PermissionError):
            c.issue_detail("22")
        self.enter(MV)
        self.assertEqual(c.issue_detail("22"), dict(id="22", modified="v1", name_override="", date_override=""))
        self.f.session.user = "student"
        with self.assertRaises(PermissionError):
            c.issue_detail("22")

    def test_transfer_clears_former_name_even_if_reposted(self):
        self.enter(IOMP)
        c = self.cert
        args = dict(id="22", modified="v1", template="12", issued_at=STAMP)
        with patch.object(c, "_write", side_effect=lambda kind, key, fields: fields):
            unchanged = c.save_issue(json.dumps(args))
            self.assertNotIn("name_override", unchanged)
            self.assertNotIn("date_override", unchanged)
            changed = c.save_issue(json.dumps(dict(args, name_override=" Новое ФИО ", date_override="")))
            self.assertEqual(changed["name_override"], "Новое ФИО")
            self.assertEqual(changed["date_override"], "")
            self.table["User"] = learner(self.account, "other", "136")
            for fields in ({}, {"name_override": self.issue["name_override"]}):
                result = c.save_issue(json.dumps(dict(args, member="other", **fields)))
                self.assertEqual(result["name_override"], "")
                self.assertEqual(result["source_contact_id"], "136")
            with self.assertRaises(RuntimeError):
                c.save_issue(json.dumps(dict(args, modified="v0")))

    def test_declension_and_literal_name_and_date(self):
        self.enter(IOMP)
        c = self.cert
        block = dict(visible=True, x=15, y=40, max_width=100, align="left", font="arial", color="112233", size=12)
        name = c._block("name_block", dict(block, decline=True, pattern="{last_name} {name}"), 600, 400)
        self.assertEqual(c._printed_name(name, self.person, ""), "Примеру Тесту")
        with patch.object(c, "inflect_person", create=True, return_value={"last_name": "Примеру",
                                                                         "first_name": "Тесту"}) as inflect:
            self.assertEqual(c._printed_name(name, self.person, "Точная надпись"), "Точная надпись")
            self.assertEqual(c._printed_name(dict(name, decline=False), self.person, ""), "Пример Тест")
            inflect.assert_not_called()
            self.assertEqual(c._printed_name(name, self.person, ""), "Примеру Тесту")
            inflect.assert_called_once_with(dict(last_name="Пример", first_name="Тест", middle_name="А"))
        date = {"format": "%d.%m.%Y"}
        self.assertEqual(c._printed_date(date, STAMP, None), "29.02.2020")
        self.assertEqual(c._printed_date(date, STAMP, "12.03.2021"), "12.03.2021")
        number = c._block("number_block", dict(block, pattern="№ {0000}-{year}"), 600, 400)
        self.assertEqual(c._certificate_number(number, STAMP, "22", ""), "№ 0022-2020")
        self.assertEqual(c._certificate_number(number, STAMP, "22", "Т-12"), "Т-12")

    def test_two_line_template_save_and_render(self):
        self.enter(IOMP)
        c = self.cert
        pattern = r"{last_name}\n{name} {middle_name}"
        name = dict(visible=True, x=300, y=152, max_width=140, align="center", font="timesbd",
                    color="1Aa0fF", size=20, pattern=pattern)
        hidden = {"visible": False}
        template = dict(design_width=600, artwork="synthetic", title="Две строки", name_block=name,
                        date_block=hidden, number_block=hidden)
        with patch.object(c, "_artwork", return_value=(b"jpeg", 600, 400)), patch.object(c, "render"):
            c.save_template(json.dumps(template))
        saved = json.loads(self.inserted["name_block"])
        self.assertEqual(saved["pattern"], pattern)
        multiline = dict(name, pattern=pattern.replace("\\n", "\n"))
        self.assertEqual(c._block("name_block", multiline, 600, 400)["pattern"], pattern)
        person = dict(first_name="Тест", last_name="Длинная-Составная-Фамилия", middle_name=None)
        text = c._printed_name(saved, person, "")
        self.assertEqual(text, "Длинная-Составная-Фамилия\nТест")
        self.assertEqual(c._printed_name(saved, dict(person, last_name=""), None), "Тест")
        self.assertEqual(c._printed_name(saved, self.person, None), "Пример\nТест А")
        self.assertEqual(c._printed_name(saved, person, "Ручное ФИО"), "Ручное ФИО")
        self.assertEqual(c._printed_name(saved, person, r"Строка \n вторая"), "Строка\nвторая")
        cairo = SimpleNamespace(FONT_SLANT_NORMAL=0, FONT_WEIGHT_BOLD=1, FONT_WEIGHT_NORMAL=0)
        with patch.dict(sys.modules, cairocffi=cairo):
            ctx = TextContext()
            c._draw(ctx, saved, text, 2)
            first, second = ctx.drawn
            self.assertEqual(ctx.color, (26 / 255, 160 / 255, 1.0))
            self.assertEqual([first.text, second.text], text.splitlines())
            self.assertLess(first.size, second.size)
            self.assertAlmostEqual(first.width, saved["max_width"] * 2)
            self.assertAlmostEqual(first.center, saved["x"] * 2)
            self.assertAlmostEqual(second.center, saved["x"] * 2)
            self.assertLess(first.bottom, second.top)
            self.assertAlmostEqual((first.top + second.bottom) / 2, saved["y"] * 2)
            ctx = TextContext()
            c._draw(ctx, saved, "Ручное ФИО", 2)
            single, = ctx.drawn
            self.assertAlmostEqual((single.top + single.bottom) / 2, saved["y"] * 2)

    def test_format_validation(self):
        self.enter(IOMP)
        c = self.cert
        block = dict(visible=True, x=300, y=40, max_width=100, align="center", font="arial", color="aBc123",
                     size=12, pattern="{last_name} {name}")
        self.assertEqual(c._block("name_block", block, 600, 400)["pattern"], block["pattern"])
        for invalid in ({"color": "12345"}, {"color": "12zz34"}, {"color": None}, {"font": "bogus"},
                        {"pattern": r"{name}\n{other}"}, {"decline": "yes"}):
            with self.assertRaises(ValueError):
                c._block("name_block", {**block, **invalid}, 600, 400)
        for invalid in ("№ {year}", "№ {0000}-{0000}", "№ {0000}-{bad}", "№ {0000}\n"):
            with self.assertRaises(ValueError):
                c._block("number_block", dict(block, pattern=invalid), 600, 400)
        self.enter(MV)
        with self.assertRaises(ValueError):
            c._block("name_block", dict(block, pattern=c.TWO_LINE_NAME), 600, 400)

    def test_backdated_manual_creation_and_actor_are_server_owned(self):
        c = self.cert
        self.f.utils.now_datetime = lambda: datetime(2026, 2, 19, 12, 30, 10)
        for site in (MV, IOMP):
            self.enter(site)
            data = dict(template="12", member="student", issued_at=STAMP, issued_by="other",
                        issue_source="auto", date_override="19.02.2025", name_override="Имя Фамилия\nName Family",
                        number="Special-15")
            c.save_issue(json.dumps(data))
            self.assertEqual(self.inserted["issued_at"], "2026-02-19 12:30:10")
            self.assertEqual(self.inserted["issued_by"], "Administrator")
            self.assertEqual(self.inserted["issue_source"], "manual")
            self.assertEqual(self.inserted["date_override"], "19.02.2025")
            self.assertEqual(self.inserted["certificate_number"], "Special-15")
            self.assertEqual(self.inserted["name_override"], r"Имя Фамилия\nName Family")
            with patch.object(c, "_write", side_effect=lambda kind, key, fields: fields):
                updated = c.save_issue(json.dumps(dict(data, id="22", modified="v1", date_override="")))
            self.assertFalse({"issued_at", "issue_source", "issued_by", "creation"}.intersection(updated))
            self.assertEqual(updated["date_override"], "")

    def test_creation_order_and_contact_access(self):
        c = self.cert
        for site in (MV, IOMP):
            self.enter(site)
            new = Row(self.issue, name="7001", creation="2026-01-03 01:02:03", issue_source="manual",
                      issued_by="employee", date_override="10.02.2019")
            auto = Row(self.issue, name="7002", creation="2026-01-02 01:02:03", issue_source="auto")
            with patch.object(self.f, "get_list", side_effect=lambda kind, **kw:
                              [self.template] if kind == self.template_type else [auto, self.issue, new]), \
                 patch.object(c, "_staff_names", return_value={"employee": "Сотрудник"}):
                rows = c.registry()["issues"]
                self.assertEqual([r["issue_source"] for r in rows], ["manual", "auto", "import"])
                self.assertEqual(rows[0]["created_at"], new.creation)
                self.assertEqual(rows[0]["printed_date"], "10.02.2019")
                self.assertEqual(rows[0]["issued_by"], "Сотрудник")
                self.assertEqual(rows[1]["issued_by"], "")
                self.assertEqual(rows[2]["created_at"], STAMP)
                self.assertEqual(rows[2]["contact_url"], "/lms/settings/contacts/135")
                with patch.object(c, "_contact_access", return_value=False):
                    self.assertFalse(any(r["contact_url"] for r in c.registry()["issues"]))
            self.assertTrue(c._contact_url(Row(self.issue, source_contact_id="")).endswith("open_contact?issue=22"))
            self.assertFalse(c._contact_url(Row(self.issue, source_contact_id="1/../2")))

    def test_multiline_date_and_override_validation(self):
        self.enter(MV)
        c = self.cert
        for text in ("Иванов\nIvanov", "Иванов\r\nIvanov", r"Иванов\nIvanov"):
            self.assertEqual(c._manual_name(text), r"Иванов\nIvanov")
            self.assertEqual(c._printed_name({"decline": True}, {}, c._manual_name(text)), "Иванов\nIvanov")
        for bad in ("a\nb\nc\nd\ne", "x" * 141, r"\n", "a<b", None):
            with self.assertRaises(ValueError):
                c._manual_name(bad)
        for bad in ("01.02.2025 09:30", "2025-02-29", "31.04.2024", "2025-12-29T10:09:00"):
            with self.assertRaises(ValueError):
                c._manual_date(bad)
        self.assertEqual(c._printed_date({"format": "%d.%m.%Y"}, STAMP, "2024-02-29"), "29.02.2024")

    def test_mv_bilingual_names_fit_the_measured_blank_area(self):
        self.enter(MV)
        c = self.cert
        cairo = SimpleNamespace(FONT_SLANT_NORMAL=0, FONT_WEIGHT_BOLD=1, FONT_WEIGHT_NORMAL=0)
        with patch.dict(sys.modules, cairocffi=cairo):
            for digest, (y, top, bottom) in c._MV_NAME_BANDS.items():
                block = dict(visible=True, x=320, y=y/1.5, align="center", font="timesbd",
                             max_width=440, size=20, color="000000")
                fitted = c._multiline_box(block, digest, 1.5)
                ctx = TextContext()
                c._draw(ctx, fitted, "Фамилия Имя\nFamily Name", 1.5)
                first, second = ctx.drawn
                self.assertGreater(first.top, top + 4)
                self.assertLess(first.bottom, second.top)
                self.assertLess(second.bottom, bottom - 4)
                self.assertAlmostEqual(first.center, 480)
                self.assertAlmostEqual(second.center, 480)
                moved = dict(block, y=100)
                self.assertIs(c._multiline_box(moved, digest, 1.5), moved)

    def test_usage_validation_and_permission(self):
        self.enter(IOMP)
        c = self.cert
        refs = [dict(kind="course", id="c"), dict(kind="lesson", id="l")]
        course = Row(name="c", title="Курс", custom_lms_id="120", custom_avo_account="iomp", custom_avo_id="120")
        lesson = Row(name="l", title="Урок", course="c", custom_lms_id="13", custom_avo_id="13", custom_avo_account="iomp")
        self.table.update({"LMS Course": course, "Course Lesson": lesson})
        self.template.update(usage_refs=c._encode_usage(refs))
        menu = c.template_detail("12")["usage"]
        self.assertEqual(menu[1]["url"], "/lms/courses/avo/120/lessons/13")
        self.assertEqual(menu[1]["course_title"], "Курс")
        course["custom_avo_account"] = "mastervision"
        for invalid in (refs, refs * 2, [{"kind": "User", "id": "admin"}], None):
            with self.assertRaises(ValueError):
                c._encode_usage(invalid)
        self.f.session.user = "student"
        with self.assertRaises(PermissionError):
            c.search_usage("Курс")
        with self.assertRaises(PermissionError):
            c.open_contact("22")


if __name__ == "__main__":
    unittest.main()
