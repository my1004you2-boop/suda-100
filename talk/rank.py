"""수다 랭크: 단(1~100)·티어·일일 퀘스트·승급전 기회·다이아몬드부터의 단 하락.

규칙 숫자는 모두 talk/rules.py에 있다. 상태는 data/rank.json 하나에 저장한다.
"""

import threading
from datetime import date, timedelta

from talk import rules
from talk.store import Store

FILE = "rank.json"
QUESTS = ("chat", "quiz", "expr")
HISTORY_MAX = 200
DAYS_KEEP = 60

_lock = threading.Lock()


# ----- 단 · 티어 · 단계 -----

def clamp(rank) -> int:
    try:
        return max(1, min(rules.RANK_MAX, int(rank)))
    except (TypeError, ValueError):
        return 1


def tier_index(rank: int) -> int:
    return min(len(rules.TIERS) - 1, (clamp(rank) - 1) // rules.TIER_SIZE)


def tier_first(rank: int) -> int:
    return tier_index(rank) * rules.TIER_SIZE + 1


def tier_info(i: int) -> dict:
    tid, name = rules.TIERS[i]
    first = i * rules.TIER_SIZE + 1
    return {"index": i, "id": tid, "name": name, "first": first, "last": first + rules.TIER_SIZE - 1,
            "stage": rules.STAGE_BY_TIER[i], "decays": first >= rules.DECAY_FROM_RANK}


def stage_of(rank: int) -> str:
    return rules.STAGE_BY_TIER[tier_index(rank)]


def is_promo_rank(rank: int) -> bool:
    """티어의 마지막 단(10, 20 … 90)에서는 승급전을 통과해야 다음 단으로 간다."""
    rank = clamp(rank)
    return rank % rules.TIER_SIZE == 0 and rank < rules.RANK_MAX


def level_of(rank: int) -> float:
    """대화 수준(1~10)은 단에서 계산한다."""
    span = rules.LEVEL_MAX - rules.LEVEL_MIN
    return round(rules.LEVEL_MIN + span * (clamp(rank) - 1) / (rules.RANK_MAX - 1), 1)


def rank_from_level(level: float) -> int:
    """예전 '대화 수준'에서 처음 단을 정할 때 (첫 승급전은 건너뛰지 않는다)."""
    span = rules.LEVEL_MAX - rules.LEVEL_MIN
    rank = 1 + round((float(level) - rules.LEVEL_MIN) * (rules.RANK_MAX - 1) / span)
    return clamp(min(rank, rules.TIER_SIZE))


# ----- 저장 -----

def _empty(rank: int = 1) -> dict:
    return {"rank": clamp(rank), "history": [], "days": {}, "rest": [], "last_active": None, "decay_applied": 0}


def load(store: Store, start_level: float | None = None, today: date | None = None) -> dict:
    """rank.json. 처음이면 예전 대화 수준에서 시작 단을 정해 만든다."""
    data = store.load_json(FILE, None)
    if not isinstance(data, dict):
        rank = rank_from_level(start_level) if start_level is not None else 1
        data = _empty(rank)
        if today is not None:
            data["history"].append({"date": today.isoformat(), "rank": data["rank"], "why": "start"})
            data["last_active"] = today.isoformat()
        store.save_json(FILE, data)
        return data
    base = _empty()
    base.update(data)
    base["rank"] = clamp(base["rank"])
    return base


def save(store: Store, data: dict) -> None:
    days = data.get("days", {})
    for old in sorted(days)[:-DAYS_KEEP]:
        days.pop(old, None)
    data["history"] = data.get("history", [])[-HISTORY_MAX:]
    store.save_json(FILE, data)


def _day(data: dict, today: date) -> dict:
    d = data["days"].setdefault(today.isoformat(), {})
    for k, v in (("quiz", 0), ("quiz_correct", 0), ("expr", False), ("rewarded", False), ("promo_used", 0),
                 ("promo_bonus", 0)):
        d.setdefault(k, v)
    return d


def _move(data: dict, rank: int, today: date, why: str) -> None:
    data["rank"] = clamp(rank)
    data["history"].append({"date": today.isoformat(), "rank": data["rank"], "why": why})


# ----- 퀘스트 -----

def quests(data: dict, today: date, chat_min: int, goal_min: int, expr_text: str) -> list[dict]:
    d = data["days"].get(today.isoformat(), {})
    quiz_n, quiz_ok = d.get("quiz", 0), d.get("quiz_correct", 0)
    need = rules.QUEST_QUIZ_COUNT
    return [
        {"id": "chat", "title": f"대화 {goal_min}분 채우기", "done": chat_min >= goal_min,
         "progress": min(chat_min, goal_min), "total": goal_min, "unit": "분"},
        {"id": "quiz", "title": f"일일 퀴즈 {need}문제", "done": quiz_n >= need,
         "progress": min(quiz_n, need), "total": need, "correct": quiz_ok, "unit": "문제"},
        {"id": "expr", "title": "오늘의 표현 써먹기", "done": bool(d.get("expr")), "expr": expr_text},
    ]


def _active(data: dict, today: date) -> None:
    data["last_active"] = today.isoformat()
    data["decay_applied"] = 0


def record_quiz(store: Store, today: date, correct: bool) -> dict:
    with _lock:
        data = load(store)
        d = _day(data, today)
        d["quiz"] += 1
        d["quiz_correct"] += bool(correct)
        if d["quiz"] >= rules.QUEST_QUIZ_COUNT:
            _active(data, today)
        save(store, data)
        return data


def record_expr_used(store: Store, today: date) -> bool:
    """오늘의 표현을 대화에서 썼다. 처음 쓴 거면 True."""
    with _lock:
        data = load(store)
        d = _day(data, today)
        if d["expr"]:
            return False
        d["expr"] = True
        _active(data, today)
        save(store, data)
        return True


def refresh(store: Store, today: date, chat_min: int, goal_min: int) -> tuple[dict, dict | None]:
    """하락을 적용하고, 오늘 퀘스트 3개를 다 끝냈으면 보상(1단 상승 또는 승급전 기회 +1)을 준다.
    돌려주는 event: {"type": "rank_up"|"promo_bonus"|"decay", ...} 또는 None."""
    with _lock:
        data = load(store)
        event = _apply_decay(data, today)
        d = _day(data, today)
        if chat_min >= goal_min:
            _active(data, today)
        done = chat_min >= goal_min and d["quiz"] >= rules.QUEST_QUIZ_COUNT and d["expr"]
        if done and not d["rewarded"]:
            d["rewarded"] = True
            if is_promo_rank(data["rank"]):
                d["promo_bonus"] = rules.PROMO_BONUS_FOR_QUESTS
                event = {"type": "promo_bonus", "rank": data["rank"]}
            elif data["rank"] < rules.RANK_MAX:
                _move(data, data["rank"] + 1, today, "quests")
                event = {"type": "rank_up", "rank": data["rank"]}
            else:
                event = {"type": "quests_done", "rank": data["rank"]}
        save(store, data)
        return data, event


# ----- 승급전 기회 -----

def promo_status(data: dict, today: date) -> dict:
    d = data["days"].get(today.isoformat(), {})
    total = rules.PROMO_TRIES_PER_DAY + d.get("promo_bonus", 0)
    used = d.get("promo_used", 0)
    rank = data["rank"]
    nxt = tier_info(min(tier_index(rank) + 1, len(rules.TIERS) - 1))
    return {"ready": is_promo_rank(rank), "tries_total": total, "tries_left": max(0, total - used),
            "bonus": d.get("promo_bonus", 0), "next_tier": nxt}


def promo_result(store: Store, today: date, passed: bool) -> dict:
    """승급전 결과 (Phase 6). 기회를 하나 쓰고, 통과하면 다음 티어의 첫 단으로. 떨어져도 단은 그대로."""
    with _lock:
        data = load(store)
        if not is_promo_rank(data["rank"]):
            return {"error": "지금은 승급전 단이 아니에요."}
        st = promo_status(data, today)
        if st["tries_left"] <= 0:
            return {"error": "오늘 승급전 기회를 다 썼어요. 내일 다시 도전해요."}
        _day(data, today)["promo_used"] += 1
        _active(data, today)
        if passed:
            _move(data, data["rank"] + 1, today, "promotion")
        save(store, data)
        return {"rank": data["rank"], "passed": bool(passed), "tries_left": st["tries_left"] - 1}


# ----- 하락 · 휴식권 -----

def _inactive_days(data: dict, today: date) -> int:
    """마지막으로 퀘스트를 한 날 다음부터 오늘까지, 휴식권을 쓴 날을 뺀 날 수."""
    if not data.get("last_active"):
        return 0
    try:
        last = date.fromisoformat(data["last_active"])
    except ValueError:
        return 0
    rest = set(data.get("rest", []))
    n, d = 0, last + timedelta(days=1)
    while d <= today:
        n += d.isoformat() not in rest
        d += timedelta(days=1)
    return n


def _drops_due(inactive: int) -> int:
    first = rules.DECAY_AFTER_DAYS + 1
    return 0 if inactive < first else 1 + (inactive - first) // rules.DECAY_EVERY_DAYS


def _apply_decay(data: dict, today: date) -> dict | None:
    if data["rank"] < rules.DECAY_FROM_RANK:
        return None
    due = _drops_due(_inactive_days(data, today))
    new = due - data.get("decay_applied", 0)
    if new <= 0:
        return None
    data["decay_applied"] = due
    floor = tier_first(data["rank"])
    target = max(floor, data["rank"] - new)
    if target == data["rank"]:
        return None
    _move(data, target, today, "decay")
    return {"type": "decay", "rank": target}


def decay_status(data: dict, today: date) -> dict:
    """하락 알림: 다음 하락까지 남은 날. 다이아몬드 아래거나 티어 첫 단이면 하락이 없다."""
    month = today.strftime("%Y-%m")
    rest_used = sum(1 for d in data.get("rest", []) if d.startswith(month))
    out = {"applies": data["rank"] >= rules.DECAY_FROM_RANK, "days_left": None, "warn": False,
           "rest_left": max(0, rules.REST_DAYS_PER_MONTH - rest_used),
           "resting_today": today.isoformat() in data.get("rest", [])}
    if not out["applies"] or data["rank"] == tier_first(data["rank"]):
        return out
    inactive = _inactive_days(data, today)
    first = rules.DECAY_AFTER_DAYS + 1
    left = first - inactive if inactive < first else rules.DECAY_EVERY_DAYS - (inactive - first) % rules.DECAY_EVERY_DAYS
    out["days_left"] = left
    out["warn"] = left <= rules.DECAY_WARN_DAYS
    return out


def use_rest_day(store: Store, today: date) -> dict:
    """오늘을 휴식일로: 하락 날짜 계산에서 빠진다. 한 달에 REST_DAYS_PER_MONTH번."""
    with _lock:
        data = load(store)
        st = decay_status(data, today)
        if st["resting_today"]:
            return {"ok": True, "rest_left": st["rest_left"]}
        if st["rest_left"] <= 0:
            return {"error": "이번 달 휴식권을 다 썼어요."}
        data["rest"] = [d for d in data.get("rest", []) if d >= (today - timedelta(days=62)).isoformat()]
        data["rest"].append(today.isoformat())
        save(store, data)
        return {"ok": True, "rest_left": st["rest_left"] - 1}
