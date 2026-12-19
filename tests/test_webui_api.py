"""웹 화면이 부르는 Api: 창 없이 FakeLLM과 임시 저장소로 확인한다."""

import json
from datetime import date, datetime, timedelta

import pytest

from talk.config import Settings, load_settings
from talk.llm import FakeLLM, LLMError
from talk.reports import load_daily
from talk.services import Services
from talk.store import Store
from talk.webui.api import Api
from tests.test_conversation import turn

OPENING = {"reply": "Hey! Any plans for the weekend?", "reply_ko": "안녕! 주말에 계획 있어?"}
CORR = {"native": "I can't decide between a movie and hiking.", "why_ko": "decide between이 자연스러워요.",
        "extend": None}
SUMMARY = {"topic_summary": "Weekend plans.", "new_facts": []}
TODAY = date(2026, 12, 14)


@pytest.fixture
def make_api(tmp_path):
    def factory(responses=(), settings=None):
        fake = FakeLLM(list(responses))
        services = Services(store=Store(tmp_path / "data"), settings=settings or Settings(api_key="k"),
                            llm_factory=lambda s: fake, speech_enabled=False, run_startup=False,
                            settings_path=tmp_path / "settings.json")
        api = Api(services, today=lambda: TODAY, now=lambda: datetime(2026, 12, 14, 9, 0))
        api.fake = fake
        api.auto_daily_ai = False
        return api
    return factory


def test_everything_is_json(make_api):
    api = make_api([OPENING, turn(correction=CORR), SUMMARY])
    api.start_chat("daily")
    api.opening()
    api.send("i cant choose")
    for result in (api.boot(), api.home(), api.chat_state(), api.tick(), api.settings(), api.daily_list(),
                   api.weekly_list(), api.sessions()):
        json.dumps(result, ensure_ascii=False)


def test_home_shows_modes_goal_and_week(make_api):
    api = make_api()
    home = api.home()
    assert [m["id"] for m in home["modes"]] == ["daily", "business", "verb", "pattern"]
    assert home["selected"] == home["recommended"]
    assert home["greeting"] == "오늘도 한 문장부터"
    assert home["goal"] == {"done": 0, "goal": 20}
    assert [d["today"] for d in home["week"]] == [True] + [False] * 6  # 12/14는 월요일


def test_picked_mode_is_kept_for_the_day(make_api):
    api = make_api()
    api.pick_mode("business")
    assert api.home()["selected"] == "business"


def test_start_without_key_asks_for_key(make_api):
    api = make_api(settings=Settings(api_key=""))
    assert api.start_chat("daily")["need_key"] is True
    assert api.chat_state()["chat"] is None


def test_chat_turn_returns_correction_and_translation(make_api):
    api = make_api([OPENING, turn(correction=CORR)])
    api.start_chat("daily")
    first = api.opening()["message"]
    assert first["role"] == "ai" and first["translation_ko"] == "안녕! 주말에 계획 있어?"
    user, ai = api.send("i cant choose one of them")["messages"]
    assert user["role"] == "user" and user["correction"]["native"].startswith("I can't decide")
    assert ai["role"] == "ai"
    assert len(api.chat_state()["chat"]["messages"]) == 3


def test_send_failure_returns_text_back(make_api):
    api = make_api([OPENING, LLMError("AI가 잠시 바빠요.")])
    api.start_chat("daily")
    api.opening()
    out = api.send("hello there")
    assert out == {"error": "AI가 잠시 바빠요.", "text": "hello there"}


def test_opening_failure_can_retry(make_api):
    api = make_api([LLMError("AI에 연결하지 못했어요."), OPENING])
    api.start_chat("daily")
    assert api.opening()["error"] == "AI에 연결하지 못했어요."
    assert api.opening()["message"]["text"].startswith("Hey")


def test_tick_counts_only_after_opening_and_when_visible(make_api):
    api = make_api([OPENING])
    api.start_chat("daily")
    api.tick(1)
    assert api._conv.session.seconds == 0
    api.opening()
    api.tick(1)
    api.tick(1, visible=False)
    assert api._conv.session.seconds == 1


def test_end_without_user_message_discards(make_api):
    api = make_api([OPENING])
    api.start_chat("daily")
    api.opening()
    assert api.end_chat() == {"go": "home"}
    assert api._services.store.list_sessions() == []


