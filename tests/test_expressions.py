from datetime import date

from talk import expressions
from talk.llm import FakeLLM, LLMError
from talk.store import Store

AI = {"text": "spill the tea", "meaning_ko": "소문을 털어놓다", "stage": "slang", "pos": "숙어", "example": "Spill the tea!",
      "example_ko": "얘기 좀 풀어 봐!", "usage_scope": {"friend": "ok", "work": "avoid", "formal": "nope"},
      "freshness": "요즘도 자주 써요", "region": "미국"}


def test_every_expression_is_complete():
    for e in expressions.EXPRESSIONS:
        assert e["stage"] in expressions.STAGES
        assert set(e["usage_scope"]) == {"friend", "work", "formal"}
        assert all(v in expressions.SCOPE_MARKS for v in e["usage_scope"].values())
        if e["stage"] == "slang":
            assert e["freshness"] and e["region"]


def test_today_expression_follows_stage_and_changes_daily():
    a = expressions.today_expression(date(2026, 12, 19), "colloquial")
    assert a["stage"] in ("colloquial", "slang")
    days = {expressions.today_expression(date(2026, 12, d), "idiom")["text"] for d in range(1, 8)}
    assert len(days) > 1
    assert expressions.find("LOWKEY")["stage"] == "slang"


def test_daily_expression_once_a_day_with_recent(tmp_path):
    store = Store(tmp_path)
    llm = FakeLLM([AI, {**AI, "text": "no cap"}])
    a = expressions.daily_expression(store, llm, date(2026, 12, 19), "colloquial")
    assert a["text"] == "spill the tea" and a["source"] == "ai" and a["usage_scope"]["formal"] == "ok"
    assert expressions.daily_expression(store, llm, date(2026, 12, 19), "colloquial")["text"] == "spill the tea"
    assert len(llm.calls) == 1 and "구어체" in llm.calls[0][0]
    b = expressions.daily_expression(store, llm, date(2026, 12, 20), "colloquial")
    assert b["text"] == "no cap" and "spill the tea" in llm.calls[1][0]


def test_daily_expression_falls_back_without_saving(tmp_path):
    store = Store(tmp_path)
    assert expressions.daily_expression(store, None, date(2026, 12, 19), "slang")["source"] == "list"
    llm = FakeLLM([LLMError("x"), {"text": "", "meaning_ko": ""}, AI])
    assert expressions.daily_expression(store, llm, date(2026, 12, 19), "slang")["source"] == "list"
    assert expressions.daily_expression(store, llm, date(2026, 12, 19), "slang")["source"] == "list"
    assert expressions.daily_expression(store, llm, date(2026, 12, 19), "slang")["source"] == "ai"
