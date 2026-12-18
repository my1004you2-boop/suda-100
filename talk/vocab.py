"""단어장: 교정·추천 표현 자동 저장, 직접 추가, 대화 속 사용 감지, 예전 실수 기록 옮기기.

data/vocab.json = {"version": 1, "items": [VocabItem...], "migrated_memory": bool}
"""

import re
import threading
import uuid
from datetime import datetime, timedelta

from talk import rules
from talk.store import Store

VOCAB_FILE = "vocab.json"
VERSION = 1

KINDS = ("word", "phrase", "grammar")
SOURCES = ("manual", "correction", "better_phrase", "promotion")
STATUSES = ("new", "reviewing", "used", "mastered")
STATUS_KO = {"new": "새 표현", "reviewing": "복습 중", "used": "사용함", "mastered": "익힘"}

# 실수 영역 → 저장 출처. 문법·철자는 '교정', 단어·표현은 '더 나은 표현'
_SOURCE_OF_AREA = {"grammar": "correction", "spelling": "correction",
                   "vocabulary": "better_phrase", "expression": "better_phrase"}

_lock = threading.RLock()   # 화면 요청은 각자 스레드에서 오므로 읽고-고치고-쓰기를 한 번에


# ── 저장 ──────────────────────────────────────────────────────────

def load(store: Store) -> dict:
    data = store.load_json(VOCAB_FILE, None)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        data = {"version": VERSION, "items": [], "migrated_memory": False}
    data["items"] = [it for it in data["items"] if isinstance(it, dict) and it.get("id") and it.get("text")]
    return data


def save(store: Store, data: dict) -> None:
    store.save_json(VOCAB_FILE, data)


# ── 표현 다루기 ───────────────────────────────────────────────────

def bare(text: str) -> str:
    """"have (food)" → "have". 괄호 속 설명과 앞뒤 문장부호를 뺀다."""
    t = re.sub(r"\([^)]*\)", " ", text or "")
    t = re.sub(r"\s+", " ", t).strip(" \t.,!?;:\"'")
    return t


def norm(text: str) -> str:
    return bare(text).lower()


def kind_of(text: str, area: str = "") -> str:
    if area == "grammar":
        return "grammar"
    return "word" if len(bare(text).split()) <= 1 else "phrase"


IRREGULAR = {
    "be": ["am", "is", "are", "was", "were", "been", "being"], "have": ["has", "had", "having"],
    "do": ["does", "did", "done", "doing"], "go": ["goes", "went", "gone", "going"],
    "get": ["gets", "got", "gotten", "getting"], "make": ["makes", "made", "making"],
    "take": ["takes", "took", "taken", "taking"], "come": ["comes", "came", "coming"],
    "see": ["sees", "saw", "seen", "seeing"], "know": ["knows", "knew", "known", "knowing"],
    "think": ["thinks", "thought", "thinking"], "say": ["says", "said", "saying"],
    "tell": ["tells", "told", "telling"], "give": ["gives", "gave", "given", "giving"],
    "find": ["finds", "found", "finding"], "feel": ["feels", "felt", "feeling"],
    "leave": ["leaves", "left", "leaving"], "keep": ["keeps", "kept", "keeping"],
    "bring": ["brings", "brought", "bringing"], "buy": ["buys", "bought", "buying"],
    "eat": ["eats", "ate", "eaten", "eating"], "sleep": ["sleeps", "slept", "sleeping"],
    "run": ["runs", "ran", "running"], "write": ["writes", "wrote", "written", "writing"],
    "speak": ["speaks", "spoke", "spoken", "speaking"], "meet": ["meets", "met", "meeting"],
    "send": ["sends", "sent", "sending"], "spend": ["spends", "spent", "spending"],
    "catch": ["catches", "caught", "catching"], "teach": ["teaches", "taught", "teaching"],
    "put": ["puts", "putting"], "set": ["sets", "setting"], "let": ["lets", "letting"],
    "hang": ["hangs", "hung", "hanging"], "hold": ["holds", "held", "holding"],
    "stand": ["stands", "stood", "standing"], "understand": ["understands", "understood", "understanding"],
    "pay": ["pays", "paid", "paying"], "lose": ["loses", "lost", "losing"], "win": ["wins", "won", "winning"],
    "begin": ["begins", "began", "begun", "beginning"], "drink": ["drinks", "drank", "drunk", "drinking"],
    "drive": ["drives", "drove", "driven", "driving"], "fall": ["falls", "fell", "fallen", "falling"],
    "forget": ["forgets", "forgot", "forgotten", "forgetting"], "grow": ["grows", "grew", "grown", "growing"],
    "hear": ["hears", "heard", "hearing"], "read": ["reads", "reading"], "ride": ["rides", "rode", "ridden"],
    "sit": ["sits", "sat", "sitting"], "wear": ["wears", "wore", "worn", "wearing"],
    "choose": ["chooses", "chose", "chosen", "choosing"], "break": ["breaks", "broke", "broken", "breaking"],
    "child": ["children"], "person": ["people"], "man": ["men"], "woman": ["women"],
}
_BASE_OF = {form: base for base, forms in IRREGULAR.items() for form in forms}
_VOWELS = "aeiou"


