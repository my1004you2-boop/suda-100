"""일일 리포트 화면(시안 3-3)에 보여 줄 숫자와 AI 코멘트·내일 추천.

일일 리포트 파일(data/daily/날짜.json)은 그대로 두고, 그날의 대화 기록에서 화면용 숫자를 계산한다.
AI 코멘트·내일 추천은 처음 볼 때(또는 대화를 마칠 때) 한 번 만들어 그 파일의 "ai"에 넣어 둔다.
"""

import json
from collections import Counter
from datetime import date, datetime, timedelta

from talk.llm import LLM
from talk.models import MODES, Session
from talk.prompts import ERROR_TYPES
from talk.reports import daily_dates, load_daily
from talk.store import Store
from talk import vocab

CORRECTED_PREVIEW = 3       # '고친 문장'에서 처음에 보여 줄 개수 (나머지는 '전체 보기')
SAVED_CHIPS = 8             # '저장한 표현' 칩 최대 개수
REC_MINUTES = (3, 15)       # 내일 추천 시간 범위 (분)

AI_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "comment": {"type": "STRING"},
        "focus": {"type": "STRING"},
        "rec_mode": {"type": "STRING", "enum": list(MODES)},
        "rec_text": {"type": "STRING"},
        "rec_minutes": {"type": "INTEGER"},
    },
    "required": ["comment", "focus", "rec_mode", "rec_text", "rec_minutes"],
}

AI_PROMPT = (
    "You are a warm English-conversation coach for a Korean learner. Read today's conversation summary and write "
    "in Korean. comment: 2-3 sentences. Praise one concrete thing first, then name the main weak point, then say "
    "what to try tomorrow. Do not invent facts that are not in the data. focus: the 2-6 word Korean phrase from "
    "comment that names what to practise (it will be shown in bold), copied exactly from comment, or \"\". "
    "rec_mode: one of daily (small talk), business, verb (verb practice), pattern (sentence patterns) that best "
    "fits tomorrow's practice. rec_text: a short Korean activity title, like '과거형으로 어제 한 일 말하기'. "
    "rec_minutes: 3 to 15.\n\nData: "
)


def _load(store: Store, sid: str) -> Session | None:
    try:
        return store.load_session(sid)
    except Exception:
        return None


def _label(s: Session, mode_label) -> str:
    if s.promo:
        return "승급전"
    if s.persona:
        return s.persona.get("name") or mode_label(s.mode)
    return mode_label(s.mode)