def test_end_chat_writes_daily_report(make_api):
    api = make_api([OPENING, turn(correction=CORR), SUMMARY])
    api.start_chat("daily")
    api.opening()
    api.send("i cant choose one of them")
    assert api.end_chat() == {"go": "daily"}
    store = api._services.store
    assert load_daily(store, store.list_sessions()[0].date)["user_messages"] == 1
    report = api.daily(api.daily_list()[0]["date"])
    assert report["learned"][0]["native"].startswith("I can't decide")


def test_history_lists_and_opens_sessions(make_api):
    api = make_api([OPENING])
    api.start_chat("daily")
    api.opening()
    [item] = api.sessions()
    assert api.session(item["id"])["messages"][0]["text"].startswith("Hey")
    assert api.session("nope") is None


def test_theme_is_saved_immediately(make_api, tmp_path):
    api = make_api()
    assert api.set_theme("dark") == {"theme": "dark"}
    assert load_settings(tmp_path / "settings.json").theme == "dark"
    assert "error" in api.set_theme("pink")


def test_bad_theme_in_file_falls_back_to_system(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text('{"theme": "pink", "api_key": "x"}', encoding="utf-8")
    assert load_settings(p).theme == "system"


def test_save_settings_validates(make_api, tmp_path):
    api = make_api()
    out = api.save_settings({"api_key": " abc ", "model": "", "daily_goal_min": "oops", "voice": "bad",
                             "speed": "native", "auto_read": True, "mic_device": 99})
    v = out["values"]
    assert v["api_key"] == "abc" and v["model"] == "gemini-3.5-flash-lite" and v["daily_goal_min"] == 20
    assert v["voice"] == "en-US-AvaMultilingualNeural" and v["speed"] == "native" and v["auto_read"] is True
    assert v["mic_device"] is None
    assert load_settings(tmp_path / "settings.json").api_key == "abc"


def test_empty_reports(make_api):
    api = make_api()
    assert api.daily("") is None and api.weekly("") is None
    assert api.daily_list() == [] and api.weekly_list() == []


# ----- Phase 2: 첫 실행, 프로필, 연결 테스트 -----

def test_onboarding_until_profile_saved(make_api):
    api = make_api()
    assert api.boot()["needs_onboarding"] is True
    out = api.save_profile({"name": "도연", "level": "beginner", "goals": ["여행", "내 목표"], "interests": "요리",
                            "daily_goal_min": 30})
    assert out["exists"] and out["values"]["goals"] == ["여행", "내 목표"]
    assert api.boot()["needs_onboarding"] is False
    assert api._services.settings.daily_goal_min == 30   # 하루 목표는 settings에 (눈치백단이 읽음)
    assert api.home()["greeting"] == "도연님, 오늘도 한 문장부터"


def test_profile_goes_to_conversation(make_api):
    api = make_api([OPENING])
    api.save_profile({"name": "도연", "level": "advanced"})
    api.start_chat("daily")
    api.opening()
    assert "도연" in api.fake.calls[0][0] and "advanced" in api.fake.calls[0][0]


def test_bad_goal_minutes_ignored(make_api):
    api = make_api()
    api.save_profile({"name": "a", "daily_goal_min": 0})
    api.save_profile({"name": "a", "daily_goal_min": True})
    assert api._services.settings.daily_goal_min == 20


def test_presets_through_api(make_api):
    api = make_api()
    api.save_profile({"name": "도연", "level": "intermediate", "daily_goal_min": 20})
    out = api.save_preset({"level": "advanced", "goals": ["업무·면접"], "daily_goal_min": 60}, "면접 준비")
    [preset] = out["values"]["presets"]
    assert preset["name"] == "면접 준비" and preset["daily_goal_min"] == 60
    api.save_profile({"level": "beginner", "daily_goal_min": 10})
    out = api.apply_preset(preset["id"])
    assert out["values"]["level"] == "advanced" and api._services.settings.daily_goal_min == 60
    assert api.settings()["profile_summary"] == "도연 · 면접 준비"
    api.rename_preset(preset["id"], "최종 면접")
    assert api.profile()["values"]["presets"][0]["name"] == "최종 면접"
    assert api.delete_preset(preset["id"])["values"]["presets"] == []
    assert api.apply_preset("nope")["values"]["presets"] == []


def test_connection_test_ok_warning_and_error(make_api):
    api = make_api()
    api._model_lister = lambda key: ["gemini-3.5-flash", "gemini-3.5-flash-lite"]
    ok = api.test_connection(" k ", "gemini-3.5-flash-lite")
    assert ok["ok"] and "warning" not in ok and "연결됨" in ok["message"]
    warn = api.test_connection("k", "gemini-old")
    assert warn["ok"] and warn["warning"]
    assert "gemini-3.5-flash" in [m["value"] for m in api.settings()["models"]]

    def bad(key):
        raise LLMError("API 키가 맞지 않아요.")
    api._model_lister = bad
    assert api.test_connection("x", "m") == {"ok": False, "message": "API 키가 맞지 않아요."}
    assert api._services.settings.api_key == "k"   # 테스트만 하고 저장하지 않는다


def test_speed_slider_and_old_values(make_api):
    api = make_api(settings=Settings(api_key="k", speed="slow"))
    assert api.settings()["values"]["speed"] == 0.75
    assert api.save_settings({"speed": 0.9})["values"]["speed"] == 0.9
    assert api.save_settings({"speed": 7})["values"]["speed"] == 1.5
    assert api.save_settings({"speed": "zoom"})["values"]["speed"] == 1.5


MISTAKE = {"key": "go_past", "original": "go", "native": "went", "area": "grammar", "error_type": "tense",
           "expr": "went", "meaning_ko": "갔다", "stage": None}


def test_user_can_start_without_opening(make_api):
    api = make_api([turn(correction={**CORR, "alt": "I'm torn between a movie and hiking."})])
    api.start_chat("daily")
    out = api.send("i cant choose")
    assert [m["role"] for m in out["messages"]] == ["user", "ai"]
    assert out["messages"][0]["correction"]["alt"] == "I'm torn between a movie and hiking."
    assert api.tick(1)["done"] == 0   # 1초는 0분


def test_modes_for_picker(make_api):
    modes = make_api().modes()
    assert [(m["label"], m["desc"]) for m in modes["modes"]][0] == ("일상 대화", "자유 주제 스몰톡")
    assert modes["default"] == "daily" and sum(m["recommended"] for m in modes["modes"]) == 1


def test_corrections_autosave_undo_and_usage(make_api):
    api = make_api([turn(correction=CORR, mistakes=[MISTAKE]), turn()])
    api.start_chat("daily")
    out = api.send("I go there yesterday")
    assert [(x["text"], x["created"]) for x in out["saved"]] == [("went", True)]
    assert out["messages"][0]["autosaved"] is True
    assert api.chat_state()["chat"]["messages"][0]["autosaved"] is True
    assert [t["text"] for t in api.vocab_terms()["terms"]] == ["went"]
    second = api.send("Then I went home")
    assert second["saved"] == [] and second["used"][0]["status"] == "used"
    assert api.vocab_undo(out["saved"]) == {"undone": 1}
    assert api.vocab_terms()["terms"] == []


def test_vocab_add_and_remove(make_api):
    api = make_api()
    added = api.vocab_add("I'm torn between the two.", source="better_phrase")
    assert added["created"] and api.vocab_add("i'm torn between the two")["created"] is False
    assert api.vocab_add("  ")["error"]
    assert api.vocab_remove(added["item"]["id"]) == {"removed": True}


def test_boot_migrates_memory(make_api):
    api = make_api()
    api._services.store.save_json("memory.json", {"mistakes": {"k": {"original": "a", "native": "b c",
                                                                      "area": "expression", "count": 2}}})
    api.boot()
    api.boot()
    assert [t["text"] for t in api.vocab_terms()["terms"]] == ["b c"]


def test_mini_dict(make_api):
    api = make_api([{"lemma": "go", "pos": "verb", "meaning_ko": "가다", "context_ko": "갔다는 뜻", "stage": None}])
    api._dict._fetch = lambda w: None
    out = api.mini_dict("went", "I went home")
    assert out["meaning_ko"] == "가다" and out["in_vocab"] is False and "error" not in out
    assert api.mini_dict("")["error"]
    no_key = make_api(settings=Settings(api_key=""))
    no_key._dict._fetch = lambda w: None
    assert no_key.mini_dict("zzz")["error"]


def test_vocab_list_summary_and_labels(make_api):
    api = make_api([turn(correction=CORR, mistakes=[MISTAKE])])
    api.start_chat("daily")
    api.send("I go there")
    api.vocab_add("lowkey", "은근히", stage="slang",
                  extra={"usage_scope": {"friend": "ok", "work": "avoid", "formal": "avoid"}, "bad": 1})
    r = api.vocab_list()
    assert r["summary"]["total"] == 2 and r["summary"]["stage_ko"] == "구어체"
    went = next(x for x in r["items"] if x["text"] == "went")
    assert went["mode_label"] == "일상 대화" and went["status_ko"] == "새로" and went["conversation_id"]
    low = next(x for x in r["items"] if x["text"] == "lowkey")
    assert low["usage_scope"]["work"] == "avoid" and "bad" not in low
    assert r["labels"]["error_types"]["tense"] == "시제"
    json.dumps(r, ensure_ascii=False)


def test_quiz_through_api(make_api):
    api = make_api()
    assert api.quiz_start()["questions"] == []
    a = api.vocab_add("figure out", "알아내다")["item"]["id"]
    api.vocab_add("catch up", "근황을 나누다")
    api.vocab_add("make plans", "약속을 잡다")
    qs = api.quiz_start()["questions"]
    assert len(qs) == 3 and all(q["type"] == "meaning" for q in qs)
    assert api.quiz_answer(a, True)["status"] == "reviewing"
    assert api.quiz_answer("x", True)["error"]


def test_dict_search_en_ko_and_home(make_api):
    from tests.test_dictionary import ENTRY
    api = make_api([turn(), ENTRY, {"options": [{"text": "make plans", "situation": "일상", "desc_ko": "약속",
                                                 "example_en": "Let's make plans.", "natural": True}],
                                    "practice_ko": "약속을 잡아 보세요"}])
    api._dict._fetch = lambda w: None
    api.start_chat("daily")
    api.send("I'll follow up on the schedule.")
    api.vocab_add("make plans")
    en = api.dict_search("follow up on", "en")
    assert en["found"] and en["mine"][0]["text"] == "I'll follow up on the schedule." and not en["in_vocab"]
    ko = api.dict_search("약속을 잡다", "ko")
    assert ko["options"][0]["in_vocab"] is True
    home = api.dict_home()
    assert [x["q"] for x in home["recent"]] == ["약속을 잡다", "follow up on"]
    assert api.dict_today()["source"] == "list"   # FakeLLM 응답이 없으면 기본 목록
    assert api.dict_search("", "en")["error"]


def test_start_chat_with_practice(make_api):
    api = make_api([OPENING])
    api.start_chat("daily", ["make plans"])
    assert api.chat_state()["chat"]["topic"] == "표현 연습 · make plans"
    api.opening()
    assert "make plans" in api.fake.calls[0][0]


def test_home_rank_quests_and_review(make_api):
    api = make_api()
    home = api.home()
    assert home["rank"]["rank"] == 1 and home["rank"]["tier"]["name"] == "아이언"
    assert home["rank"]["promo_at"] == 10 and home["rank"]["left"] == 9
    assert [b["n"] for b in home["bars"]] == list(range(1, 13))
    assert home["bars"][0]["state"] == "me" and home["bars"][1]["state"] == "next" and home["bars"][9]["promo"]
    assert [q["id"] for q in home["quests"]] == ["chat", "quiz", "expr"] and home["quests_done"] == 0
    assert home["review"]["count"] == 0 and home["quote"]
    json.dumps(api.rank_guide(), ensure_ascii=False)


def test_quiz_answers_count_for_the_daily_quiz_quest(make_api):
    from talk import vocab
    api = make_api()
    for t in ("make plans", "figure out", "hang out"):
        vocab.add(api._services.store, t, datetime(2026, 12, 1), meaning_ko="뜻 " + t)
    qs = api.quiz_start(5)["questions"]
    assert 1 <= len(qs) <= 5
    for _ in range(5):
        api.quiz_answer(qs[0]["item_id"], True)
    quiz_q = api.home()["quests"][1]
    assert quiz_q["done"] and quiz_q["correct"] == 5


def test_using_todays_expression_in_chat_checks_the_quest(make_api):
    from talk import expressions
    api = make_api([OPENING, turn()])
    expr = expressions.peek_expression(api._services.store, TODAY, "colloquial")["text"]
    api.start_chat("daily")
    api.opening()
    out = api.send(f"Let's {expr} tomorrow")
    assert out["expr_used"] == expr
    assert api.home()["quests"][2]["done"]


def test_chat_level_and_stage_come_from_rank(make_api):
    api = make_api([OPENING])
    api.start_chat("daily")
    assert api._conv.level == 1.0 and api._conv.stage == "colloquial"
    assert "EXPRESSION STAGE" in api._conv._system()


def test_rank_up_is_announced_to_the_window(make_api):
    from talk import expressions, rank, rules
    api = make_api([OPENING, turn()], settings=Settings(api_key="k", daily_goal_min=0))
    events = []
    api._emit = events.append
    for _ in range(rules.QUEST_QUIZ_COUNT):
        rank.record_quiz(api._services.store, TODAY, True)
    expr = expressions.peek_expression(api._services.store, TODAY, "colloquial")["text"]
    api.start_chat("daily")
    api.opening()
    api.send(f"I {expr} it")
    assert events and events[-1]["type"] == "rank" and events[-1]["kind"] == "rank_up"
    assert "2단" in events[-1]["message"]


def _promo_api(make_api, responses, rank_no=10):
    from talk import rank
    api = make_api([OPENING] + list(responses) + [SUMMARY] * 3)
    data = rank.load(api._services.store, today=TODAY)
    data["rank"] = rank_no
    rank.save(api._services.store, data)
    return api


def test_promo_needs_a_promo_rank(make_api):
    api = _promo_api(make_api, [], rank_no=6)
    assert api.promo_info()["ready"] is False
    assert "error" in api.promo_start()


def test_promo_pass_moves_to_next_tier(make_api):
    api = _promo_api(make_api, [turn(), turn()])
    info = api.promo_info()
    assert info["ready"] and info["tries_left"] == 3 and len(info["conditions"]) == 3
    exprs = info["conditions"][2]["expressions"]
    chat = api.promo_start()["chat"]
    assert chat["promo"]["expressions"] == exprs and chat["topic"].startswith("승급전")
    assert "PROMOTION ROLE-PLAY" in api._conv._system()
    api.opening()
    r = api.send(f"We could {exprs[0]} today")
    assert r["promo_used"] == [exprs[0]] and not r["promo_done"]
    api._conv.session.seconds = 301
    r = api.send(f"And {exprs[1]} too")
    assert r["promo_done"] and api._conv is None
    res = api.promo_last()
    assert res["passed"] and res["rank"] == 11 and res["tier"]["name"] == "브론즈"
    assert all(c["ok"] for c in res["checks"])
    assert api.home()["rank"]["rank"] == 11


def test_promo_fails_on_too_many_corrections_and_keeps_rank(make_api):
    bad = turn(correction={"native": "I went there yesterday.", "why_ko": "과거형", "extend": None})
    api = _promo_api(make_api, [bad] * (rules_max() + 1))
    api.promo_start()
    api.opening()
    for _ in range(rules_max() + 1):
        r = api.send("I go there yesterday")
    assert r["promo_done"]
    res = api.promo_last()
    assert not res["passed"] and res["rank"] == 10 and res["tries_left"] == 2
    assert res["tips"]["items"][0]["right"] == "I went there yesterday."


def rules_max():
    from talk import rules
    return rules.PROMO_MAX_CORRECTIONS


def test_promo_quit_before_talking_does_not_use_a_try(make_api):
    api = _promo_api(make_api, [turn()])
    api.promo_start()
    api.opening()
    assert api.end_chat() == {"go": "home"}
    assert api.promo_info()["tries_left"] == 3
    api.promo_start()
    api.send("Hi there")
    assert api.end_chat() == {"go": "promo_result"}
    assert api.promo_last()["quit"] and api.promo_info()["tries_left"] == 2


def test_promo_waits_for_a_running_chat(make_api):
    api = _promo_api(make_api, [])
    api.start_chat("daily")
    assert api.promo_start()["chat_active"]


PERSONA = {"who": "브루클린 카페 바리스타", "traits": ["수다스러운"], "level": "normal",
           "situation": "아침 커피 주문", "me": ""}


def test_custom_persona_one_time_is_deleted_but_report_stays(make_api):
    api = make_api([turn(), SUMMARY])
    assert api.persona_form()["values"]["name"] == "커스텀 1"
    chat = api.start_custom(PERSONA, None, {"text": "Hey there! What can I get you?", "translation_ko": "뭐 드릴까요?"})["chat"]
    assert chat["mode"] == "custom" and chat["mode_label"] == "커스텀 1" and chat["persona"]["initials"] == "C1"
    assert chat["messages"][0]["text"] == "Hey there! What can I get you?"   # 미리보기 첫마디를 그대로
    assert "CUSTOM ROLE-PLAY" in api._conv._system() and "MODE:" not in api._conv._system()
    api.send("An iced latte, please")
    assert api.end_chat({"keep": False}) == {"go": "daily"}
    assert api.modes()["custom"] == []
    s = api._services.store.list_sessions()[-1]
    assert s.persona["who"] == "브루클린 카페 바리스타"
    assert api.daily(s.date)["modes"] == ["커스텀"]


def test_custom_persona_saved_as_preset_and_reused(make_api):
    api = make_api([turn(), SUMMARY, OPENING])
    api.start_custom(PERSONA, None, {"text": "Hi!"})
    api.send("Hello")
    assert api.end_chat({"keep": True, "name": "브루클린 바리스타"})["saved_persona"] == "브루클린 바리스타"
    custom = api.modes()["custom"]
    assert [c["label"] for c in custom] == ["브루클린 바리스타"] and custom[0]["badge"] == "방금 저장"
    chat = api.start_custom(None, custom[0]["id"])["chat"]
    assert chat["persona"]["saved"] and chat["mode_label"] == "브루클린 바리스타"
    assert "error" in api.persona_delete(custom[0]["id"])   # 대화 중에는 못 지운다
    api.end_chat()
    assert api.persona_delete(custom[0]["id"])["removed"] and api.modes()["custom"] == []


def test_persona_preview_needs_who_and_situation(make_api):
    api = make_api([OPENING])
    assert "error" in api.persona_preview({**PERSONA, "who": ""})
    assert api.persona_preview(PERSONA)["text"] == OPENING["reply"]


DAILY_AI = {"comment": "주말 이야기를 잘 이어 갔어요. 과거형을 연습해요.", "focus": "과거형", "rec_mode": "verb",
            "rec_text": "어제 한 일 말하기", "rec_minutes": 5}


def test_daily_view_and_ai_comment(make_api):
    api = make_api([OPENING, turn(correction=CORR), SUMMARY, DAILY_AI])
    assert api.daily_view() is None
    api.start_chat("daily")
    api.opening()
    api.send("i cant choose one of them")
    api.end_chat()
    v = api.daily_view()
    assert v["title"] and v["kpis"]["sentences"]["value"] == 1 and v["kpis"]["rate"]["value"] == 100
    assert v["sessions"][0]["label"] == "일상 대화" and v["ai"] is None
    r = api.daily_ai(v["date"])
    assert r["ai"]["rec_label"] == "동사 강화" and api.daily_view(v["date"])["ai"]["rec_text"] == "어제 한 일 말하기"
    json.dumps(api.daily_view(v["date"]))


def test_daily_ai_needs_key_and_reports_failure(make_api):
    api = make_api([OPENING, turn(), SUMMARY])
    api.start_chat("daily")
    api.opening()
    api.send("hello there")
    api.end_chat()
    iso = api.daily_view()["date"]
    assert api.daily_ai(iso)["error"]   # FakeLLM에 답이 없으면 오류 문구
    api._services.settings.api_key = ""
    assert api.daily_ai(iso)["need_key"] is True


def test_yesterdays_tip_shows_on_home_and_picker(make_api):
    api = make_api([OPENING, turn(), SUMMARY, DAILY_AI])
    api.start_chat("daily")
    api.opening()
    api.send("hello there")
    api.end_chat()
    day = date.fromisoformat(api.daily_view()["date"])   # 대화는 실제 날짜로 기록된다
    api.daily_ai(day.isoformat())
    api._today = lambda: day
    assert api.home()["tip"] is None   # 오늘 리포트의 추천은 내일 홈에
    api._today = lambda: day + timedelta(days=1)
    tip = api.home()["tip"]
    assert tip["mode"] == "verb" and tip["mode_label"] == "동사 강화" and tip["from"] == "어제 리포트"
    assert [m["id"] for m in api.modes()["modes"] if m["recommended"]] == ["verb"]


def test_dict_ai_failure_says_so_with_retry(make_api):
    api = make_api([LLMError("AI가 잠시 바빠요."), LLMError("AI가 잠시 바빠요.")])
    api._dict._fetch = lambda w: {"word": w, "ipa": "", "meanings": []}   # 사전에는 있지만 뜻이 비어 있음
    en = api.dict_search("quixotic", "en")
    assert en["error"] == "AI가 잠시 바빠요." and en["retry"] is True
    ko = api.dict_search("퇴근하다", "ko")
    assert ko["error"] == "AI가 잠시 바빠요." and ko["retry"] is True


def test_nav_badges_count_due_vocab(make_api):
    api = make_api()
    assert api.nav_badges() == {"vocab": 0}
    api.vocab_add("lowkey", "은근히")
    api.vocab_add("no cap", "진짜로")
    n = api.nav_badges()["vocab"]
    assert n == sum(x["due"] for x in api.vocab_list()["items"])
