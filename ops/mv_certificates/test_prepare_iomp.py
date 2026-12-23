"""Check the IOMP data boundary with synthetic records only."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import ModuleType, SimpleNamespace

try:
    from PIL import Image
except ImportError:
    Image = None


@unittest.skipUnless(Image, "Pillow is needed to validate the editor export")
class PrepareIomp(unittest.TestCase):
    def setUp(self):
        import prepare_iomp
        self.pack = prepare_iomp.pack
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.art = Path(folder.name)
        for key in ("12", "49"):
            Image.new("RGB", (1057, 750)).save(self.art / (key + ".jpg"))
        design = dict(dims=[648.4, 460.08, 1057, 750], url="private",
                      layout=[["certUserName", 40, 200, 310, 34],
                              ["certDate", -12, -1, 0, 0], ["certNumber", 40, 380, 71, 18]],
                      f=dict(certificate="Same title", nameTemplate=prepare_iomp.FULL,
                             nameTextAlign="center", nameFontFace="timesbd", nameFontSize="25",
                             nameFontColor="000000", useCertDate=False, useCertNumber=True,
                             certNumberFontFace="timesbd", certNumberFontSize="13",
                             certNumberFontColor="111111", certNumberTemplate="№ {0000}-{year}",
                             changeNameForm=True))
        self.form = dict(id_certificate="49", name_override="", number_override="", date_override="")
        self.source = dict(meta={"12": design, "49": design}, contacts={}, forms={"10": self.form},
                           printed={"10": ["Тесту", "", "№ 0010-2024"]},
                           rows=[[10, 123, "Same  title", "2024-10-10 10:10:10"]])

    def test_id_from_form_not_title_or_order(self):
        result = self.pack(self.source, self.art, True)
        self.assertEqual(result["issues"]["10"]["certificate_template"], "49")
        self.assertNotIn("private", json.dumps(result))
        template = result["templates"]["49"]
        self.assertTrue(json.loads(template["name_block"])["decline"])
        self.assertEqual(json.loads(template["date_block"]), {"visible": False})
        self.assertEqual(json.loads(template["number_block"])["pattern"], "№ {0000}-{year}")
        with self.assertRaises(ValueError):
            self.pack(dict(self.source, forms={}), self.art, True)

    def test_duplicate_and_missing_observations(self):
        with self.assertRaises(ValueError):
            self.pack(dict(self.source, rows=self.source["rows"] * 2), self.art, True)
        with self.assertRaises(ValueError):
            self.pack(dict(self.source, printed={}, forms={}, meta={"12": self.source["meta"]["12"]}), self.art)
        form = self.pack(dict(self.source, printed={}), self.art, True)["issues"]["10"]
        self.assertIsNone(form["observed"])
        self.assertEqual(form["overrides"]["name_override"], "")


class PrintReconciliation(unittest.TestCase):
    def setUp(self):
        self.cert = SimpleNamespace(BLOCKS=("name", "date", "number"),
                                    _printed_name=lambda b, p, o: o or p,
                                    _printed_date=lambda b, d, o: o or "02.01.2024",
                                    _certificate_number=lambda b, d, k, o: o or "№ 0012-2024",
                                    _line=lambda v, *args: v.strip())
        mod = ModuleType("migrate_iomp_test")
        mod.cert = self.cert
        with patch.dict(sys.modules, frappe=ModuleType("frappe")):
            exec(compile(Path(__file__).with_name("migrate_iomp.py").read_bytes(), "migrate_iomp.py", "exec"),
                 mod.__dict__)
        self.compare = mod.compare
        self.design = dict.fromkeys(self.cert.BLOCKS, '{"visible":true}')
        self.form = dict(name_override="", date_override="", number_override="")
        self.row = dict(issued_at="2024-01-02 12:34:56", overrides=None,
                        observed=["До смены", "02.01.2024", "№ 0012-2024"])

    def read(self, row):
        return self.compare(row, "12", "После смены", self.design)

    def test_profile_difference_must_be_checked_and_never_frozen(self):
        self.assertEqual(self.read(dict(self.row)), "N")
        row = dict(self.row, overrides=self.form)
        self.assertEqual(self.read(row), "profile")
        self.assertEqual(row["name_override"], "")
        self.assertEqual(row["certificate_number"], "")

    def test_manual_number_does_not_change_issued_at(self):
        row = dict(self.row, overrides=dict(self.form, name_override="До смены", number_override="A1"),
                   observed=["До смены", "02.01.2024", "A1"])
        self.assertEqual(self.read(row), "")
        self.assertEqual(row["issued_at"], self.row["issued_at"])
        self.assertEqual(row["certificate_number"], "A1")
        self.assertEqual(self.read(dict(self.row, overrides=self.form, observed=None)), "form")
        with self.assertRaises(ValueError):
            self.read(dict(self.row, observed=None))


if __name__ == "__main__":
    unittest.main()
