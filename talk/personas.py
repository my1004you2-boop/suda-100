"""커스텀 페르소나 (시안 4-1~4-5). data/personas.json에 저장한다.

새로 만든 페르소나는 '임시'(saved=False)로 시작하고, 대화를 마칠 때 저장하거나(프리셋) 지운다(일회용).
지워도 대화 기록과 리포트는 남는다 (세션 파일에 페르소나 사본이 있다).
"""

import re
import threading
import uuid
from datetime import datetime

from talk.store import Store

FILE = "personas.json"
TRAITS = {"친절한": "kind", "수다스러운": "chatty", "유머 있는": "funny", "차분한": "calm", "빠른 말투": "fast-talking"}
LEVELS = {"easy": "쉽게", "normal": "보통", "native": "원어민 속도"}
DEFAULT_LEVEL = "normal"
MAX_TRAITS = 3
MAX_TEXT = 120
MAX_NAME = 30
DEFAULT_NAME = "커스텀 {n}"

_lock = threading.Lock()


def _text(v, n=MAX_TEXT) -> str:
    return " ".join(str(v).split())[:n] if isinstance(v, str) else ""


def load(store: Store) -> dict:
    data = store.load_json(FILE, None)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        data = {"items": [], "next": 1}
    data.setdefault("next", 1)
    return data


def save(store: Store, data: dict) -> None:
    store.save_json(FILE, data)


def next_name(data: dict) -> str:
    """'커스텀 1', '커스텀 2' …: 지금까지 만든 수에 이어서 번호를 붙인다."""
    used = {it["name"] for it in data["items"]}
    n = data.get("next", 1)
    while DEFAULT_NAME.format(n=n) in used:
        n += 1
    return DEFAULT_NAME.format(n=n)


def clean(values: dict) -> dict:
    """화면에서 받은 값을 정리한다. who·situation이 비면 ValueError."""
    v = values if isinstance(values, dict) else {}
    traits = [t for t in v.get("traits") or [] if t in TRAITS][:MAX_TRAITS]
    out = {"name": _text(v.get("name"), MAX_NAME), "who": _text(v.get("who")), "traits": list(dict.fromkeys(traits)),
           "level": v.get("level") if v.get("level") in LEVELS else DEFAULT_LEVEL,
           "situation": _text(v.get("situation")), "me": _text(v.get("me"))}
    if not out["who"]:
        raise ValueError("AI가 누구인지 적어 주세요.")
    if not out["situation"]:
        raise ValueError("어떤 상황인지 적어 주세요.")
    return out


def initials(name: str) -> str:
    """말풍선 아바타 글자: '커스텀 1' → 'C1', 그 밖에는 이름 첫 글자."""
    m = re.fullmatch(r"커스텀\s*(\d+)", name or "")
    return f"C{m.group(1)}" if m else (name or "C")[:1].upper()


def summary(p: dict) -> str:
    """목록에 보여 줄 한 줄: 상황 · 난이도."""
    return " · ".join(x for x in (p.get("situation", ""), LEVELS.get(p.get("level"), "")) if x)


def create(store: Store, values: dict, now: datetime) -> dict:
    """새 페르소나(임시). 이름을 비우면 '커스텀 N'."""
    v = clean(values)
    with _lock:
        data = load(store)
        name = v["name"] or next_name(data)
        p = {"id": "p_" + uuid.uuid4().hex[:10], **v, "name": name, "saved": False,
             "created_at": now.isoformat(timespec="seconds"), "last_used": now.isoformat(timespec="seconds")}
        data["items"].append(p)
        if re.fullmatch(r"커스텀\s*\d+", name):
            data["next"] = max(data["next"], int(name.split()[-1]) + 1)
        save(store, data)
        return p


def get(store: Store, pid: str) -> dict | None:
    return next((p for p in load(store)["items"] if p["id"] == pid), None)


def update(store: Store, pid: str, values: dict, now: datetime | None = None) -> dict | None:
    v = clean(values)
    with _lock:
        data = load(store)
        p = next((x for x in data["items"] if x["id"] == pid), None)
        if p is None:
            return None
        p.update({k: val for k, val in v.items() if k != "name" or val})
        if now:
            p["last_used"] = now.isoformat(timespec="seconds")
        save(store, data)
        return p


def keep(store: Store, pid: str, name: str = "") -> dict | None:
    """'네, 또 쓸래요' → 프리셋으로 저장. 이름을 비우면 지금 이름(커스텀 N) 그대로."""
    with _lock:
        data = load(store)
        p = next((x for x in data["items"] if x["id"] == pid), None)
        if p is None:
            return None
        if _text(name, MAX_NAME):
            p["name"] = _text(name, MAX_NAME)
        p["saved"] = True
        save(store, data)
        return p


def remove(store: Store, pid: str) -> bool:
    with _lock:
        data = load(store)
        n = len(data["items"])
        data["items"] = [x for x in data["items"] if x["id"] != pid]
        save(store, data)
        return len(data["items"]) < n


def presets(store: Store) -> list[dict]:
    """'내 커스텀': 저장한 것만, 최근에 쓴 순."""
    items = [p for p in load(store)["items"] if p.get("saved")]
    return sorted(items, key=lambda p: p.get("last_used", ""), reverse=True)


def drop_unsaved(store: Store, keep_id: str | None = None) -> int:
    """앱이 꺼져서 묻지 못한 임시 페르소나를 정리한다 (지금 대화 중인 것은 남긴다)."""
    with _lock:
        data = load(store)
        n = len(data["items"])
        data["items"] = [x for x in data["items"] if x.get("saved") or x["id"] == keep_id]
        if len(data["items"]) < n:
            save(store, data)
        return n - len(data["items"])
