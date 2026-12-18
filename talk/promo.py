"""승급전 판정 (시안 5-1~5-4). 통과 조건 숫자는 talk/rules.py.

한 번의 도전 상태(attempt)는 JSON으로 바꿀 수 있는 dict이고, 세션 파일의 promo에도 결과를 남긴다.
"""

import random
import re
from collections import Counter

from talk import expressions, rules, vocab
from talk.prompts import ERROR_TYPES


def pick_expressions(items: list[dict], stage: str, rng: random.Random, n: int | None = None) -> list[str]:
    """이번 티어 표현 후보: 단어장에서 이 단계 표현(아직 못 외운 것 먼저) → 모자라면 기본 목록에서."""
    n = n or rules.PROMO_EXPRESSION_CHOICES
    # 대화에 녹일 수 있는 구문만 (한 단어·문법 교정·"have (food)"처럼 괄호가 있는 것은 뺀다)
    mine = [it for it in items if it.get("stage") == stage and vocab.kind_of(it["text"]) == "phrase"
            and "(" not in it["text"]]
    rng.shuffle(mine)
    mine.sort(key=lambda it: vocab.status_of(it) == "mastered")
    out: list[str] = []
    for it in mine:
        if vocab.norm(it["text"]) not in {vocab.norm(x) for x in out}:
            out.append(it["text"])
        if len(out) >= n:
            return out
    pool = [e["text"] for e in expressions.EXPRESSIONS if e["stage"] == stage]
    rng.shuffle(pool)
    for t in pool:
        if vocab.norm(t) not in {vocab.norm(x) for x in out}:
            out.append(t)
        if len(out) >= n:
            break
    return out


def new_attempt(rank: int, mission: dict, exprs: list[str], tier: dict, next_tier: dict) -> dict:
    return {"rank": rank, "mission": mission["title"], "role_ko": mission.get("role_ko", ""),
            "expressions": exprs, "used": [], "corrections": 0, "tier": tier, "next_tier": next_tier,
            "decided": None}


def is_correction(user_text: str, correction) -> bool:
    """원어민 표현 카드가 뜬 턴인지. 이어 말하기 제안(extend)만 있고 문장이 그대로면 세지 않는다."""
    if correction is None or not (correction.native or "").strip():
        return False
    return _flat(correction.native) != _flat(user_text)


def _flat(text: str) -> str:
    """대소문자·문장부호·아포스트로피 차이는 교정으로 보지 않는다 ("i cant" = "I can't")."""
    return " ".join(re.sub(r"[^a-z0-9 ]+", "", (text or "").lower().replace("’", "'")).split())


def on_turn(attempt: dict, user_text: str, correction) -> list[str]:
    """한 마디를 반영한다. 새로 쓴 이번 티어 표현을 돌려준다."""
    if is_correction(user_text, correction):
        attempt["corrections"] += 1
    new = [e for e in attempt["expressions"] if e not in attempt["used"] and vocab.uses(user_text, e)]
    attempt["used"] += new
    return new


def checks(attempt: dict, seconds: int) -> list[dict]:
    need_s = rules.PROMO_MIN_MINUTES * 60
    return [
        {"id": "time", "ok": seconds >= need_s, "value": seconds, "goal": need_s},
        {"id": "corrections", "ok": attempt["corrections"] <= rules.PROMO_MAX_CORRECTIONS,
         "value": attempt["corrections"], "goal": rules.PROMO_MAX_CORRECTIONS},
        {"id": "expressions", "ok": len(attempt["used"]) >= rules.PROMO_TIER_EXPRESSIONS,
         "value": len(attempt["used"]), "goal": rules.PROMO_TIER_EXPRESSIONS},
    ]


def verdict(attempt: dict, seconds: int, quit: bool = False) -> str | None:
    """'pass'·'fail' 또는 아직(None). 교정이 넘치면 바로 실패, 조건을 다 채우면 바로 통과,
    제한 시간이 지나거나 그만두면 실패."""
    if attempt["corrections"] > rules.PROMO_MAX_CORRECTIONS:
        return "fail"
    if all(c["ok"] for c in checks(attempt, seconds)):
        return "pass"
    if quit or seconds >= rules.PROMO_MAX_MINUTES * 60:
        return "fail"
    return None


def tips(session, limit: int = 2) -> dict:
    """실패했을 때 '다음엔 이것만 조심해요': 가장 많이 나온 틀린 유형과 그 문장들."""
    pairs = []
    for m, turn in zip([m for m in session.messages if m.role == "user"], session.turns):
        if is_correction(m.text, m.correction):
            kinds = [x.error_type for x in turn.mistakes if x.error_type]
            pairs.append((kinds[0] if kinds else "", m.text, m.correction.native))
    if not pairs:
        return {"type_ko": "", "items": []}
    common = Counter(k for k, _, _ in pairs if k).most_common(1)
    kind = common[0][0] if common else ""
    pairs.sort(key=lambda p: p[0] != kind)
    return {"type_ko": ERROR_TYPES.get(kind, ""),
            "items": [{"wrong": w, "right": r} for _, w, r in pairs[:limit]]}
