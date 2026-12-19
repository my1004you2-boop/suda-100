"""조정할 수 있는 학습 규칙 값. 숫자를 바꾸고 싶으면 이 파일만 고치면 된다."""

# ── 단어장: 학습 단계 ─────────────────────────────────────────────
# new(새로) → reviewing(복습 중) → used(실전 사용) → mastered(외움)
VOCAB_REVIEWING_QUIZ = 1       # 퀴즈를 이만큼 맞히면 '복습 중'
VOCAB_USED_IN_CHAT = 1         # 대화에서 이만큼 쓰면 '실전 사용'
VOCAB_MASTERED_QUIZ = 3        # '외움' = 퀴즈 3번 정답 +
VOCAB_MASTERED_USED = 1        #          대화에서 1번 사용

# 복습할 때가 된 날짜: 마지막 복습(없으면 저장한 날)부터 단계별로 며칠 지났는지
VOCAB_REVIEW_DAYS = {"new": 1, "reviewing": 3, "used": 7, "mastered": 21}
VOCAB_FREQUENT_MISTAKE = 2     # 이만큼 틀리면 '자주 틀림'

# ── 퀴즈 ────────────────────────────────────────────────────────
QUIZ_SIZE = 10                 # 한 번에 내는 문제 수 (단어장이 적으면 그만큼)
QUIZ_MIN_ITEMS = 2             # 퀴즈를 낼 수 있는 최소 표현 수

# ── 수다 랭크 (단·티어) ─────────────────────────────────────────
RANK_MAX = 100
TIER_SIZE = 10                 # 10단마다 티어 하나, 티어의 마지막 단(10, 20 …)에서 승급전
TIERS = [("iron", "아이언"), ("bronze", "브론즈"), ("silver", "실버"), ("gold", "골드"),
         ("platinum", "플래티넘"), ("emerald", "에메랄드"), ("diamond", "다이아몬드"), ("master", "마스터"),
         ("grandmaster", "그랜드마스터"), ("challenger", "챌린저")]

# 퀘스트: 하루 3개를 모두 끝내면 1단 오른다 (하루 한 번)
QUEST_QUIZ_COUNT = 5           # '일일 퀴즈' 퀘스트: 이만큼 풀기
# 승급전: 하루 3번, 그날 퀘스트를 다 끝내면 +1번. 떨어져도 단은 그대로
PROMO_TRIES_PER_DAY = 3
PROMO_BONUS_FOR_QUESTS = 1
# 승급전 통과 조건 (Phase 6에서 판정에 쓴다)
PROMO_MIN_MINUTES = 5          # 이만큼 대화 이어 가기
PROMO_MAX_CORRECTIONS = 3      # 교정 이만큼 이하
PROMO_TIER_EXPRESSIONS = 2     # 이번 티어 표현 이만큼 쓰기
PROMO_MAX_MINUTES = 10         # 이 시간 안에 조건을 못 채우면 이번 도전은 실패
PROMO_EXPRESSION_CHOICES = 3   # 이번 티어 표현 후보 수 (이 중 PROMO_TIER_EXPRESSIONS개를 쓰면 통과)
# 승급전 미션: 지금 티어(아이언=0 …)에서 다음 티어로 갈 때의 상황. role_en은 AI가 맡는 역할
PROMO_MISSIONS = [
    {"title": "해외 카페에서 처음 만난 사람과 5분 수다", "role_ko": "손님",
     "role_en": "a friendly stranger who just sat next to the user in a cafe abroad; you are a traveler too"},
    {"title": "여행지 숙소에서 문제를 해결하기", "role_ko": "직원",
     "role_en": "a hotel front desk clerk; the user's room has a problem they need solved"},
    {"title": "새 동료와 점심 먹으며 스몰토크", "role_ko": "동료",
     "role_en": "a new coworker having lunch with the user for the first time"},
    {"title": "친구에게 주말 계획을 제안하고 설득하기", "role_ko": "친구",
     "role_en": "the user's friend who is not sure about the weekend plan and needs convincing"},
    {"title": "단톡방에서 오간 이야기를 말로 풀어 보기", "role_ko": "친구",
     "role_en": "a friend who missed the group chat and asks the user what happened"},
    {"title": "좋아하는 영상을 친구에게 추천하기", "role_ko": "친구",
     "role_en": "a friend looking for something to watch, curious but a little picky"},
    {"title": "회의에서 내 의견을 말하고 반대 의견에 답하기", "role_ko": "팀장",
     "role_en": "a team lead in a meeting who politely pushes back on the user's idea"},
    {"title": "드라마 속 장면처럼 감정을 담아 대화하기", "role_ko": "상대 배우",
     "role_en": "a character in a TV drama scene with the user; a misunderstanding needs to be cleared up"},
    {"title": "처음 만난 사람과 깊은 이야기 나누기", "role_ko": "새 친구",
     "role_en": "someone the user just met at a party who likes to talk about life, work and dreams"},
]

