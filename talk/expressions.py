"""표현 단계(구어체 → 슬랭 → 관용구)와 기본 표현 목록.

'오늘의 표현'에 쓰고, Phase 5~6에서 승급전 표현 목록으로도 쓴다.
슬랭은 신선도(freshness)·지역(region)·사용 범위(usage_scope)를 함께 적는다.
usage_scope = {friend, work, formal} 각각 ok | caution | avoid
"""

import threading
from datetime import date

from talk.llm import LLM, LLMError
from talk.store import Store

DAILY_FILE = "today_expression.json"
DAILY_RECENT = 30   # 최근에 나온 표현은 다시 고르지 않게 이만큼 기억한다
_lock = threading.Lock()

_SCOPE = {"type": "STRING", "enum": list(("ok", "caution", "avoid"))}
DAILY_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "text": {"type": "STRING"}, "meaning_ko": {"type": "STRING"},
        "stage": {"type": "STRING", "enum": ["colloquial", "slang", "idiom"]},
        "pos": {"type": "STRING"}, "example": {"type": "STRING"}, "example_ko": {"type": "STRING"},
        "usage_scope": {"type": "OBJECT", "properties": {"friend": _SCOPE, "work": _SCOPE, "formal": _SCOPE},
                        "required": ["friend", "work", "formal"]},
        "freshness": {"type": "STRING"}, "region": {"type": "STRING"},
    },
    "required": ["text", "meaning_ko", "stage", "pos", "example", "example_ko", "usage_scope", "freshness", "region"],
}
DAILY_PROMPT = (
    "Pick ONE useful English expression of the day for a Korean adult learning conversational English. "
    "Their current expression stage is {stage} ({stage_ko}); usually pick from this stage, sometimes (about one "
    "day in four) from the next stage ({next_ko}) as a preview. Prefer expressions native speakers really use "
    "today. Do not repeat any of these recent ones: {recent}. Return JSON: text, meaning_ko (short Korean "
    "meaning), stage (colloquial, slang or idiom), pos (short Korean part of speech, e.g. 구동사, 형용사, 감탄, 숙어), "
    "example (natural English sentence), example_ko (natural Korean translation), usage_scope (ok, caution or "
    "avoid with friends, at work/in emails, in formal documents), freshness (Korean, e.g. 요즘도 자주 써요, "
    "조금 옛날 느낌이에요), region (Korean: 미국, 영국 or 공통)."
)

STAGES = ("colloquial", "slang", "idiom")
STAGE_KO = {"colloquial": "구어체", "slang": "슬랭", "idiom": "관용구"}
STAGE_NUM = {"colloquial": 1, "slang": 2, "idiom": 3}
# 단계마다 목표: 구어체는 직접 써 보기, 슬랭은 알아듣기 먼저(친구끼리만), 관용구는 상황에 맞게 쓰기
STAGE_GOAL = {"colloquial": "직접 써 보기", "slang": "알아듣기 먼저", "idiom": "상황에 맞게 쓰기"}
SCOPE_KO = {"friend": "친구", "work": "회사·메일", "formal": "격식 문서"}
SCOPE_MARKS = ("ok", "caution", "avoid")


def _e(text, meaning_ko, stage, pos, example, example_ko, friend="ok", work="ok", formal="caution",
       freshness="", region="공통"):
    return {"text": text, "meaning_ko": meaning_ko, "stage": stage, "pos": pos, "example": example,
            "example_ko": example_ko, "usage_scope": {"friend": friend, "work": work, "formal": formal},
            "freshness": freshness, "region": region}


EXPRESSIONS = [
    # 구어체: 대화에서 직접 써 볼 표현
    _e("make plans", "약속을 잡다, 계획을 세우다", "colloquial", "구문", "Let's make plans for Saturday.",
       "토요일에 뭐 할지 정하자."),
    _e("wiped out", "완전히 지친", "colloquial", "형용사구", "I'm so wiped out today.", "오늘 완전 녹초야.",
       work="caution", formal="avoid"),
    _e("figure out", "알아내다, 해결하다", "colloquial", "구동사", "I'll figure it out.", "내가 알아낼게."),
    _e("check in on", "(잘 지내는지) 살피다", "colloquial", "구동사", "Just checking in on you.", "잘 지내나 해서 연락했어."),
    _e("get back to", "나중에 답을 주다", "colloquial", "구동사", "I'll get back to you tomorrow.",
       "내일 다시 연락드릴게요."),
    _e("catch up", "밀린 이야기를 나누다", "colloquial", "구동사", "Let's catch up over coffee.", "커피 마시면서 근황 얘기하자."),
    _e("no worries", "괜찮아, 걱정 마", "colloquial", "감탄", "No worries, take your time.", "괜찮아, 천천히 해.",
       formal="avoid"),
    _e("sounds good", "좋아, 그러자", "colloquial", "감탄", "Friday at seven? Sounds good.", "금요일 7시? 좋아.",
       formal="avoid"),
    # 슬랭: 알아듣기 먼저, 친구끼리만
    _e("lowkey", "은근히, 살짝", "slang", "부사", "I lowkey want to go.", "나 은근 가고 싶어.",
       work="avoid", formal="avoid", freshness="요즘도 자주 써요", region="미국"),
    _e("I'm dead", "(너무 웃겨서) 죽겠다", "slang", "감탄", "That video? I'm dead.", "그 영상? 웃겨 죽겠어.",
       work="avoid", formal="avoid", freshness="요즘도 자주 써요", region="미국"),
    _e("no cap", "진짜로, 거짓말 아니고", "slang", "감탄", "This is the best pizza, no cap.", "이거 진짜 최고의 피자야.",
       work="avoid", formal="avoid", freshness="젊은 층에서 많이 써요", region="미국"),
    _e("bummed", "실망한, 아쉬운", "slang", "형용사", "I'm bummed I missed it.", "그거 놓쳐서 아쉬워.",
       work="caution", formal="avoid", freshness="오래 써 온 표현이에요", region="미국"),
    _e("hang out", "같이 놀다, 어울리다", "slang", "구동사", "Want to hang out this weekend?", "이번 주말에 놀래?",
       work="caution", formal="avoid", freshness="오래 써 온 표현이에요"),
    _e("for real", "진짜로? / 정말로", "slang", "감탄", "Wait, for real?", "잠깐, 진짜?",
       work="caution", formal="avoid", freshness="요즘도 자주 써요"),
    # 관용구: 상황에 맞게
    _e("running on fumes", "기력이 바닥난 채로 버티다", "idiom", "숙어", "I've been running on fumes all week.",
       "일주일 내내 겨우 버티고 있어.", formal="avoid"),
    _e("the ball is in your court", "이제 당신이 결정할 차례예요", "idiom", "숙어",
       "I sent the offer, so the ball is in your court.", "제안은 보냈으니 이제 결정은 당신 몫이에요."),
    _e("hit the nail on the head", "정확히 짚다", "idiom", "숙어", "You hit the nail on the head.", "정확히 짚었네."),
    _e("a piece of cake", "식은 죽 먹기", "idiom", "숙어", "The test was a piece of cake.", "시험 식은 죽 먹기였어.",
       formal="avoid"),
    _e("on the same page", "같은 생각인, 이해가 같은", "idiom", "숙어", "Let's make sure we're on the same page.",
       "서로 이해한 게 같은지 확인하죠."),
    _e("call it a day", "오늘은 여기까지 하다", "idiom", "숙어", "Let's call it a day.", "오늘은 여기까지 하자."),
]


