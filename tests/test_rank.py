"""수다 랭크: 단·티어·퀘스트 보상·승급전 기회·단 하락."""

from datetime import date, timedelta

from talk import rank, rules
from talk.store import Store

DAY = date(2026, 12, 14)


def test_tiers_stage_and_level():
    assert rank.tier_info(rank.tier_index(6))["name"] == "아이언"
    assert rank.tier_info(rank.tier_index(11))["name"] == "브론즈"
    assert rank.tier_info(rank.tier_index(100))["name"] == "챌린저"
    assert [rank.is_promo_rank(r) for r in (9, 10, 20, 90, 100)] == [False, True, True, True, False]
    assert (rank.stage_of(30), rank.stage_of(31), rank.stage_of(61)) == ("colloquial", "slang", "idiom")
    assert rank.level_of(1) == 1.0 and rank.level_of(100) == 10.0
    assert rank.tier_info(6)["decays"] and not rank.tier_info(5)["decays"]


def test_start_rank_from_old_level_stops_at_first_promotion(tmp_path):
    assert rank.rank_from_level(1.0) == 1
    assert rank.rank_from_level(1.4) == 5
    assert rank.rank_from_level(2.9) == rules.TIER_SIZE   # 첫 승급전은 건너뛰지 않는다
    store = Store(tmp_path)
    assert rank.load(store, start_level=1.4, today=DAY)["rank"] == 5
    assert rank.load(store, start_level=9.0)["rank"] == 5   # 한 번 만들면 그대로


def _all_quests(store, day):
    for _ in range(rules.QUEST_QUIZ_COUNT):
        rank.record_quiz(store, day, True)
    rank.record_expr_used(store, day)


def test_three_quests_raise_one_rank_once_a_day(tmp_path):
    store = Store(tmp_path)
    rank.load(store, start_level=1.4, today=DAY)
    _all_quests(store, DAY)
    data, ev = rank.refresh(store, DAY, chat_min=10, goal_min=20)
    assert ev is None and data["rank"] == 5                 # 대화 시간이 모자라다
    data, ev = rank.refresh(store, DAY, chat_min=20, goal_min=20)
    assert ev == {"type": "rank_up", "rank": 6} and data["rank"] == 6
    data, ev = rank.refresh(store, DAY, chat_min=40, goal_min=20)
    assert ev is None and data["rank"] == 6                 # 하루 한 번만
    q = rank.quests(data, DAY, 20, 20, "follow up on")
    assert all(x["done"] for x in q) and q[1]["correct"] == rules.QUEST_QUIZ_COUNT


def test_quests_at_promo_rank_give_a_bonus_try(tmp_path):
    store = Store(tmp_path)
    rank.load(store, start_level=3.0, today=DAY)
    assert rank.promo_status(rank.load(store), DAY)["tries_left"] == rules.PROMO_TRIES_PER_DAY
    _all_quests(store, DAY)
    data, ev = rank.refresh(store, DAY, 30, 20)
    assert ev["type"] == "promo_bonus" and data["rank"] == 10
    assert rank.promo_status(data, DAY)["tries_left"] == rules.PROMO_TRIES_PER_DAY + 1


def test_promo_result_keeps_rank_on_fail_and_limits_tries(tmp_path):
    store = Store(tmp_path)
    rank.load(store, start_level=3.0, today=DAY)
    for _ in range(rules.PROMO_TRIES_PER_DAY):
        assert rank.promo_result(store, DAY, False)["rank"] == 10
    assert "error" in rank.promo_result(store, DAY, True)
    nxt = DAY + timedelta(days=1)
    assert rank.promo_result(store, nxt, True)["rank"] == 11
    assert "error" in rank.promo_result(store, nxt, True)   # 11단은 승급전 단이 아니다


def _at(store, r, last):
    data = rank.load(store)
    data.update(rank=r, last_active=last.isoformat(), decay_applied=0)
    rank.save(store, data)


def test_no_decay_below_diamond(tmp_path):
    store = Store(tmp_path)
    _at(store, 55, DAY)
    data, ev = rank.refresh(store, DAY + timedelta(days=30), 0, 20)
    assert data["rank"] == 55 and ev is None


def test_decay_starts_day_8_then_every_3_days_and_stops_at_tier_floor(tmp_path):
    store = Store(tmp_path)
    _at(store, 65, DAY)
    assert rank.refresh(store, DAY + timedelta(days=7), 0, 20)[0]["rank"] == 65
    data, ev = rank.refresh(store, DAY + timedelta(days=8), 0, 20)
    assert data["rank"] == 64 and ev["type"] == "decay"
    assert rank.refresh(store, DAY + timedelta(days=10), 0, 20)[0]["rank"] == 64
    assert rank.refresh(store, DAY + timedelta(days=11), 0, 20)[0]["rank"] == 63
    assert rank.refresh(store, DAY + timedelta(days=60), 0, 20)[0]["rank"] == 61   # 다이아몬드 첫 단 아래로는 안 간다


def test_decay_warning_and_rest_days(tmp_path):
    store = Store(tmp_path)
    _at(store, 65, DAY)
    st = rank.decay_status(rank.load(store), DAY + timedelta(days=5))
    assert st["days_left"] == 3 and not st["warn"]
    st = rank.decay_status(rank.load(store), DAY + timedelta(days=6))
    assert st["days_left"] == 2 and st["warn"]
    rest_day = DAY + timedelta(days=8)
    assert rank.use_rest_day(store, rest_day)["rest_left"] == rules.REST_DAYS_PER_MONTH - 1
    assert rank.refresh(store, rest_day, 0, 20)[0]["rank"] == 65   # 휴식일은 세지 않는다
    assert rank.refresh(store, rest_day + timedelta(days=1), 0, 20)[0]["rank"] == 64


def test_rest_days_are_limited_per_month(tmp_path):
    store = Store(tmp_path)
    _at(store, 65, DAY)
    for i in range(rules.REST_DAYS_PER_MONTH):
        assert rank.use_rest_day(store, date(2027, 1, 1 + i))["ok"]
    assert "error" in rank.use_rest_day(store, date(2027, 1, 20))
    assert rank.use_rest_day(store, date(2027, 2, 1))["ok"]


def test_activity_resets_decay(tmp_path):
    store = Store(tmp_path)
    _at(store, 65, DAY)
    later = DAY + timedelta(days=9)
    assert rank.refresh(store, later, 0, 20)[0]["rank"] == 64
    rank.record_expr_used(store, later)
    st = rank.decay_status(rank.load(store), later)
    assert st["days_left"] == rules.DECAY_AFTER_DAYS + 1
