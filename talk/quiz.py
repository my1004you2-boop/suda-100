"""단어장 복습 퀴즈: 복습할 때가 된 표현부터 문제를 만든다.

문제 종류 (표현에 있는 정보로 낼 수 있는 것 중에서 고른다)
- meaning: 한국어 뜻을 보고 영어 표현 고르기
- blank:   문장의 빈칸에 들어갈 표현 고르기
- natural: 내가 했던 문장과 교정된 문장 중 더 자연스러운 쪽 고르기
"""

import random
from datetime import datetime

from talk import rules, vocab

PROMPTS = {
    "meaning": "이 뜻에 맞는 표현은?",
    "blank": "빈칸에 들어갈 표현은?",
    "natural": "어느 쪽이 더 자연스러울까요?",
}
BLANK = "_____"


def _blanked(sentence: str, text: str) -> str | None:
    p = vocab._pattern(text)
    if not p or not sentence:
        return None
    out, n = p.subn(BLANK, sentence, count=1)
    return out if n else None


def _choices(item: dict, others: list[dict], rng: random.Random, n: int = 4) -> list[str]:
    seen = {vocab.norm(item["text"])}
    pool = []
    for o in others:
        k = vocab.norm(o["text"])
        if k and k not in seen and len(o["text"]) <= 60:
            seen.add(k)
            pool.append(o["text"])
    # 비슷한 길이(단어 수)부터 보여 주면 찍기 어렵다
    words = len(item["text"].split())
    pool.sort(key=lambda t: (abs(len(t.split()) - words), rng.random()))
    opts = [item["text"]] + pool[:n - 1]
    rng.shuffle(opts)
    return opts


def _question(item: dict, others: list[dict], rng: random.Random) -> dict | None:
    ctx = item.get("context") or {}
    kinds = []
    if item.get("meaning_ko") and len(others) >= 2:
        kinds.append("meaning")
    sentence = ctx.get("corrected") or ""
    blanked = _blanked(sentence, item["text"]) if sentence and vocab.norm(sentence) != vocab.norm(item["text"]) else None
    if blanked and len(others) >= 2:
        kinds.append("blank")
    wrong = (ctx.get("sentence") or ctx.get("original") or "").strip()
    right = (ctx.get("corrected") or "").strip()
    if wrong and right and vocab.norm(wrong) != vocab.norm(right):
        kinds.append("natural")
    if not kinds:
        return None
    kind = rng.choice(kinds)
    q = {"item_id": item["id"], "type": kind, "prompt": PROMPTS[kind], "text": item["text"],
         "meaning_ko": item.get("meaning_ko", "")}
    if kind == "natural":
        opts = [right, wrong]
        rng.shuffle(opts)
        q.update(options=opts, answer=opts.index(right), explain=f"자연스러운 문장: {right}")
    else:
        opts = _choices(item, others, rng)
        q.update(options=opts, answer=opts.index(item["text"]))
        if kind == "meaning":
            q["question"] = item["meaning_ko"]
        else:
            q["question"] = blanked
            q["sentence"] = sentence
    return q


def build(items: list[dict], now: datetime, rng: random.Random | None = None, size: int | None = None) -> list[dict]:
    """복습할 때가 된 것 → 아직 못 외운 것 → 나머지 순으로 문제를 만든다."""
    rng = rng or random.Random()
    size = size or rules.QUIZ_SIZE
    if len(items) < rules.QUIZ_MIN_ITEMS:
        return []
    order = sorted(items, key=lambda it: (not vocab.is_due(it, now), vocab.status_of(it) == "mastered",
                                          it.get("last_reviewed") or "", rng.random()))
    questions = []
    for it in order:
        q = _question(it, [o for o in items if o["id"] != it["id"]], rng)
        if q:
            questions.append(q)
        if len(questions) >= size:
            break
    return questions

