"""프로필(이름, 영어 수준, 학습 목표, 관심 주제)과 상황별 프리셋. data/profile.json에 저장한다.

하루 목표는 눈치백단이 settings.json에서 읽으므로 settings에만 둔다. 프리셋에는 함께 저장했다가 적용할 때 돌려준다.
"""

import uuid
from dataclasses import asdict, dataclass, field

from talk.store import Store

FILE = "profile.json"
LEVELS = {
    "beginner": ("초급", "짧은 문장 위주"),
    "intermediate": ("중급", "일상 대화 가능"),
    "advanced": ("고급", "토론·업무 수준"),
}
DEFAULT_LEVEL = "intermediate"
GOAL_CHOICES = ["일상 회화", "업무·면접", "여행", "시험 대비"]
MAX_TEXT = 200
MAX_GOALS = 12
PRESET_FIELDS = ("level", "goals", "interests")


@dataclass
class Profile:
    name: str = ""
    level: str = DEFAULT_LEVEL
    goals: list[str] = field(default_factory=list)
    interests: str = ""
    presets: list[dict] = field(default_factory=list)   # {id, name, level, goals, interests, daily_goal_min}
    active_preset: str | None = None


def _text(v) -> str:
    return str(v).strip()[:MAX_TEXT] if isinstance(v, str) else ""


def _goals(v) -> list[str]:
    out = []
    for g in v if isinstance(v, list) else []:
        g = _text(g)
        if g and g not in out:
            out.append(g)
    return out[:MAX_GOALS]


def _level(v) -> str:
    return v if v in LEVELS else DEFAULT_LEVEL


def _preset(raw) -> dict | None:
    if not isinstance(raw, dict) or not _text(raw.get("id")):
        return None
    goal = raw.get("daily_goal_min")
    return {"id": _text(raw["id"]), "name": _text(raw.get("name")) or "프리셋", "level": _level(raw.get("level")),
            "goals": _goals(raw.get("goals")), "interests": _text(raw.get("interests")),
            "daily_goal_min": goal if isinstance(goal, int) and goal > 0 else None}


def clean(raw: dict) -> Profile:
    presets = [p for p in (_preset(x) for x in (raw.get("presets") if isinstance(raw.get("presets"), list) else []))
               if p]
    active = raw.get("active_preset")
    return Profile(name=_text(raw.get("name")), level=_level(raw.get("level")), goals=_goals(raw.get("goals")),
                   interests=_text(raw.get("interests")), presets=presets,
                   active_preset=active if any(p["id"] == active for p in presets) else None)


def load_profile(store: Store) -> Profile | None:
    """아직 만들지 않았으면 None (첫 실행 안내를 보여 줄 때 쓴다)."""
    raw = store.load_json(FILE, None)
    return clean(raw) if isinstance(raw, dict) else None


def save_profile(store: Store, p: Profile) -> None:
    store.save_json(FILE, asdict(clean(asdict(p))))


def save_preset(p: Profile, name: str, daily_goal_min: int | None) -> dict:
    """지금 프로필을 프리셋으로 저장한다. 이름을 비우면 '프리셋 N'."""
    preset = _preset({"id": uuid.uuid4().hex[:8], "name": _text(name) or f"프리셋 {len(p.presets) + 1}",
                      **{k: getattr(p, k) for k in PRESET_FIELDS}, "daily_goal_min": daily_goal_min})
    p.presets.append(preset)
    p.active_preset = preset["id"]
    return preset


def _find(p: Profile, preset_id: str) -> dict:
    for x in p.presets:
        if x["id"] == preset_id:
            return x
    raise KeyError(preset_id)


def apply_preset(p: Profile, preset_id: str) -> int | None:
    """프리셋 내용을 프로필에 적용한다. 프리셋에 저장된 하루 목표(없으면 None)를 돌려준다."""
    x = _find(p, preset_id)
    p.level, p.goals, p.interests = x["level"], list(x["goals"]), x["interests"]
    p.active_preset = preset_id
    return x["daily_goal_min"]


def rename_preset(p: Profile, preset_id: str, name: str) -> None:
    if _text(name):
        _find(p, preset_id)["name"] = _text(name)


def delete_preset(p: Profile, preset_id: str) -> None:
    p.presets = [x for x in p.presets if x["id"] != preset_id]
    if p.active_preset == preset_id:
        p.active_preset = None
