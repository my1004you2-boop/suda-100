"""조정할 수 있는 학습 규칙 값. 숫자를 바꾸고 싶으면 이 파일만 고치면 된다."""

# ── 단어장: 학습 단계 ─────────────────────────────────────────────
# new(새 표현) → reviewing(복습 중) → used(대화에서 사용) → mastered(익힘)
VOCAB_REVIEWING_QUIZ = 1       # 퀴즈를 이만큼 맞히면 '복습 중'
VOCAB_USED_IN_CHAT = 1         # 대화에서 이만큼 쓰면 '사용함'
VOCAB_MASTERED_QUIZ = 3        # '익힘' = 퀴즈 3번 정답 +
VOCAB_MASTERED_USED = 1        #          대화에서 1번 사용

# 복습할 때가 된 날짜: 마지막 복습(없으면 저장한 날)부터 단계별로 며칠 지났는지
VOCAB_REVIEW_DAYS = {"new": 1, "reviewing": 3, "used": 7, "mastered": 21}
VOCAB_FREQUENT_MISTAKE = 2     # 이만큼 틀리면 '자주 틀림'

# ── 퀴즈 ────────────────────────────────────────────────────────
QUIZ_SIZE = 10                 # 한 번에 내는 문제 수 (단어장이 적으면 그만큼)
QUIZ_MIN_ITEMS = 2             # 퀴즈를 낼 수 있는 최소 표현 수

# ── 표현 단계 ───────────────────────────────────────────────────
# 지금 단계(구어체 → 슬랭 → 관용구). Phase 5에서 단(랭크)으로 계산하도록 바뀐다.
DEFAULT_STAGE = "colloquial"

# 자동 저장 알림을 몇 초 보여 줄지 (되돌리기 버튼이 이 시간 동안 남는다)
AUTOSAVE_TOAST_SECONDS = 8

# ── 미니 사전 ───────────────────────────────────────────────────
DICT_TIMEOUT_SECONDS = 6       # Free Dictionary API 응답 대기
DICT_CACHE_MAX = 2000          # 캐시에 남길 최대 항목 수 (오래된 것부터 지운다)
DICT_RECENT_MAX = 8            # 사전 '최근 검색' 개수
