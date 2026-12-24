"""Read local AVO course archives and print only [course, lesson, template] IDs.

Run from the workspace root or pass the exports/lesson-content directory.
The archives stay local. Check the IDs against the destination school before
importing. The bindings describe existing usage, not automatic award triggers.
"""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import zlib


ORIGINS = {"iomp": "https://shop.iomp.ru", "mastervision": "https://shop.mastervision.su"}
SETTING = "TrainingLessons[issueCertificate]"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def positive(value):
    require(type(value) is int and value > 0, "Expected a positive source ID")
    return value


def index_course(info, course, lessons):
    require(positive(info["course_id"]) == course, "Wrong course")
    for entry in info["lessons"]:
        raw = entry["raw"]
        lesson = positive(entry["id"])
        require(raw["id_training"] == course and raw["id_training_lessons"] == lesson,
                "Inconsistent course tree")
        # Course trees indicate whether the rule exists. Only the corresponding
        # lesson form exposes the selected template ID. A template name or a
        # link to the personal certificate directory is never a binding.
        active = raw["CertificateIssueRule"] is not None
        key = course, lesson
        require(lessons.setdefault(key, active) == active, "Conflicting duplicate in course tree")


def read_template(account, course, lesson, form):
    data = form["payload"]
    require(data["account"] == account and data["source_origin"] == ORIGINS[account]
            and data["course_id"] == course and data["lesson_id"] == lesson, "Wrong lesson source")
    fields = [field for field in form["settings"] if field["attrs"].get("name") == SETTING]
    require(len(fields) == 1 and fields[0]["tag"] == "select", "Missing or ambiguous certificate setting")
    selected = [item["attrs"]["value"] for item in fields[0]["options"] if "selected" in item["attrs"]]
    if not selected or selected == [""]:
        return None
    require(len(selected) == 1 and re.fullmatch("[1-9][0-9]*", selected[0]), "Invalid template choice")
    return int(selected[0])


def collect(account, courses, lessons, load, full):
    output = []
    checked = 0
    for (course, lesson), active in sorted(lessons.items()):
        if not active and not full:
            continue
        selected = read_template(account, course, lesson, load(course, lesson))
        checked += 1
        require(active == bool(selected), "Course rule disagrees with the selected option")
        if selected:
            output.append([course, lesson, selected])
    print(account, "courses", courses, "unique lesson pairs", len(lessons),
          "forms checked", checked, "bindings", len(output),
          "templates", len({entry[2] for entry in output}), file=sys.stderr)
    return output


def iomp(root, full):
    captures = root / "iomp" / "captured"
    folders, lessons = {}, {}
    for folder in captures.glob("course-*"):
        # A few courses were captured more than once. Use a single consistent
        # snapshot for both the outline and all its lesson forms.
        latest = max(folder.glob("*/course.json"))
        status = json.loads(latest.with_name("capture-status.json").read_bytes())
        course = positive(status["course_id"])
        require(folder.name == f"course-{course}" and course not in folders and status["account"] == "iomp"
                and status["outline_verified"] is True and not status["issues"], "Incomplete IOMP capture")
        info = json.loads(latest.read_bytes())
        require(set(status["lesson_ids"]) == set(status["saved"]) == set(info["lesson_ids"])
                == {item["id"] for item in info["lessons"]}, "Inconsistent IOMP coverage")
        folders[course] = latest.parent
        index_course(info, course, lessons)
    require(folders and lessons, "Empty IOMP capture")

    def load(course, lesson):
        return json.loads((folders[course] / f"lesson-{lesson}.json").read_bytes())

    return collect("iomp", len(folders), lessons, load, full)


def unpack(row):
    raw = zlib.decompress(row["payload"])
    require(hashlib.sha256(raw).hexdigest() == row["digest"], "Corrupt MV capture")
    data = json.loads(raw)
    require(data["account"] == "mastervision" and data["origin"] == ORIGINS["mastervision"]
            and data["verified"] is True, "Unverified MV source")
    return data["parsed"]


def mastervision(root, full):
    archive = root / "mastervision-migration" / "mastervision-migration.sqlite"
    wal = archive.with_name(archive.name + "-wal")
    require(not wal.exists() or not wal.stat().st_size, "Use a quiescent MV archive")
    with closing(sqlite3.connect(archive.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        require(db.execute("SELECT account, origin, site FROM meta").fetchall()
                == [("mastervision", ORIGINS["mastervision"], "my-lk.mastervision.su")], "Wrong MV archive")
        db.row_factory = sqlite3.Row
        # The archive contains previous and failed captures too. Only the exact
        # course-and-lessons pair in the completed checkpoint may be imported.
        courses, lessons, digests = set(), {}, {}
        for row in db.execute("""
            SELECT c.course, c.digest, c.payload, p.lesson_digests
            FROM course_checkpoints p
            JOIN courses t ON t.id = p.course AND t.source_digest = p.course_digest
            JOIN captures c ON c.kind = 'course' AND c.course = p.course
                           AND c.lesson = 0 AND c.digest = p.course_digest
        """):
            course = positive(row["course"])
            courses.add(course)
            info = unpack(row)
            pairs = json.loads(row["lesson_digests"])
            require([pair[0] for pair in pairs] == info["lesson_ids"]
                    == [entry["id"] for entry in info["lessons"]], "Inconsistent MV coverage")
            index_course(info, course, lessons)
            digests.update({(course, lesson): digest for lesson, digest in pairs})
        require(courses and lessons and len(courses) == db.execute("SELECT COUNT(*) FROM courses").fetchone()[0],
                "Incomplete MV capture")

        def load(course, lesson):
            row = db.execute("SELECT digest, payload FROM captures WHERE kind='lesson' "
                             "AND course=? AND lesson=? AND digest=?", (course, lesson, digests[course, lesson])).fetchone()
            require(row is not None, "Missing MV lesson form")
            return unpack(row)

        return collect("mastervision", len(courses), lessons, load, full)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=Path("exports/lesson-content"))
    parser.add_argument("--full", action="store_true", help="Also inspect lessons whose course reports no rule")
    args = parser.parse_args()
    usage = {key: fn(args.directory, args.full) for key, fn in (("iomp", iomp), ("mastervision", mastervision))}
    print(json.dumps(usage, separators=(",", ":")))
