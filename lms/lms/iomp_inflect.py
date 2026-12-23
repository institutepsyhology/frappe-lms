"""Russian recipient names for IOMP certificates. No profile writes or external services."""

import re


_IOMP_NAME_KEYS = ("first_name", "middle_name", "last_name")
_IOMP_PARTICLES = frozenset("де дель да ди ла ле фон ван дер тер оглы улы кызы кизи гызы ибн бин".split())
_IOMP_MALE_A = frozenset(
    "никита илья фома лука савва кузьма данила добрыня гаврила иона иуда ерема ерёма".split()
)
_IOMP_FEMALE_CONSONANT = frozenset(
    "любовь нинель асель айгуль гульнар гулнар раушан анаит алис эстель эстер николь "
    "руфь рашель эдит кармен мерседес мишель лилит нелли карин жасмин".split()
)
_IOMP_SPECIAL_NAMES = {"павел": "павлу", "лев": "льву", "пётр": "петру", "петр": "петру"}
_IOMP_CONSONANTS = "бвгджзклмнпрстфхцчшщ"


def _iomp_gender(person):
    """Use a patronymic first. It disambiguates names and invariant surnames."""
    parent = person["middle_name"].lower()
    if parent.endswith(("вна", "чна", "кызы", "кизи", "гызы")):
        return "f"
    if parent.endswith(("ич", "оглы", "улы")):
        return "m"
    first = re.split(r"[\s\-‐‑]", person["first_name"].lower())[0]
    surname = person["last_name"].lower()
    if first in _IOMP_MALE_A:
        return "m"
    if first in _IOMP_FEMALE_CONSONANT:
        return "f"
    if len(first) > 1 and first.endswith(("а", "я")) and first not in ("саша", "женя", "валя", "слава"):
        return "f"
    if surname.endswith(("ова", "ева", "ёва", "ина", "ына", "ая", "яя")):
        return "f"
    if surname.endswith(("ов", "ев", "ёв", "ин", "ын", "ский", "цкий", "ый")):
        return "m"
    if len(first) > 1 and re.fullmatch("[а-яё]+", first):
        if first.endswith(("а", "я")):
            return "f"
        if first[-1] in _IOMP_CONSONANTS + "йь":
            return "m"
    return None


def _iomp_given(word, gender):
    if word in _IOMP_SPECIAL_NAMES:
        return _IOMP_SPECIAL_NAMES[word]
    if word.endswith("ия"):
        return word[:-1] + "и"
    if word.endswith(("а", "я")):
        return word[:-1] + "е"
    if word.endswith("ь") and gender == "f":
        return word[:-1] + "и"
    if gender == "m":
        if word.endswith(("й", "ь")):
            return word[:-1] + "ю"
        if word[-1] in _IOMP_CONSONANTS:
            return word + "у"
    return word


def _iomp_surname(word, gender):
    if word.endswith(("ых", "их", "иа", "уа", "оа", "еа", "аа")):
        return word
    if word.endswith(("ова", "ева", "ёва", "ина", "ына")):
        return word[:-1] + "ой"
    if word.endswith("ая"):
        return word[:-2] + "ой"
    if word.endswith("яя"):
        return word[:-2] + "ей"
    if word.endswith("ия"):
        return word[:-1] + "и"
    if word.endswith(("а", "я")):
        return word[:-1] + "е"
    if gender != "m":
        return word
    if word.endswith(("ый", "кий", "гий", "хий")) or (word.endswith("ой") and len(word) > 4):
        return word[:-2] + "ому"
    if word.endswith("ий"):
        return word[:-2] + "ему"
    if word.endswith(("ь", "й")):
        return word[:-1] + "ю"
    if word[-1] in _IOMP_CONSONANTS:
        return word + "у"
    return word


def _iomp_word(token, field, gender):
    word = token.lower()
    if len(word) < 2 or word in _IOMP_PARTICLES or not re.fullmatch("[а-яё]+", word):
        return token
    if field == "last_name":
        result = _iomp_surname(word, gender)
    elif field == "middle_name":
        if word.endswith(("вна", "чна")):
            result = word[:-1] + "е"
        elif word.endswith("ич"):
            result = word + "у"
        else:
            return token
    else:
        result = _iomp_given(word, gender)
    if result == word:
        return token
    if token.isupper():
        return result.upper()
    return result.capitalize() if token[0].isupper() else result


def inflect_person(person):
    """Return only the three name fields. Keep initials, particles and non-Russian words intact."""
    fields = {key: str(person.get(key) or "").strip() for key in _IOMP_NAME_KEYS}
    gender = _iomp_gender(fields)
    return {
        key: "".join(_iomp_word(token, key, gender) for token in re.split(r"([\s\-‐‑]+)", value))
        for key, value in fields.items()
    }
