from datetime import datetime, timedelta

import pytest

from bolibani.progress import ProgressStore


class Clock:
    def __init__(self):
        self.t = datetime(2026, 10, 20, 9, 0)

    def __call__(self):
        return self.t

    def days(self, n):
        self.t += timedelta(days=n)


def result(score, statuses, off_target=False):
    return {
        "score": score,
        "off_target": off_target,
        "words": [{"text": f"w{i}", "spoken": f"s{i}", "status": s, "score": score} for i, s in enumerate(statuses)],
    }


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    return ProgressStore(tmp_path / "p.db", now=clock)


def test_students_are_unique_by_name(store):
    a = store.add_student("  Simran  Kaur ")
    b = store.add_student("simran kaur")
    assert a == b == {"id": a["id"], "name": "Simran Kaur"}
    store.add_student("Arjan")
    assert [s["name"] for s in store.students()] == ["Arjan", "Simran Kaur"]
    with pytest.raises(ValueError):
        store.add_student("   ")


def test_best_score_per_line(store):
    s = store.add_student("A")["id"]
    store.record(s, "japji_sahib", 14, result(60, ["correct"]))
    store.record(s, "japji_sahib", 14, result(85, ["correct"]))
    store.record(s, "japji_sahib", 14, result(70, ["correct"]))
    store.record(s, "other_bani", 900, result(50, ["correct"]))
    assert store.summary(s, "japji_sahib")["best"] == {14: 85}
    assert store.summary(s)["best"] == {14: 85, 900: 50}


def test_off_target_is_not_counted(store):
    s = store.add_student("A")["id"]
    store.record(s, "japji_sahib", 14, result(0, ["missed"], off_target=True))
    summary = store.summary(s)
    assert summary["best"] == {} and summary["attempts"] == 0 and summary["streak"] == 0


def test_streak_and_today(store, clock):
    s = store.add_student("A")["id"]
    for _ in range(3):
        store.record(s, "japji_sahib", 14, result(80, ["correct"]))
        clock.days(1)
    assert store.summary(s)["streak"] == 3
    assert store.summary(s)["today_lines"] == 0
    store.record(s, "japji_sahib", 14, result(80, ["correct"]))
    store.record(s, "japji_sahib", 15, result(80, ["correct"]))
    store.record(s, "japji_sahib", 15, result(90, ["correct"]))
    assert store.summary(s)["streak"] == 4
    assert store.summary(s)["today_lines"] == 2
    clock.days(2)
    assert store.summary(s)["streak"] == 0


def test_weak_words_clear_once_correct(store):
    s = store.add_student("A")["id"]
    store.record(s, "japji_sahib", 14, result(50, ["correct", "wrong", "unclear", "cut"]))
    store.record(s, "japji_sahib", 14, result(60, ["correct", "wrong", "correct", "cut"]))
    weak = store.summary(s, "japji_sahib")["weak_words"]
    assert [(w["line_id"], w["index"], w["text"], w["misses"], w["attempts"]) for w in weak] == [(14, 1, "w1", 2, 2)]
    store.record(s, "japji_sahib", 14, result(90, ["correct", "correct", "correct", "correct"]))
    assert store.summary(s, "japji_sahib")["weak_words"] == []


def test_students_are_separate(store):
    a = store.add_student("A")["id"]
    b = store.add_student("B")["id"]
    store.record(a, "japji_sahib", 14, result(80, ["correct"]))
    assert store.summary(b)["best"] == {}


def test_name_length_is_limited(store):
    assert store.add_student("A" * 40)["name"] == "A" * 40
    with pytest.raises(ValueError, match="40 characters"):
        store.add_student("A" * 41)


def test_students_can_be_filtered_by_id(store):
    a = store.add_student("A")["id"]
    store.add_student("B")
    assert [s["name"] for s in store.students([a])] == ["A"]
    assert store.students([]) == []


def test_days_follow_the_students_timezone(tmp_path):
    from datetime import timezone
    recited = datetime(2026, 10, 20, 20, 0, tzinfo=timezone.utc)
    later = datetime(2026, 10, 21, 3, 0, tzinfo=timezone.utc)
    moments = iter([recited, recited, later, later])
    store = ProgressStore(tmp_path / "tz.db", now=lambda: next(moments))
    s = store.add_student("A")["id"]
    store.record(s, "japji_sahib", 14, result(80, ["correct"]))
    assert store.summary(s, tz_minutes=330)["today_lines"] == 1
    assert store.summary(s, tz_minutes=0)["today_lines"] == 0


def test_rename_and_remove_student(store):
    a = store.add_student("Diksha")["id"]
    b = store.add_student("Arjan")["id"]
    store.record(a, "japji_sahib", 14, result(90, ["correct"]))
    assert store.rename_student(a, "  Diksha  Kaur ") == {"id": a, "name": "Diksha Kaur"}
    assert store.rename_student(a, "diksha kaur")["name"] == "diksha kaur"
    with pytest.raises(ValueError):
        store.rename_student(a, "arjan")
    with pytest.raises(ValueError):
        store.rename_student(a, " ")
    store.remove_student(a)
    assert store.students() == [{"id": b, "name": "Arjan"}]
    assert store.summary(a)["attempts"] == 0


def test_word_practice_clears_weak_words_but_not_best_score(store):
    s = store.add_student("A")["id"]
    store.record(s, "japji_sahib", 14, result(50, ["correct", "wrong", "correct"]))
    assert [w["index"] for w in store.summary(s, "japji_sahib")["weak_words"]] == [1]
    store.record(s, "japji_sahib", 14, result(95, ["correct"]), first=1)
    summary = store.summary(s, "japji_sahib")
    assert summary["weak_words"] == []
    assert summary["best"] == {14: 50} and summary["attempts"] == 1 and summary["today_lines"] == 1


def test_old_database_gains_practice_column(tmp_path):
    import sqlite3
    db = sqlite3.connect(tmp_path / "old.db")
    db.executescript("CREATE TABLE attempts (id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL, bani TEXT NOT NULL,"
                     " line_id INTEGER NOT NULL, score INTEGER NOT NULL, counted INTEGER NOT NULL, words TEXT NOT NULL,"
                     " created TEXT NOT NULL);")
    db.close()
    store = ProgressStore(tmp_path / "old.db")
    s = store.add_student("A")["id"]
    store.record(s, "japji_sahib", 14, result(90, ["correct"]), first=0)
    assert store.summary(s)["best"] == {}