def inflections(word: str) -> set[str]:
    """한 단어의 흔한 변화형 (복수·3인칭·과거·진행). 완벽하지 않아도 대화 속 사용 감지에는 충분하다."""
    w = word.lower()
    base = _BASE_OF.get(w, w)
    out = {w, base, *IRREGULAR.get(base, [])}
    if not base.isalpha() or len(base) < 2:
        return out
    if base.endswith("e"):
        out |= {base + "s", base + "d", base[:-1] + "ing"}
    elif base.endswith("y") and base[-2] not in _VOWELS:
        out |= {base[:-1] + "ies", base[:-1] + "ied", base + "ing"}
    elif base.endswith(("s", "x", "z", "ch", "sh")):
        out |= {base + "es", base + "ed", base + "ing"}
    else:
        out |= {base + "s", base + "ed", base + "ing"}
        if (len(base) >= 3 and base[-1] not in _VOWELS + "wxy" and base[-2] in _VOWELS
                and base[-3] not in _VOWELS):
            out |= {base + base[-1] + "ed", base + base[-1] + "ing"}
    return out


def variants(text: str) -> list[str]:
    """표현이 문장에 나타날 수 있는 모양들 (소문자). 구는 첫 단어(대개 동사)만 바꿔 본다."""
    words = norm(text).split()
    if not words:
        return []
    if len(words) == 1:
        return sorted(inflections(words[0]))
    rest = " ".join(words[1:])
    return sorted({f"{w} {rest}" for w in inflections(words[0])})


def _pattern(text: str) -> re.Pattern | None:
    vs = variants(text)
    if not vs:
        return None
    alts = "|".join(re.escape(v).replace(r"\ ", r"\s+") for v in sorted(vs, key=len, reverse=True))
    return re.compile(rf"(?<![\w'])(?:{alts})(?![\w'])", re.IGNORECASE)


def uses(sentence: str, text: str) -> bool:
    p = _pattern(text)
    return bool(p and p.search(sentence or ""))


# ── 학습 단계 ─────────────────────────────────────────────────────

def status_of(item: dict) -> str:
    quiz = item.get("quiz_correct_count", 0)
    used = item.get("used_in_conversation_count", 0)
    if quiz >= rules.VOCAB_MASTERED_QUIZ and used >= rules.VOCAB_MASTERED_USED:
        return "mastered"
    if used >= rules.VOCAB_USED_IN_CHAT:
        return "used"
    if quiz >= rules.VOCAB_REVIEWING_QUIZ:
        return "reviewing"
    return "new"


# ── 항목 만들기·합치기 ────────────────────────────────────────────

