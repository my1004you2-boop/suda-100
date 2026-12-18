"""웹 화면이 부르는 Api: 창 없이 FakeLLM과 임시 저장소로 확인한다."""

import json
from datetime import date, datetime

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
    assert home["greeting"] == "좋은 아침이에요"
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
