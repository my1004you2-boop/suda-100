"""오프닝 화면과 '지난 대화 이어서 하기': 끝내지 않고 앱을 끈 대화를 다음에 켰을 때."""

from datetime import date, datetime

import pytest

from talk.config import Settings
from talk.llm import FakeLLM
from talk.profile import Profile, save_profile
from talk.services import Services
from talk.startup import run_startup
from talk.store import Store
from talk.webui.api import Api
from tests.test_conversation import turn

OPENING = {"reply": "Hey! Any plans for the weekend?", "reply_ko": "안녕! 주말에 계획 있어?"}
BACK = {"reply": "Welcome back! So, about that hike?", "reply_ko": "다시 왔네! 그 등산 얘기 말인데?"}
SUMMARY = {"topic_summary": "Weekend plans.", "new_facts": []}
YESTERDAY, TODAY = date(2026, 12, 13), date(2026, 12, 14)


@pytest.fixture
def open_app(tmp_path):
    """같은 data 폴더로 앱을 켠다 (day에 따라 그날로). 앱을 껐다 켜는 것 = 새 Api."""
    store_dir = tmp_path / "data"

    def factory(day=TODAY, responses=()):
        fake = FakeLLM(list(responses))
        services = Services(store=Store(store_dir), settings=Settings(api_key="k"), llm_factory=lambda s: fake,
                            speech_enabled=False, run_startup=False, settings_path=tmp_path / "settings.json")
        api = Api(services, today=lambda: day, now=lambda: datetime(day.year, day.month, day.day, 9, 0))
        api.fake = fake
        api.auto_daily_ai = False
        api._background = lambda job: job()
        return api
    return factory


def leave_chat(api, text="I want to go hiking"):
    """대화를 하다가 끝내지 않고 앱을 끈다. (대화 파일은 실제 시계로 만들어지니 그 앱의 날짜로 옮겨 둔다)"""
    api.start_chat("daily")
    api.opening()
    api.send(text)
    return move_to_app_day(api)


def move_to_app_day(api):
    store, s = api._services.store, api._conv.session
    store.delete_session(s.id)
    day = api._today()
    s.id, s.date, s.started = f"{day:%Y%m%d}-080000", day.isoformat(), f"{day.isoformat()}T08:00:00"
    store.save_session(s)
    return s.id


def test_opening_only_on_first_boot_with_profile(open_app):
    api = open_app()
    assert api.boot()["opening"] is False          # 프로필이 없으면 환영 화면이 먼저
    save_profile(api._services.store, Profile(name="홍길동"))
    api = open_app()
    assert api.boot()["opening"] is True
    assert api.boot()["opening"] is False          # 새로 고침에는 다시 안 나온다
    assert api.opening_info() == {"name": "홍길동", "pending": None}


def test_left_chat_is_offered_and_resumed_same_day(open_app):
    sid = leave_chat(open_app(responses=[OPENING, turn()]))
    api = open_app()
    p = api.opening_info()["pending"]
    assert p["id"] == sid and p["today"] and p["turns"] == 1 and p["mode_label"] == "일상 대화"
    chat = api.resume_chat()["chat"]
    assert api._conv.session.id == sid                     # 같은 날이면 그 대화 그대로
    assert [m["role"] for m in chat["messages"]] == ["ai", "user", "ai"] and "prior" not in chat
    assert api.resume_info()["pending"] is None


def test_resume_other_day_continues_in_new_session(open_app):
    old_id = leave_chat(open_app(day=YESTERDAY, responses=[OPENING, turn()]))
    api = open_app(responses=[SUMMARY, BACK])
    assert api.opening_info()["pending"]["date_label"] == "12월 13일"
    chat = api.resume_chat()["chat"]
    store = api._services.store
    assert store.load_session(old_id).finished                       # 어제 대화는 어제 리포트로
    s = api._conv.session
    assert s.id != old_id and s.continued_from == old_id and s.messages == []
    assert len(chat["prior"]) == 3 and chat["prior_date"] == "12월 13일" and chat["messages"] == []
    msg = api.opening()["message"]
    assert msg["text"] == BACK["reply"]
    system, history, _ = api.fake.calls[-1]
    assert "come back to continue" in system
    assert history[0] == ("model", OPENING["reply"]) and history[1][1] == "I want to go hiking"
    assert api.opening_info()["pending"] is None


def test_starting_new_chat_wraps_up_the_left_one(open_app):
    old_id = leave_chat(open_app(day=YESTERDAY, responses=[OPENING, turn()]))
    api = open_app(responses=[SUMMARY])
    api.start_chat("business")
    assert api._services.store.load_session(old_id).finished
    assert api._conv.session.id != old_id


def test_drop_pending(open_app):
    old_id = leave_chat(open_app(responses=[OPENING, turn()]))
    api = open_app(responses=[SUMMARY])
    assert api.drop_pending() == {"ok": True}
    assert api._services.store.load_session(old_id).finished
    assert api.resume_info()["pending"] is None
    assert api.resume_chat()["error"]


def test_not_offered_when_old_or_empty(open_app):
    leave_chat(open_app(day=date(2026, 12, 1), responses=[OPENING, turn()]))   # 7일보다 전
    a = open_app(day=YESTERDAY, responses=[OPENING])
    a.start_chat("daily")
    a.opening()                                                                # 내가 한 말이 없다
    move_to_app_day(a)
    assert open_app().opening_info()["pending"] is None


def test_startup_keeps_the_offered_chat(open_app):
    old_id = leave_chat(open_app(day=YESTERDAY, responses=[OPENING, turn()]))
    api = open_app()
    run_startup(FakeLLM([]), api._services.store, api._services.settings, None, TODAY, keep_id=old_id)
    assert not api._services.store.load_session(old_id).finished
