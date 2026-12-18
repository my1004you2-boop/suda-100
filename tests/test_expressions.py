from datetime import date

from talk import expressions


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
