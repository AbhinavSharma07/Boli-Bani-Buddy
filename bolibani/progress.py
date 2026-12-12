import json
import sqlite3
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "progress.db"
WEAK_STATUSES = {"wrong", "unclear", "missed"}
WEAK_WORDS = 12
MAX_NAME = 40

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(id),
    bani TEXT NOT NULL,
    line_id INTEGER NOT NULL,
    score INTEGER NOT NULL,
    counted INTEGER NOT NULL,
    words TEXT NOT NULL,
    created TEXT NOT NULL,
    first INTEGER
);
CREATE INDEX IF NOT EXISTS attempts_student ON attempts(student_id, bani, line_id);
"""


class ProgressStore:
    def __init__(self, path=DEFAULT_DB, now=lambda: datetime.now(timezone.utc)):
        self.now = now
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)
            if "first" not in {r["name"] for r in self.db.execute("PRAGMA table_info(attempts)")}:
                self.db.execute("ALTER TABLE attempts ADD COLUMN first INTEGER")
                self.db.commit()

    def students(self, ids=None):
        query, args = "SELECT id, name FROM students", ()
        if ids is not None:
            query += f" WHERE id IN ({','.join('?' * len(ids))})"
            args = tuple(ids)
        with self.lock:
            rows = self.db.execute(query + " ORDER BY name", args).fetchall()
        return [dict(r) for r in rows]

    def add_student(self, name):
        name = _clean_name(name)
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO students(name, created) VALUES (?, ?)",
                            (name, self.now().isoformat(timespec="seconds")))
            self.db.commit()
            row = self.db.execute("SELECT id, name FROM students WHERE name = ?", (name,)).fetchone()
        return dict(row)

    def rename_student(self, student_id, name):
        name = _clean_name(name)
        with self.lock:
            taken = self.db.execute("SELECT id FROM students WHERE name = ? AND id != ?", (name, student_id)).fetchone()
            if taken:
                raise ValueError("Another student already has that name.")
            self.db.execute("UPDATE students SET name = ? WHERE id = ?", (name, student_id))
            self.db.commit()
        return {"id": student_id, "name": name}

    def remove_student(self, student_id):
        with self.lock:
            self.db.execute("DELETE FROM attempts WHERE student_id = ?", (student_id,))
            self.db.execute("DELETE FROM students WHERE id = ?", (student_id,))
            self.db.commit()

    def student(self, student_id):
        with self.lock:
            row = self.db.execute("SELECT id, name FROM students WHERE id = ?", (student_id,)).fetchone()
        return dict(row) if row else None

    def record(self, student_id, bani, line_id, result, first=None):
        words = [[w["text"], w["spoken"], w["status"], w["score"]] for w in result["words"]]
        with self.lock:
            self.db.execute(
                "INSERT INTO attempts(student_id, bani, line_id, score, counted, words, created, first)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (student_id, bani, line_id, result["score"], int(not result.get("off_target")),
                 json.dumps(words, ensure_ascii=False), self.now().isoformat(timespec="seconds"), first),
            )
            self.db.commit()

    def summary(self, student_id, bani=None, tz_minutes=None):
        with self.lock:
            rows = self.db.execute(
                "SELECT bani, line_id, score, words, created, first FROM attempts"
                " WHERE student_id = ? AND counted = 1 ORDER BY id", (student_id,),
            ).fetchall()

        zone = timezone(timedelta(minutes=tz_minutes)) if tz_minutes is not None else None
        today = _local(self.now(), zone).date()
        best, days, today_lines = {}, set(), set()
        whole_lines = 0
        words = defaultdict(lambda: {"misses": 0, "attempts": 0, "last": None})
        for r in rows:
            whole = r["first"] is None
            whole_lines += whole
            day = _local(datetime.fromisoformat(r["created"]), zone).date()
            days.add(day)
            if day == today and whole:
                today_lines.add((r["bani"], r["line_id"]))
            if bani and r["bani"] != bani:
                continue
            if whole:
                best[r["line_id"]] = max(best.get(r["line_id"], 0), r["score"])
            for index, (text, spoken, status, _) in enumerate(json.loads(r["words"]), start=r["first"] or 0):
                if status in ("cut", "unchecked"):
                    continue
                w = words[(r["line_id"], index)]
                w.update(text=text, spoken=spoken, last=status)
                w["attempts"] += 1
                w["misses"] += status in WEAK_STATUSES

        weak = sorted(
            ({"line_id": line_id, "index": index, **w} for (line_id, index), w in words.items()
             if w["last"] in WEAK_STATUSES),
            key=lambda w: (-w["misses"], w["line_id"], w["index"]),
        )[:WEAK_WORDS]
        return {
            "best": best,
            "streak": _streak(days, today),
            "today_lines": len(today_lines),
            "attempts": whole_lines,
            "weak_words": weak,
        }


def _clean_name(name):
    name = " ".join(name.split())
    if not name:
        raise ValueError("Please enter a name.")
    if len(name) > MAX_NAME:
        raise ValueError(f"Please use a name of {MAX_NAME} characters or fewer.")
    return name


def _local(moment, zone):
    return moment.astimezone(zone)


def _streak(days, today):
    day = today if today in days else today - timedelta(days=1)
    streak = 0
    while day in days:
        streak += 1
        day -= timedelta(days=1)
    return streak