def _day_stats(store: Store, iso: str, mode_label) -> dict | None:
    report = load_daily(store, iso)
    if not report:
        return None
    rows, errors = [], Counter()
    sentences = corrections = 0
    for ref in report["sessions"]:
        s = _load(store, ref["id"])
        if s is None:
            rows.append({"id": ref["id"], "time": "", "label": mode_label(ref["mode"]), "topic": ref["topic"],
                         "minutes": ref["seconds"] // 60, "sentences": 0, "corrections": 0, "missing": True})
            continue
        said = sum(1 for m in s.messages if m.role == "user")
        fixed = sum(1 for t in s.turns if t.correction)
        for t in s.turns:
            for m in t.mistakes:
                if m.error_type:
                    errors[m.error_type] += 1
        sentences += said
        corrections += fixed
        try:
            hhmm = datetime.fromisoformat(s.started).strftime("%H:%M")
        except ValueError:
            hhmm = ""
        topic = s.topic
        if s.persona and s.persona.get("name") and topic.startswith(s.persona["name"] + " · "):
            topic = topic[len(s.persona["name"]) + 3:]
        rows.append({"id": s.id, "time": hhmm, "label": _label(s, mode_label), "topic": topic,
                     "minutes": s.seconds // 60, "sentences": said, "corrections": fixed})
    saved = [it for it in vocab.load(store)["items"] if str(it.get("created_at", ""))[:10] == iso]
    if not sentences:
        sentences = report["user_messages"]
    return {
        "date": iso, "report": report, "sessions": rows, "errors": errors,
        "minutes": report["seconds"] // 60, "sentences": sentences, "corrections": corrections,
        "rate": round(100 * corrections / sentences) if sentences else None,
        "saved": [it["text"] for it in sorted(saved, key=lambda x: x.get("created_at", ""))],
    }


def _prev_date(store: Store, iso: str) -> str | None:
    earlier = [d for d in daily_dates(store) if d < iso]
    return earlier[0] if earlier else None


def _prev_name(iso: str, prev: str) -> str:
    if date.fromisoformat(iso) - timedelta(days=1) == date.fromisoformat(prev):
        return "어제"
    p = date.fromisoformat(prev)
    return f"{p.month}/{p.day}"


def _summary(today: dict, prev: dict | None, prev_name: str, is_today: bool) -> dict:
    lead = "오늘은" if is_today else "이날은"
    n = len(today["sessions"])
    base = [lead + " ", {"b": f"{n}번"}, " 대화하면서 ", {"b": f"{today['sentences']}문장"}, "을 말했어요."]
    tone = None
    if prev and today["rate"] is not None and prev["rate"] is not None:
        if today["rate"] < prev["rate"]:
            base += [f" {prev_name}보다 ", {"good": "교정받은 비율이 줄었어요."}]
            tone = "good"
        elif today["rate"] > prev["rate"]:
            base += [f" {prev_name}보다 교정이 조금 늘었어요. 새 표현을 많이 시도했다는 뜻이기도 해요."]
        else:
            base += [f" 교정받은 비율은 {prev_name}와 같아요."]
    return {"parts": base, "tone": tone}


def _error_rows(today: Counter, prev: Counter | None, prev_name: str) -> tuple[list[dict], str]:
    keys = sorted(set(today), key=lambda k: (-today[k], k))
    top = max(today.values()) if today else 0
    rows = []
    for k in keys:
        row = {"type": k, "label": ERROR_TYPES.get(k, ERROR_TYPES["other"]), "count": today[k],
               "pct": round(100 * today[k] / top) if top else 0, "trend": None, "trend_text": ""}
        if prev is not None:
            before = prev.get(k, 0)
            if before == 0:
                row["trend"], row["trend_text"] = "new", "새로 나옴"
            elif today[k] < before:
                row["trend"], row["trend_text"] = "down", f"{prev_name} {before}"
            elif today[k] > before:
                row["trend"], row["trend_text"] = "up", f"{prev_name} {before}"
            else:
                row["trend"], row["trend_text"] = "same", f"{prev_name}와 같음"
        rows.append(row)
    note = ""
    if prev:
        drops = [(prev[k] - today.get(k, 0), k) for k in prev if today.get(k, 0) < prev[k]]
        if drops:
            _, k = max(drops)
            note = (f"{ERROR_TYPES.get(k, '기타')} 실수가 {prev_name} {prev[k]}회에서 "
                    f"{today.get(k, 0)}회로 줄었어요")
    return rows, note


def _ai_input(stats: dict) -> dict:
    report = stats["report"]
    return {
        "sessions": [{k: r[k] for k in ("label", "topic", "minutes", "sentences", "corrections")}
                     for r in stats["sessions"]],
        "error_types": {ERROR_TYPES.get(k, k): v for k, v in stats["errors"].items()},
        "corrected": [{"original": x["original"], "native": x["native"]} for x in report["learned"][:10]],
        "repeated_mistakes": [x.get("native", "") for x in report["repeated"][:5]],
        "now_correct": [x.get("native", "") for x in report["now_correct"][:5]],
        "saved_expressions": stats["saved"][:10],
    }


def _clean_ai(raw: dict, n_sessions: int) -> dict | None:
    comment = str(raw.get("comment") or "").strip()
    rec_text = str(raw.get("rec_text") or "").strip()
    if not comment or not rec_text:
        return None
    mode = raw.get("rec_mode") if raw.get("rec_mode") in MODES else "daily"
    try:
        minutes = int(raw.get("rec_minutes") or 5)
    except (TypeError, ValueError):
        minutes = 5
    focus = str(raw.get("focus") or "").strip()
    return {"comment": comment, "focus": focus if focus and focus in comment else "",
            "rec_mode": mode, "rec_text": rec_text, "rec_minutes": max(REC_MINUTES[0], min(REC_MINUTES[1], minutes)),
            "sessions": n_sessions}


def cached_ai(store: Store, iso: str) -> dict | None:
    """만들어 둔 AI 코멘트. 그 뒤로 대화가 더 생겼으면 None (다시 만든다)."""
    report = load_daily(store, iso)
    if not report:
        return None
    ai = report.get("ai")
    return ai if ai and ai.get("sessions") == len(report["sessions"]) else None


def make_ai(llm: LLM, store: Store, iso: str, mode_label) -> dict | None:
    """AI 코멘트·내일 추천을 만들어 일일 리포트 파일에 넣는다. 실패하면 예외."""
    ready = cached_ai(store, iso)
    if ready:
        return ready
    stats = _day_stats(store, iso, mode_label)
    if not stats or not stats["sessions"]:
        return None
    raw = llm.generate_json(AI_PROMPT + json.dumps(_ai_input(stats), ensure_ascii=False), [], AI_SCHEMA)
    ai = _clean_ai(raw or {}, len(stats["report"]["sessions"]))
    if ai is None:
        raise ValueError("AI 코멘트가 비어 있어요")
    report = load_daily(store, iso) or stats["report"]
    report["ai"] = ai
    store.save_json(f"daily/{iso}.json", report)
    return ai


def latest_tip(store: Store, today: date) -> dict | None:
    """오늘 홈에 보여 줄 '오늘의 추천': 오늘 이전 가장 최근 리포트의 내일 추천."""
    for iso in daily_dates(store):
        if iso >= today.isoformat():
            continue
        ai = (load_daily(store, iso) or {}).get("ai")
        if not ai:
            return None
        return {"mode": ai["rec_mode"], "text": ai["rec_text"], "minutes": ai["rec_minutes"],
                "from": "어제 리포트" if date.fromisoformat(iso) == today - timedelta(days=1)
                else f"{date.fromisoformat(iso).month}/{date.fromisoformat(iso).day} 리포트"}
    return None


def view(store: Store, iso: str, today: date, mode_label) -> dict | None:
    stats = _day_stats(store, iso, mode_label)
    if not stats:
        return None
    report = stats["report"]
    prev_iso = _prev_date(store, iso)
    prev = _day_stats(store, prev_iso, mode_label) if prev_iso else None
    prev_name = _prev_name(iso, prev_iso) if prev_iso else ""
    errors, note = _error_rows(stats["errors"], prev["errors"] if prev else None, prev_name)
    dates = daily_dates(store)
    newer = [d for d in dates if d > iso]
    kpis = {
        "minutes": {"value": stats["minutes"], "prev": prev["minutes"] if prev else None},
        "sentences": {"value": stats["sentences"], "prev": prev["sentences"] if prev else None},
        "rate": {"value": stats["rate"], "prev": prev["rate"] if prev else None},
        "saved": {"value": len(stats["saved"])},
    }
    return {
        "date": iso,
        "is_today": iso == today.isoformat(),
        "prev_date": prev_iso,
        "next_date": newer[-1] if newer else None,
        "prev_name": prev_name,
        "summary": _summary(stats, prev, prev_name, iso == today.isoformat()),
        "kpis": kpis,
        "sessions": stats["sessions"],
        "errors": errors,
        "error_note": note,
        "corrected": report["learned"],
        "corrected_preview": CORRECTED_PREVIEW,
        "saved": stats["saved"][:SAVED_CHIPS],
        "saved_more": max(0, len(stats["saved"]) - SAVED_CHIPS),
        "repeated": report["repeated"],
        "now_correct": report["now_correct"],
        "ai": cached_ai(store, iso),
    }
