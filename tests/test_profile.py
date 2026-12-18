from talk.profile import (GOAL_CHOICES, LEVELS, Profile, apply_preset, delete_preset, load_profile, rename_preset,
                          save_preset, save_profile)
from talk.store import Store


def test_no_profile_until_saved(tmp_path):
    store = Store(tmp_path)
    assert load_profile(store) is None
    save_profile(store, Profile(name="도연"))
    p = load_profile(store)
    assert p.name == "도연" and p.level == "intermediate" and p.goals == [] and p.presets == []


def test_clean_drops_bad_values(tmp_path):
    store = Store(tmp_path)
    store.save_json("profile.json", {"name": "  도연  ", "level": "expert", "goals": ["일상 회화", "", "일상 회화", 3],
                                     "interests": None, "presets": "nope", "unknown": 1})
    p = load_profile(store)
    assert p.name == "도연" and p.level == "intermediate"
    assert p.goals == ["일상 회화"] and p.interests == "" and p.presets == []


def test_broken_file_reads_as_no_profile(tmp_path):
    store = Store(tmp_path)
    (tmp_path / "profile.json").write_text("{broken", encoding="utf-8")
    assert load_profile(store) is None


def test_presets_save_apply_rename_delete(tmp_path):
    store = Store(tmp_path)
    p = Profile(name="도연", level="beginner", goals=["여행"], interests="요리")
    preset = save_preset(p, "여행 전", daily_goal_min=10)
    assert preset["name"] == "여행 전" and preset["daily_goal_min"] == 10
    p.level, p.goals = "advanced", ["업무·면접"]
    save_preset(p, "", daily_goal_min=30)
    assert [x["name"] for x in p.presets] == ["여행 전", "프리셋 2"]  # 이름을 비우면 순서대로

    goal = apply_preset(p, preset["id"])
    assert goal == 10 and p.level == "beginner" and p.goals == ["여행"] and p.active_preset == preset["id"]
    assert p.name == "도연"  # 이름은 프리셋과 상관없이 그대로

    rename_preset(p, preset["id"], "  여행 직전 ")
    assert p.presets[0]["name"] == "여행 직전"
    delete_preset(p, preset["id"])
    assert [x["name"] for x in p.presets] == ["프리셋 2"] and p.active_preset is None
    save_profile(store, p)
    assert load_profile(store).presets[0]["name"] == "프리셋 2"


def test_choices_are_fixed():
    assert list(LEVELS) == ["beginner", "intermediate", "advanced"]
    assert GOAL_CHOICES == ["일상 회화", "업무·면접", "여행", "시험 대비"]
