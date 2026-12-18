"""승급전 판정: 표현 후보, 교정 세기, 통과·실패, 틀린 유형 모으기."""

import random

from talk import promo, rules
from talk.models import Correction, Message, Mistake, Session, TurnResult


def _attempt(exprs=("make plans", "follow up on", "I'm bored")):
    return promo.new_attempt(10, {"title": "카페", "role_ko": "손님"}, list(exprs), {}, {})


def test_pick_expressions_prefers_my_vocab_of_this_stage():
    items = [{"id": "1", "text": "hang out", "stage": "colloquial"}, {"id": "2", "text": "lowkey", "stage": "slang"},
             {"id": "3", "text": "went", "stage": "colloquial"}, {"id": "4", "text": "have (food)", "stage": "colloquial"}]
    out = promo.pick_expressions(items, "colloquial", random.Random(1))
    assert out[0] == "hang out" and len(out) == rules.PROMO_EXPRESSION_CHOICES
    assert not {"lowkey", "went", "have (food)"} & set(out) and len({x.lower() for x in out}) == len(out)


def test_correction_counting_ignores_case_and_apostrophes():
    assert not promo.is_correction("i cant go", Correction("I can't go.", "", None))
    assert not promo.is_correction("I like it", None)
    assert promo.is_correction("I go there yesterday", Correction("I went there yesterday.", "과거형"))


def test_used_expressions_are_counted_once():
    a = _attempt()
    assert promo.on_turn(a, "We should make plans!", None) == ["make plans"]
    assert promo.on_turn(a, "Let's make plans again", None) == []
    promo.on_turn(a, "I go there yesterday", Correction("I went there yesterday.", ""))
    assert a["used"] == ["make plans"] and a["corrections"] == 1


def test_verdict():
    a = _attempt()
    a["used"] = ["make plans", "follow up on"]
    assert promo.verdict(a, 200) is None                     # 시간이 모자라다
    assert promo.verdict(a, 300) == "pass"
    a["corrections"] = rules.PROMO_MAX_CORRECTIONS + 1
    assert promo.verdict(a, 10) == "fail"                     # 교정이 넘치면 바로 실패
    b = _attempt()
    assert promo.verdict(b, 400) is None                      # 표현을 아직 못 썼다
    assert promo.verdict(b, rules.PROMO_MAX_MINUTES * 60) == "fail"
    assert promo.verdict(b, 30, quit=True) == "fail"


def test_tips_pick_the_most_common_error_type():
    s = Session(id="x", date="2026-12-14", mode="daily", topic="", style="normal", started="", seconds=0)
    rows = [("I go there yesterday", "I went there yesterday.", "tense"),
            ("I eat dinner there", "I had dinner there.", "tense"),
            ("I like a music", "I like music.", "article")]
    for wrong, right, kind in rows:
        s.messages += [Message("user", wrong, "", correction=Correction(right, "")), Message("ai", "ok", "")]
        s.turns.append(TurnResult(reply="ok", correction=None, help_ko=None, user_asked_question=False, user_led=False,
                                  mistakes=[Mistake("k", wrong, right, "grammar", error_type=kind)]))
    t = promo.tips(s)
    assert t["type_ko"] == "시제" and [x["right"] for x in t["items"]] == ["I went there yesterday.", "I had dinner there."]
