"""커스텀 페르소나: 이름 번호, 정리, 일회용·저장, 프롬프트."""

from datetime import datetime

import pytest

from talk import personas
from talk.prompts import persona_text
from talk.store import Store

NOW = datetime(2026, 12, 14, 9, 0)
V = {"who": "뉴욕 브루클린의 단골 카페 바리스타", "traits": ["수다스러운", "유머 있는", "없는 성격"], "level": "normal",
     "situation": "아침에 커피를 주문하면서 동네 이야기를 나눠요", "me": "이 동네로 막 이사 온 한국인"}


def test_new_personas_are_numbered_and_start_unsaved(tmp_path):
    store = Store(tmp_path)
    a = personas.create(store, V, NOW)
    b = personas.create(store, V, NOW)
    assert (a["name"], b["name"]) == ("커스텀 1", "커스텀 2") and not a["saved"]
    assert a["traits"] == ["수다스러운", "유머 있는"]   # 없는 성격은 뺀다
    assert personas.initials(a["name"]) == "C1" and personas.initials("브루클린 바리스타") == "브"
    personas.remove(store, a["id"])
    assert personas.next_name(personas.load(store)) == "커스텀 3"   # 지운 번호를 다시 쓰지 않는다


def test_who_and_situation_are_required(tmp_path):
    with pytest.raises(ValueError):
        personas.create(Store(tmp_path), {**V, "who": " "}, NOW)
    with pytest.raises(ValueError):
        personas.create(Store(tmp_path), {**V, "situation": ""}, NOW)


def test_keep_saves_as_preset_with_name(tmp_path):
    store = Store(tmp_path)
    p = personas.create(store, V, NOW)
    assert personas.presets(store) == []
    personas.keep(store, p["id"], "브루클린 바리스타")
    assert [x["name"] for x in personas.presets(store)] == ["브루클린 바리스타"]
    q = personas.create(store, V, NOW)
    personas.keep(store, q["id"], "")
    assert personas.get(store, q["id"])["name"] == "커스텀 2"   # 이름을 비우면 그대로


def test_drop_unsaved_keeps_active_and_saved(tmp_path):
    store = Store(tmp_path)
    a, b, c = (personas.create(store, V, NOW) for _ in range(3))
    personas.keep(store, a["id"])
    assert personas.drop_unsaved(store, keep_id=c["id"]) == 1
    assert {x["id"] for x in personas.load(store)["items"]} == {a["id"], c["id"]}


def test_persona_prompt():
    text = persona_text({**V, "traits": ["수다스러운"], "level": "native"})
    assert "barista" not in text and "바리스타" in text and "chatty" in text and "native speed" in text
    assert "The user plays" in text
