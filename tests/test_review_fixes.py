import threading

import httpx

from talk.conversation import Conversation
from talk.llm import FakeLLM, GeminiLLM
from talk.memory import finish_session, load_memory
from talk.reports import load_daily
from talk.store import Store
from tests.test_conversation import MEMORY, PLAN
from tests.test_memory import SUMMARY, VERY, session
from tests.test_store import make_session


def test_discarded_conversation_opening_does_not_save(tmp_path):
    store = Store(tmp_path)
    conv = Conversation(FakeLLM([{"reply": "Hi!"}]), store, PLAN, "daily", MEMORY)
    conv.discard()
    conv.opening()
    assert store.list_sessions() == []


def test_concurrent_session_saves(tmp_path):
    store = Store(tmp_path)
    s = make_session()
    errors = []

    def hammer():
        try:
            for _ in range(150):
                store.save_session(s)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=hammer) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and store.load_session(s.id) == s


def test_finish_session_idempotent_without_finished_flag(tmp_path):
    store = Store(tmp_path)
    s = session("a", "2026-11-03", [VERY])
    finish_session(FakeLLM([SUMMARY]), store, s)
    assert s.finished is False  # 표시는 finalize의 마지막 단계에서
    finish_session(FakeLLM([]), store, s)  # 다시 불러도 AI를 부르지 않고 두 번 세지 않는다
    assert load_memory(store)["mistakes"]["very + verb"]["count"] == 1


def test_finalize_writes_daily_then_marks_finished(tmp_path):
    store = Store(tmp_path)
    finish_session(FakeLLM([SUMMARY]), store, session("old", "2026-11-03", [VERY]))
    s = session("a", "2026-11-04", [VERY])
    finish_session(FakeLLM([SUMMARY]), store, s)  # 여기서 앱이 꺼졌다고 치자
    from talk.reports import finalize_session
    report = finalize_session(FakeLLM([]), store, s)
    assert report["sessions"][0]["id"] == "a" and report["repeated"][0]["count"] == 2
    assert store.load_session("a").finished is True
    assert load_daily(store, "2026-11-04")["seconds"] == 600


def test_gemini_client_has_timeout():
    llm = GeminiLLM("k", "m")
    assert llm._http_options().timeout == 30_000


def test_timeout_is_retried():
    waits = []
    llm = GeminiLLM("k", "m", sleep=waits.append)
    seq = [httpx.ReadTimeout("slow"), '{"a": 1}']

    def call(*a):
        item = seq.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
    llm._call = call
    assert llm.generate_json("s", [], {}) == {"a": 1} and waits == [2]