def _new_item(text: str, now: datetime, **kw) -> dict:
    item = {
        "id": "v_" + uuid.uuid4().hex[:12],
        "text": text.strip(),
        "meaning_ko": kw.get("meaning_ko") or "",
        "part_of_speech": kw.get("part_of_speech") or "",
        "kind": kw.get("kind") if kw.get("kind") in KINDS else kind_of(text),
        "stage": kw.get("stage") if kw.get("stage") in ("colloquial", "slang", "idiom") else None,
        "source": kw.get("source") if kw.get("source") in SOURCES else "manual",
        "auto_saved": bool(kw.get("auto_saved")),
        "created_at": now.isoformat(timespec="seconds"),
        "context": kw.get("context") or {},
        "mistake_count": kw.get("mistake_count", 0),
        "error_type": kw.get("error_type") or "",
        "status": "new",
        "used_in_conversation_count": 0,
        "quiz_correct_count": 0,
        "last_reviewed": None,
    }
    if kw.get("mistake_key"):
        item["mistake_key"] = kw["mistake_key"]
    for opt in ("usage_scope", "freshness", "region"):
        if kw.get(opt):
            item[opt] = kw[opt]
    return item


def _find(items: list[dict], text: str, mistake_key: str = "") -> dict | None:
    if mistake_key:
        for it in items:
            if it.get("mistake_key") == mistake_key:
                return it
    n = norm(text)
    return next((it for it in items if norm(it["text"]) == n), None) if n else None


def add(store: Store, text: str, now: datetime, **kw) -> tuple[dict, bool]:
    """직접 추가 ('+ 단어장에 추가', '+ 이 문장도 저장'). 이미 있으면 그 항목을 돌려준다. (항목, 새로 만들었는지)"""
    text = (text or "").strip()
    if not bare(text):
        raise ValueError("저장할 표현이 비어 있어요.")
    with _lock:
        data = load(store)
        found = _find(data["items"], text)
        if found:
            for k in ("meaning_ko", "part_of_speech"):
                if kw.get(k) and not found.get(k):
                    found[k] = kw[k]
            save(store, data)
            return found, False
        item = _new_item(text, now, **kw)
        data["items"].append(item)
        save(store, data)
        return item, True


def save_corrections(store: Store, mistakes, now: datetime, *, sentence: str, corrected: str = "",
                     conversation_id: str = "", mode: str = "", topic: str = "") -> list[dict]:
    """한 턴의 실수들을 단어장에 자동 저장. 같은 실수가 또 나오면 mistake_count만 올린다.
    돌려주는 값은 알림·되돌리기용 [{id, text, created}]."""
    saved = []
    with _lock:
        data = load(store)
        for m in mistakes:
            if m.voice_sensitive:
                continue
            text = (m.expr or m.native).strip()
            if not bare(text):
                continue
            ctx = {"original": m.original, "corrected": corrected or m.native, "sentence": sentence,
                   "conversation_id": conversation_id, "mode": mode, "topic": topic}
            found = _find(data["items"], text, m.key)
            if found:
                found["mistake_count"] = found.get("mistake_count", 0) + 1
                found["context"] = ctx
                if m.error_type and not found.get("error_type"):
                    found["error_type"] = m.error_type
                if m.meaning_ko and not found.get("meaning_ko"):
                    found["meaning_ko"] = m.meaning_ko
                saved.append({"id": found["id"], "text": found["text"], "created": False})
                continue
            item = _new_item(text, now, meaning_ko=m.meaning_ko, kind=kind_of(text, m.area), stage=m.stage,
                             source=_SOURCE_OF_AREA.get(m.area, "correction"), auto_saved=True, context=ctx,
                             mistake_count=1, error_type=m.error_type, mistake_key=m.key)
            data["items"].append(item)
            saved.append({"id": item["id"], "text": item["text"], "created": True})
        if saved:
            save(store, data)
    return saved