def _clean_daily(raw: dict, stage: str) -> dict | None:
    text = " ".join(str(raw.get("text") or "").split())
    if not text or not str(raw.get("meaning_ko") or "").strip():
        return None
    scope = raw.get("usage_scope") if isinstance(raw.get("usage_scope"), dict) else {}
    return {"text": text, "meaning_ko": str(raw["meaning_ko"]).strip(),
            "stage": raw.get("stage") if raw.get("stage") in STAGES else stage,
            "pos": str(raw.get("pos") or ""), "example": str(raw.get("example") or ""),
            "example_ko": str(raw.get("example_ko") or ""),
            "usage_scope": {k: scope.get(k) if scope.get(k) in SCOPE_MARKS else "ok" for k in ("friend", "work", "formal")},
            "freshness": str(raw.get("freshness") or ""), "region": str(raw.get("region") or "공통")}


def daily_expression(store: Store, llm: LLM | None, day: date, stage: str) -> dict:
    """하루 한 번 Gemini가 지금 단계에 맞춰 고른 '오늘의 표현'. 같은 날엔 저장해 둔 것을 쓴다.
    키가 없거나 실패하면 기본 목록에서 고른다 (그날 저장하지 않아서 다음에 다시 시도한다)."""
    with _lock:
        saved = store.load_json(DAILY_FILE, None)
        saved = saved if isinstance(saved, dict) else {}
        if saved.get("date") == day.isoformat() and saved.get("stage") == stage and isinstance(saved.get("expr"), dict):
            return {**saved["expr"], "source": "ai"}
        if llm is None:
            return {**today_expression(day, stage), "source": "list"}
        recent = [t for t in saved.get("recent", []) if isinstance(t, str)]
        nxt = STAGES[min(STAGES.index(stage) + 1, len(STAGES) - 1)] if stage in STAGES else "slang"
        prompt = DAILY_PROMPT.format(stage=stage, stage_ko=STAGE_KO.get(stage, ""), next_ko=STAGE_KO[nxt],
                                     recent=", ".join(recent) or "(none)")
        try:
            expr = _clean_daily(llm.generate_json(prompt, [("user", f"Today is {day.isoformat()}.")], DAILY_SCHEMA),
                                stage)
        except LLMError:
            expr = None
        if expr is None:
            return {**today_expression(day, stage), "source": "list"}
        store.save_json(DAILY_FILE, {"date": day.isoformat(), "stage": stage, "expr": expr,
                                     "recent": ([expr["text"]] + [t for t in recent if t != expr["text"]])[:DAILY_RECENT]})
        return {**expr, "source": "ai"}


def peek_expression(store: Store, day: date, stage: str) -> dict:
    """AI를 부르지 않고 지금 '오늘의 표현'(저장된 게 있으면 그것, 없으면 기본 목록). 퀘스트 확인용."""
    saved = store.load_json(DAILY_FILE, None)
    if isinstance(saved, dict) and saved.get("date") == day.isoformat() and saved.get("stage") == stage \
            and isinstance(saved.get("expr"), dict):
        return saved["expr"]
    return today_expression(day, stage)


def today_expression(day: date, stage: str | None = None) -> dict:
    """날마다 바뀌는 '오늘의 표현'. 지금 단계와 그다음 단계에서 고른다 (단계로 막지 않고 비중만)."""
    pool = EXPRESSIONS
    if stage in STAGES:
        nxt = STAGES[min(STAGES.index(stage) + 1, len(STAGES) - 1)]
        pool = [e for e in EXPRESSIONS if e["stage"] in (stage, nxt)] or EXPRESSIONS
    return pool[day.toordinal() % len(pool)]


def find(text: str) -> dict | None:
    t = " ".join((text or "").lower().split())
    return next((e for e in EXPRESSIONS if e["text"].lower() == t), None)
