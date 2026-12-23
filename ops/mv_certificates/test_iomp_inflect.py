"""Offline examples for Russian dative certificate fields. All fixtures are synthetic."""

import importlib.util
from pathlib import Path
import unittest


MODULE = Path(__file__).resolve().parents[2] / "lms" / "lms" / "iomp_inflect.py"
SPEC = importlib.util.spec_from_file_location("iomp_inflect", MODULE)
inflection = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(inflection)
KEYS = ("last_name", "first_name", "middle_name")


class InflectTests(unittest.TestCase):
    def check_fields(self, source, expected):
        original = dict(zip(KEYS, source.split("|")))
        result = inflection.inflect_person(original.copy())
        self.assertEqual(result, dict(zip(KEYS, expected.split("|"))))

    def test_feminine(self):
        for source, expected in (
            ("Тестова|Анна|Ивановна", "Тестовой|Анне|Ивановне"),
            ("Примерина|Мария|Сергеевна", "Примериной|Марии|Сергеевне"),
            ("Северская|Наталья|Ильинична", "Северской|Наталье|Ильиничне"),
            ("Зимняя|Софья|Кузьминична", "Зимней|Софье|Кузьминичне"),
            ("Пчёлкина|Любовь|Павловна", "Пчёлкиной|Любови|Павловне"),
            ("Светлая|Анастасия|Никитична", "Светлой|Анастасии|Никитичне"),
        ):
            with self.subTest(sample=source):
                self.check_fields(source, expected)

    def test_masculine(self):
        for source, expected in (
            ("Тестов|Алексей|Иванович", "Тестову|Алексею|Ивановичу"),
            ("Примерин|Игорь|Сергеевич", "Примерину|Игорю|Сергеевичу"),
            ("Северский|Илья|Ильич", "Северскому|Илье|Ильичу"),
            ("Зимний|Лев|Михайлович", "Зимнему|Льву|Михайловичу"),
            ("Пчёлкин|Пётр|Павлович", "Пчёлкину|Петру|Павловичу"),
            ("Светлый|Павел|Никитич", "Светлому|Павлу|Никитичу"),
            ("Толстой|Евгений|Васильевич", "Толстому|Евгению|Васильевичу"),
        ):
            with self.subTest(sample=source):
                self.check_fields(source, expected)

    def test_missing_fields(self):
        self.assertEqual(inflection.inflect_person({}), dict.fromkeys(KEYS, ""))
        self.check_fields("Петрова|Галина|", "Петровой|Галине|")
        self.check_fields("Петров|Андрей|", "Петрову|Андрею|")
        self.check_fields("Ткач|Никита|", "Ткачу|Никите|")
        self.check_fields("Ткач|Ирина|", "Ткач|Ирине|")
        self.check_fields("|Любовь|", "|Любови|")
        self.check_fields("Петров||", "Петрову||")
        self.check_fields("Смирнова||", "Смирновой||")
        self.check_fields("Ким||", "Ким||")

    def test_invariable_names_and_gender_dependent_surnames(self):
        self.check_fields("Иваненко|Марина|", "Иваненко|Марине|")
        self.check_fields("Черных|Юрий|", "Черных|Юрию|")
        self.check_fields("Браун|Саша|Олеговна", "Браун|Саше|Олеговне")
        self.check_fields("Браун|Саша|Олегович", "Брауну|Саше|Олеговичу")
        self.check_fields("Ткач|А.|И.", "Ткач|А.|И.")
        self.check_fields("Example|Anna|", "Example|Anna|")

    def test_compounds_and_capitalisation(self):
        self.check_fields("Двойнова-Белая|Анна-Мария|", "Двойновой-Белой|Анне-Марии|")
        self.check_fields("фон Пример|Александр|", "фон Примеру|Александру|")
        self.check_fields("СЕВЕРСКАЯ|ИРИНА|ВАЛЕРЬЕВНА", "СЕВЕРСКОЙ|ИРИНЕ|ВАЛЕРЬЕВНЕ")
        self.check_fields("примеров|павел|петрович", "примерову|павлу|петровичу")

    def test_no_profile_mutation_or_extra_data(self):
        profile = {"last_name": " Тестова ", "first_name": "Анна", "middle_name": None, "other": "ignored"}
        before = profile.copy()
        self.assertEqual(inflection.inflect_person(profile),
                         {"last_name": "Тестовой", "first_name": "Анне", "middle_name": ""})
        self.assertEqual(profile, before)


if __name__ == "__main__":
    unittest.main()
