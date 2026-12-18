"""조정할 수 있는 학습 규칙 값. 숫자를 바꾸고 싶으면 이 파일만 고치면 된다."""

# ── 단어장: 학습 단계 ─────────────────────────────────────────────
# new(새 표현) → reviewing(복습 중) → used(대화에서 사용) → mastered(익힘)
VOCAB_REVIEWING_QUIZ = 1       # 퀴즈를 이만큼 맞히면 '복습 중'
VOCAB_USED_IN_CHAT = 1         # 대화에서 이만큼 쓰면 '사용함'
VOCAB_MASTERED_QUIZ = 3        # '익힘' = 퀴즈 3번 정답 +
VOCAB_MASTERED_USED = 1        #          대화에서 1번 사용

# 자동 저장 알림을 몇 초 보여 줄지 (되돌리기 버튼이 이 시간 동안 남는다)
AUTOSAVE_TOAST_SECONDS = 8

# ── 미니 사전 ───────────────────────────────────────────────────
DICT_TIMEOUT_SECONDS = 6       # Free Dictionary API 응답 대기
DICT_CACHE_MAX = 2000          # 캐시에 남길 최대 항목 수 (오래된 것부터 지운다)
