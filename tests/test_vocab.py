"""단어장: 자동 저장·합치기·되돌리기, 사용 감지, 학습 단계, 예전 실수 기록 옮기기."""

from datetime import datetime

from talk import vocab
from talk.models import Mistake
from talk.store import Store

NOW = datetime(2026, 12, 19, 20, 0)


def mk(key="go_past", original="go", native="went", area="grammar", expr="went", **kw):
    return Mistake(key, original, native, area, error_type=kw.pop("error_type", "tense"), expr=expr,
                   meaning_ko=kw.pop("meaning_ko", "갔다"), **kw)


def test_correction_is_saved_and_repeat_counts(tmp_path):
    store = Store(tmp_path)
    saved = vocab.save_corrections(store, [mk()], NOW, sentence="I go there yesterday", conversation_id="s1",
                                   mode="daily", topic="주말")
    assert saved == [{"id": saved[0]["id"], "text": "went", "created": True}]
    item = vocab.load(store)["items"][0]
    assert item["source"] == "correction" and item["kind"] == "grammar" and item["auto_saved"]
    assert item["error_type"] == "tense" and item["mistake_count"] == 1 and item["status"] == "new"
    assert item["context"]["sentence"] == "I go there yesterday" and item["context"]["conversation_id"] == "s1"

    again = vocab.save_corrections(store, [mk()], NOW, sentence="I go home")
    assert again[0]["created"] is False
    assert vocab.load(store)["items"][0]["mistake_count"] == 2


def test_expression_source_and_voice_skipped(tmp_path):
    store = Store(tmp_path)
    vocab.save_corrections(store, [mk("have_food", "eat lunch", "have lunch", "expression", "have (food)"),
                                   mk("a_the", "a", "the", "grammar", "the", voice_sensitive=True)], NOW,
                           sentence="I eat lunch")
    items = vocab.load(store)["items"]
    assert [(i["text"], i["source"], i["kind"]) for i in items] == [("have (food)", "better_phrase", "word")]


def test_undo_removes_new_and_decrements_merged(tmp_path):
    store = Store(tmp_path)
    first = vocab.save_corrections(store, [mk()], NOW, sentence="a")
    second = vocab.save_corrections(store, [mk(), mk("x", "b", "have (food)", "expression", "have (food)")], NOW,
                                    sentence="b")
    assert vocab.undo(store, second) == 2
    items = vocab.load(store)["items"]
    assert [(i["id"], i["mistake_count"]) for i in items] == [(first[0]["id"], 1)]


def test_inflections_and_usage():
    assert {"goes", "went", "going"} <= vocab.inflections("go")
    assert {"tries", "tried"} <= vocab.inflections("try")
    assert {"stopped", "stopping"} <= vocab.inflections("stop")
    assert vocab.uses("I Had pizza for lunch", "have (food)")
    assert vocab.uses("She's looking forward to it", "look forward to")
    assert not vocab.uses("I haven't decided", "have (food)")
    assert not vocab.uses("whatever", "went")


def test_usage_and_status(tmp_path):
    store = Store(tmp_path)
    item, created = vocab.add(store, "figure out", NOW, meaning_ko="알아내다")
    assert created and item["kind"] == "phrase" and item["source"] == "manual"
    assert vocab.add(store, "Figure out.", NOW)[1] is False
    used = vocab.mark_used(store, "I finally figured out the answer")
    assert used == [{"id": item["id"], "text": "figure out", "status": "used", "promoted": True}]
    it = vocab.load(store)["items"][0]
    it["quiz_correct_count"] = 3
    assert vocab.status_of(it) == "mastered"
    assert vocab.status_of({"quiz_correct_count": 1}) == "reviewing"


def test_terms_have_forms(tmp_path):
    store = Store(tmp_path)
    vocab.add(store, "have (food)", NOW)
    t = vocab.terms(store)[0]
    assert t["text"] == "have (food)" and "had" in t["forms"]


def test_migrate_memory_once(tmp_path):
    store = Store(tmp_path)
    memory = {"mistakes": {
        "get_much_sleep": {"original": "can't sleep well", "native": "I didn't get much sleep", "area": "vocabulary",
                           "count": 3, "first_seen": "2026-11-04", "voice_only": False},
        "voice_a": {"original": "a", "native": "the", "area": "grammar", "count": 1, "voice_only": True},
    }}
    assert vocab.migrate_memory(store, memory, NOW) == 1
    assert vocab.migrate_memory(store, memory, NOW) == 0
    item = vocab.load(store)["items"][0]
    assert item["text"] == "I didn't get much sleep" and item["mistake_count"] == 3
    assert item["created_at"].startswith("2026-11-04") and item["mistake_key"] == "get_much_sleep"
    # 옮긴 뒤 같은 실수가 다시 나오면 합쳐진다
    vocab.save_corrections(store, [mk("get_much_sleep", "x", "I didn't get much sleep", "vocabulary", "get much sleep")],
                           NOW, sentence="x")
    assert len(vocab.load(store)["items"]) == 1


def test_broken_file_is_empty(tmp_path):
    store = Store(tmp_path)
    (tmp_path / "vocab.json").write_text("{oops", encoding="utf-8")
    assert vocab.load(store)["items"] == []