# 단 하락: 다이아몬드(61단)부터. 퀘스트를 7일 동안 안 하면 8일째부터 3일마다 1단씩,
# 티어의 첫 단 아래로는 안 내려간다. 하락 2일 전에 알리고, 한 달에 7일은 휴식권으로 멈출 수 있다.
DECAY_FROM_RANK = 61
DECAY_AFTER_DAYS = 7
DECAY_EVERY_DAYS = 3
DECAY_WARN_DAYS = 2
REST_DAYS_PER_MONTH = 7

# ── 표현 단계 ───────────────────────────────────────────────────
# 티어에 따라 단계가 정해진다: 아이언~실버 = 구어체, 골드~에메랄드 = 슬랭, 다이아몬드~챌린저 = 관용구
STAGE_BY_TIER = ["colloquial"] * 3 + ["slang"] * 3 + ["idiom"] * 4
# 단계마다 AI 대화·추천 표현의 비중(%). 잠그지 않고 비중만 바꾼다
STAGE_MIX = {
    "colloquial": {"colloquial": 85, "slang": 15},
    "slang": {"colloquial": 50, "slang": 50},
    "idiom": {"colloquial": 20, "slang": 30, "idiom": 50},
}
STAGE_TOPICS = {"colloquial": ["일상", "카페", "여행"], "slang": ["친구 단톡", "SNS 댓글", "유튜브"],
                "idiom": ["회의", "드라마 장면", "스몰토크"]}
STAGE_GOAL_DESC = {"colloquial": "실전 사용 횟수로 체크 · 실버부터 슬랭 맛보기",
                   "slang": "친구 모드·커스텀 대화에서만 써 보기 권장",
                   "idiom": "뜻 이해 → 회의·스몰토크에서 써 보기"}
STAGE_EXAMPLE = {"colloquial": "I'm so wiped out.", "slang": "I'm dead.", "idiom": "I'm running on fumes."}
DEFAULT_STAGE = "colloquial"   # 랭크 정보가 없을 때

# 대화 수준(1~10)은 단에서 계산한다: 1단 = 1.0, 100단 = 10.0
LEVEL_MIN = 1.0
LEVEL_MAX = 10.0

# 자동 저장 알림을 몇 초 보여 줄지 (되돌리기 버튼이 이 시간 동안 남는다)
AUTOSAVE_TOAST_SECONDS = 8

# ── 미니 사전 ───────────────────────────────────────────────────
DICT_TIMEOUT_SECONDS = 6       # Free Dictionary API 응답 대기
DICT_CACHE_MAX = 2000          # 캐시에 남길 최대 항목 수 (오래된 것부터 지운다)
DICT_RECENT_MAX = 8            # 사전 '최근 검색' 개수

# ── 대화 이어서 하기 ─────────────────────────────────────────────
RESUME_MAX_DAYS = 7            # 끝내지 않고 앱을 끈 대화를 이만큼 지난 날까지 '이어서 하기'로 물어본다
RESUME_PRIOR_MAX = 40          # 다른 날 대화를 이어 갈 때 AI에게 다시 보여 줄 지난 말 수 (최근 것부터)
