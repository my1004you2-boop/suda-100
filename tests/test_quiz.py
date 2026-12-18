"""단어장 복습 퀴즈."""

import random
from datetime import datetime, timedelta

from talk import quiz, vocab
from talk.store import Store

NOW = datetime(2026, 12, 19, 20, 0)


def item(text, meaning="", corrected="", sentence="", created=NOW - timedelta(days=2), **kw):
    it = vocab._new_item(text, created, meaning_ko=meaning,
                         context={"corrected": corrected, "sentence": sentence, "original": ""})
    it.update(kw)
    return it


def test_too_few_items():
    assert quiz.build([item("went", "갔다")], NOW) == []


def test_question_kinds_and_answers():
    items = [item("went", "갔다", "I went home.", "I go home."), item("have (food)", "먹다"),
             item("figure out", "알아내다"), item("catch up", "근황을 나누다")]
    qs = quiz.build(items, NOW, random.Random(1))
    assert len(qs) == 4
    for q in qs:
        assert q["options"][q["answer"]] in (q["text"], "I went home.")
        if q["type"] == "blank":
            assert quiz.BLANK in q["question"]
        if q["type"] == "meaning":
            assert q["question"] == q["meaning_ko"]


def test_natural_only_when_no_meaning():
    items = [item("I didn't get much sleep", corrected="I didn't get much sleep", sentence="i can't sleep well"),
             item("x y", corrected="")]
    qs = quiz.build(items, NOW, random.Random(0))
    assert [q["type"] for q in qs] == ["natural"]
    assert qs[0]["options"][qs[0]["answer"]] == "I didn't get much sleep"


def test_due_items_first():
    fresh = item("fresh", "새", created=NOW)
    old = item("old", "옛", created=NOW - timedelta(days=5))
    other = item("other", "다른", created=NOW)
    qs = quiz.build([fresh, other, old], NOW, random.Random(0), size=1)
    assert qs[0]["text"] == "old"


def test_record_quiz_updates_status(tmp_path):
    store = Store(tmp_path)
    it, _ = vocab.add(store, "figure out", NOW)
    assert vocab.is_due(it, NOW + timedelta(days=1))
    r = vocab.record_quiz(store, it["id"], True, NOW)
    assert r["status"] == "reviewing" and r["promoted"]
    saved = vocab.load(store)["items"][0]
    assert saved["last_reviewed"].startswith("2026-12-19")
    assert not vocab.is_due(saved, NOW + timedelta(days=2))
    assert vocab.is_due(saved, NOW + timedelta(days=3))
    assert vocab.record_quiz(store, it["id"], False, NOW)["promoted"] is False
    assert vocab.record_quiz(store, "nope", True, NOW) is None