def undo(store: Store, saved: list[dict]) -> int:
    """자동 저장 되돌리기: 새로 만든 건 지우고, 합쳐진 건 횟수만 되돌린다."""
    with _lock:
        data = load(store)
        by_id = {it["id"]: it for it in data["items"]}
        n = 0
        for s in saved or []:
            it = by_id.get(s.get("id"))
            if not it:
                continue
            if s.get("created"):
                data["items"].remove(it)
            else:
                it["mistake_count"] = max(0, it.get("mistake_count", 0) - 1)
            n += 1
        save(store, data)
        return n


def remove(store: Store, item_id: str) -> bool:
    with _lock:
        data = load(store)
        before = len(data["items"])
        data["items"] = [it for it in data["items"] if it["id"] != item_id]
        if len(data["items"]) != before:
            save(store, data)
            return True
        return False


def mark_used(store: Store, sentence: str, skip_ids=()) -> list[dict]:
    """사용자가 보낸 문장에 단어장 표현이 있으면 '대화에서 사용' 횟수를 올린다."""
    used = []
    with _lock:
        data = load(store)
        for it in data["items"]:
            if it["id"] in skip_ids or not uses(sentence, it["text"]):
                continue
            it["used_in_conversation_count"] = it.get("used_in_conversation_count", 0) + 1
            before = it.get("status")
            it["status"] = status_of(it)
            used.append({"id": it["id"], "text": it["text"], "status": it["status"],
                         "promoted": before != it["status"]})
        if used:
            save(store, data)
    return used


def is_due(item: dict, now: datetime) -> bool:
    """복습할 때가 됐는지 (rules.VOCAB_REVIEW_DAYS)."""
    days = rules.VOCAB_REVIEW_DAYS.get(status_of(item), 1)
    since = item.get("last_reviewed") or item.get("created_at") or ""
    try:
        last = datetime.fromisoformat(since)
    except ValueError:
        return True
    return now - last >= timedelta(days=days)


def record_quiz(store: Store, item_id: str, correct: bool, now: datetime) -> dict | None:
    """퀴즈 한 문제 결과. 맞히면 정답 횟수가 오르고, 맞든 틀리든 복습한 날이 바뀐다."""
    with _lock:
        data = load(store)
        it = next((x for x in data["items"] if x["id"] == item_id), None)
        if it is None:
            return None
        before = status_of(it)
        if correct:
            it["quiz_correct_count"] = it.get("quiz_correct_count", 0) + 1
        it["last_reviewed"] = now.isoformat(timespec="seconds")
        it["status"] = status_of(it)
        save(store, data)
        return {"id": it["id"], "text": it["text"], "status": it["status"], "promoted": before != it["status"]}


def terms(store: Store) -> list[dict]:
    """화면에서 점선 밑줄을 그릴 때 쓰는 목록: [{id, text, forms}] (forms = 소문자 변화형)."""
    return [{"id": it["id"], "text": it["text"], "forms": variants(it["text"])} for it in load(store)["items"]]


# ── 예전 실수 기록(memory.json) 옮기기 ───────────────────────────

def migrate_memory(store: Store, memory: dict, now: datetime) -> int:
    """memory.json의 실수 기록을 단어장 항목으로 한 번만 옮긴다. memory.json은 그대로 둔다 (분석·숨은 연습이 쓴다)."""
    with _lock:
        data = load(store)
        if data.get("migrated_memory"):
            return 0
        n = 0
        for key, m in (memory.get("mistakes") or {}).items():
            native = str(m.get("native") or "").strip()
            if not native or m.get("voice_only") or _find(data["items"], native, key):
                continue
            first = m.get("first_seen") or ""
            try:
                created = datetime.fromisoformat(first) if first else now
            except ValueError:
                created = now
            area = m.get("area", "")
            item = _new_item(native, created, kind=kind_of(native, area),
                             source=_SOURCE_OF_AREA.get(area, "correction"), auto_saved=True,
                             context={"original": m.get("original", ""), "corrected": native, "sentence": "",
                                      "conversation_id": "", "mode": "", "topic": ""},
                             mistake_count=int(m.get("count") or 1), mistake_key=key)
            data["items"].append(item)
            n += 1
        data["migrated_memory"] = True
        save(store, data)
        return n
