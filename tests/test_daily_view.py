"""일일 리포트 화면(3-3): 지표·지난번 비교·틀린 유형·AI 코멘트 캐시·다음 날 홈의 추천."""

from datetime import date

import pytest

from talk import daily_view
from talk.memory import SessionOutcome
from talk.models import Correction, Message, Mistake, Session, TurnResult
from talk.reports import update_daily
from talk.store import Store

LABEL = {"daily": "일상 대화", "business": "비즈니스", "verb": "동사 강화", "pattern": "구문 강화"}.get


def _turn(corrected: bool, error_type: str = "") -> TurnResult:
    mistakes = [Mistake(key=f"k_{error_type}", original="go", native="went", area="grammar",
                        error_type=error_type)] if error_type else []
    return TurnResult(reply="ok", correction=Correction("I went.", "과거형") if corrected else None, help_ko=None,
                      user_asked_question=False, user_led=False, mistakes=mistakes)


def _add(store: Store, sid: str, day: str, turns: list[TurnResult], seconds=600, mode="daily", **kw):
    msgs = []
    for _ in turns:
        msgs += [Message("user", "I go there.", f"{day}T09:00:00"), Message("ai", "ok", f"{day}T09:00:01")]
    s = Session(id=sid, date=day, mode=mode, topic="주말 이야기", style="user_first", started=f"{day}T09:12:00",
                seconds=seconds, messages=msgs, turns=turns, **kw)
    store.save_session(s)
    learned = [{"original": "I go there.", "native": "I went.", "why_ko": "과거형"} for t in turns if t.correction]
    update_daily(store, s, SessionOutcome([], [], learned))
    return s


class FakeLLM:
    def __init__(self):
        self.calls = 0

    def generate_json(self, system, history, schema):
        self.calls += 1
        return {"comment": "잘했어요. 과거형 동사를 연습해요.", "focus": "과거형 동사", "rec_mode": "verb",
                "rec_text": "어제 한 일 말하기", "rec_minutes": 99}


def test_kpis_compare_with_previous_report_day(tmp_path):
    store = Store(tmp_path)
    _add(store, "s1", "2026-12-13", [_turn(True, "tense"), _turn(True, "article"), _turn(True, "article"), _turn(False)],
         seconds=1920)
    _add(store, "s2", "2026-12-14", [_turn(True, "tense"), _turn(False), _turn(False), _turn(False)], seconds=720)
    _add(store, "s3", "2026-12-14", [_turn(False, "verb_choice"), _turn(False)], seconds=360, mode="business")
    v = daily_view.view(store, "2026-12-14", date(2026, 12, 14), LABEL)
    assert v["is_today"] and v["prev_date"] == "2026-12-13" and v["prev_name"] == "어제" and v["next_date"] is None
    assert v["kpis"]["minutes"] == {"value": 18, "prev": 32}
    assert v["kpis"]["sentences"] == {"value": 6, "prev": 4}
    assert v["kpis"]["rate"] == {"value": 17, "prev": 75}
    assert [s["label"] for s in v["sessions"]] == ["일상 대화", "비즈니스"] and v["sessions"][0]["time"] == "09:12"
    assert v["sessions"][0]["corrections"] == 1 and v["sessions"][0]["minutes"] == 12
    rows = {r["type"]: r for r in v["errors"]}
    assert rows["tense"]["trend"] == "same" and rows["verb_choice"]["trend"] == "new"
    assert "article" not in rows   # 오늘 안 나온 유형은 막대에 없다
    assert v["error_note"] == "관사 실수가 어제 2회에서 0회로 줄었어요"
    assert any(p == {"good": "교정받은 비율이 줄었어요."} for p in v["summary"]["parts"])


def test_first_report_has_no_comparison(tmp_path):
    store = Store(tmp_path)
    _add(store, "s1", "2026-12-10", [_turn(True, "tense")])
    v = daily_view.view(store, "2026-12-10", date(2026, 12, 14), LABEL)
    assert v["prev_date"] is None and v["kpis"]["minutes"]["prev"] is None and not v["is_today"]
    assert v["errors"][0]["trend"] is None and v["error_note"] == ""
    assert v["summary"]["parts"][0].startswith("이날은")


def test_persona_and_promo_sessions_use_their_names(tmp_path):
    store = Store(tmp_path)
    s = Session(id="p1", date="2026-12-14", mode="custom", topic="커스텀 1 · 바리스타", style="user_first",
                started="2026-12-14T10:00:00", seconds=60, messages=[Message("user", "hi", "t")], turns=[_turn(False)],
                persona={"name": "커스텀 1", "who": "바리스타"})
    store.save_session(s)
    update_daily(store, s, SessionOutcome())
    v = daily_view.view(store, "2026-12-14", date(2026, 12, 14), LABEL)
    assert v["sessions"][0]["label"] == "커스텀 1" and v["sessions"][0]["topic"] == "바리스타"


def test_ai_comment_is_cached_until_a_new_chat(tmp_path):
    store = Store(tmp_path)
    _add(store, "s1", "2026-12-14", [_turn(True, "tense")])
    llm = FakeLLM()
    ai = daily_view.make_ai(llm, store, "2026-12-14", LABEL)
    assert ai["rec_minutes"] == 15 and ai["focus"] == "과거형 동사" and ai["rec_mode"] == "verb"
    daily_view.make_ai(llm, store, "2026-12-14", LABEL)
    assert llm.calls == 1
    assert daily_view.view(store, "2026-12-14", date(2026, 12, 14), LABEL)["ai"]["comment"]
    _add(store, "s2", "2026-12-14", [_turn(False)])
    assert daily_view.cached_ai(store, "2026-12-14") is None   # 대화가 늘면 다시 만든다
    daily_view.make_ai(llm, store, "2026-12-14", LABEL)
    assert llm.calls == 2


def test_empty_ai_answer_raises(tmp_path):
    store = Store(tmp_path)
    _add(store, "s1", "2026-12-14", [_turn(True)])

    class Empty:
        def generate_json(self, *a):
            return {"comment": "", "rec_text": ""}
    with pytest.raises(ValueError):
        daily_view.make_ai(Empty(), store, "2026-12-14", LABEL)


def test_tomorrow_tip_shows_on_next_day(tmp_path):
    store = Store(tmp_path)
    _add(store, "s1", "2026-12-14", [_turn(True)])
    assert daily_view.latest_tip(store, date(2026, 12, 15)) is None   # 코멘트를 아직 안 만들었다
    daily_view.make_ai(FakeLLM(), store, "2026-12-14", LABEL)
    assert daily_view.latest_tip(store, date(2026, 12, 14)) is None   # 오늘 리포트는 오늘 홈에 안 보인다
    tip = daily_view.latest_tip(store, date(2026, 12, 15))
    assert tip == {"mode": "verb", "text": "어제 한 일 말하기", "minutes": 15, "from": "어제 리포트"}
    assert daily_view.latest_tip(store, date(2026, 12, 18))["from"] == "12/14 리포트"
