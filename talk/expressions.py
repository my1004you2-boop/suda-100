"""표현 단계(구어체 → 슬랭 → 관용구)와 기본 표현 목록.

'오늘의 표현'에 쓰고, Phase 5~6에서 승급전 표현 목록으로도 쓴다.
슬랭은 신선도(freshness)·지역(region)·사용 범위(usage_scope)를 함께 적는다.
usage_scope = {friend, work, formal} 각각 ok | caution | avoid
"""

from datetime import date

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
