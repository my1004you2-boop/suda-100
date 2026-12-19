"""웹 화면(JS)이 부르는 함수들. pywebview가 메서드마다 따로 스레드를 띄워 부르므로 느린 일(AI, 음성)도 여기서 기다린다.

이름이 _로 시작하는 속성은 JS에 보이지 않는다. 돌려주는 값은 모두 JSON으로 바꿀 수 있어야 한다.
"""

import json
import random
import threading
import traceback
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta

from talk import daily_view, expressions, personas, promo, quiz, rank, rules, vocab
from talk.config import APP_NAME, THEMES, save_settings
from talk.conversation import Conversation
from talk.dictionary import Dictionary
from talk.llm import LLMError, list_models
from talk.memory import load_memory
from talk.planner import get_plan
from talk.profile import (GOAL_CHOICES, LEVELS, Profile, apply_preset, delete_preset, load_profile, rename_preset,
                          save_preset, save_profile)
from talk.prompts import ERROR_TYPES
from talk.reports import (current_level, daily_dates, finalize_session, format_score, goal_progress, load_daily,
                          week_label, weekly_ids)
from talk.services import LLMCache, Services
from talk.speech import MAX_SPEED, MIN_SPEED, speed_value
from talk.startup import run_startup

MODE_LABELS = {"daily": "일상 대화", "business": "비즈니스", "verb": "동사 강화", "pattern": "구문 강화"}
MODE_DESC = {"daily": "자유 주제 스몰톡", "business": "회의·메일·면접 표현", "verb": "동사 활용 집중 연습",
             "pattern": "자주 쓰는 문장 패턴"}
CUSTOM_LABEL = "커스텀"
DEFAULT_MODE = "daily"   # 모드를 고르지 않고 바로 입력하면 이 모드로 시작한다
WEEKDAYS = "월화수목금토일"
LONG_ABSENCE_DAYS = 3

VOICES = {
    "미국 영어 · 여성 (Ava)": "en-US-AvaMultilingualNeural",
    "미국 영어 · 남성 (Andrew)": "en-US-AndrewMultilingualNeural",
    "미국 영어 · 여성 (Emma)": "en-US-EmmaMultilingualNeural",
    "미국 영어 · 남성 (Brian)": "en-US-BrianMultilingualNeural",
    "영국 영어 · 여성 (Sonia)": "en-GB-SoniaNeural",
    "영국 영어 · 남성 (Ryan)": "en-GB-RyanNeural",
}
ACCENT_VOICES = {"us": "en-US-AvaMultilingualNeural", "gb": "en-GB-SoniaNeural"}
ACCENT_PREFIX = {"us": "en-US", "gb": "en-GB"}
GOAL_OPTIONS = [10, 20, 30, 60]
DEFAULT_MODEL = "gemini-3.5-flash-lite"
KEY_HELP_URL = "https://aistudio.google.com/apikey"
SCORED = [("sincerity", "성실도"), ("willpower", "의지력"), ("speaking", "회화력"), ("understanding", "교정 이해력"),
          ("leadership", "대화 주도력")]
NO_TARGETS = "이번 주는 연습 대상이 없었어요"

SPEAK_FAIL = "음성을 재생하지 못했어요. 인터넷 연결을 확인해 주세요."
MIC_FAIL = "마이크를 열지 못했어요. 설정에서 마이크를 확인해 주세요."
STT_FAIL = "음성을 글자로 바꾸지 못했어요."
STT_EMPTY = "잘 못 알아들었어요. 다시 말해 주세요."
OTHER_FAIL = "잠시 후 다시 시도해 주세요."
NO_KEY = "Gemini API 키를 먼저 넣어 주세요"
QUOTES = [
    "The limits of my language mean the limits of my world.",
    "One language sets you in a corridor for life. Two languages open every door along the way.",
    "Practice makes progress, not perfect.",
    "You don't have to be great to start, but you have to start to be great.",
    "A different language is a different vision of life.",
    "Small steps every day add up to big results.",
    "Mistakes are proof that you are trying.",
]
BAR_COUNT = 12   # 홈 단 막대 수: 지금 티어 10단 + 다음 티어 2단
REVIEW_SHOW = 2


def date_title(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month}월 {d.day}일 ({WEEKDAYS[d.weekday()]})"


def short_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month}월 {d.day}일"


def mode_label(mode: str) -> str:
    return CUSTOM_LABEL if mode == "custom" else MODE_LABELS.get(mode, mode)


def _autosaved(turn) -> bool:
    """이 턴의 교정이 단어장에 자동 저장되는 경우인지 (vocab.save_corrections와 같은 기준)."""
    return any(not m.voice_sensitive and (m.expr or m.native).strip() for m in turn.mistakes)


def _messages(session) -> list[dict]:
    """메시지 목록. 내 말풍선에는 교정이 단어장에 저장됐는지(autosaved)를 붙인다."""
    out, k = [], 0
    for m in session.messages:
        d = m.to_dict()
        if m.role == "user":
            turn = session.turns[k] if k < len(session.turns) else None
            d["autosaved"] = bool(turn and m.correction and _autosaved(turn))
            k += 1
        out.append(d)
    return out


def _error(exc: Exception) -> str:
    return exc.message_ko if isinstance(exc, LLMError) else OTHER_FAIL


class Api:
    auto_daily_ai = True   # 대화를 마치면 AI 코멘트를 뒤에서 미리 만든다 (테스트는 끈다)

    def __init__(self, services: Services, today=date.today, now=datetime.now, model_lister=list_models):
        self._services = services
        self._model_lister = model_lister
        self._models: list[str] = []   # 연결 테스트로 받은 모델 목록
        self._today = today
        self._now = now
        self._llm = LLMCache(services)
        self._conv: Conversation | None = None
        self._picked: tuple[str, str] | None = None   # (날짜, 모드): 사용자가 고른 모드는 그날만 유지
        self._banner: str | None = None
        self._window = None
        self._recorder = None
        self._transcriber = None
        self._has_mic = False
        self._recording = False
        self._lock = threading.Lock()
        self._dict = Dictionary(services.store)
        self._goal_checked: str | None = None
        self._promo: dict | None = None          # 진행 중인 승급전 (self._conv와 함께)
        self._promo_pending: dict | None = None  # 준비 화면에서 보여 준 표현 후보 (시작할 때 그대로 쓴다)
        self._promo_result: dict | None = None   # 마지막 승급전 결과 (결과 화면용)
        self._just_saved: str | None = None       # 방금 저장한 커스텀 페르소나 (목록에 '방금 저장')
        self._first_boot = True                   # 앱을 켠 뒤 첫 화면에만 오프닝을 보여 준다 (새로 고침 제외)
        self._dropping: set[str] = set()          # '새로 시작'으로 마무리 중인 남은 대화
        self._background = lambda job: threading.Thread(target=job, daemon=True).start()   # 테스트에선 바로 실행

    # ----- 준비 -----
    def _setup_speech(self) -> None:
        from talk.speech import Recorder, Transcriber, list_input_devices

        self._has_mic = bool(list_input_devices())
        self._recorder = Recorder(self._services.settings.mic_device)
        self._transcriber = Transcriber(self._services.settings.whisper_model)
        if self._has_mic:
            threading.Thread(target=self._load_transcriber, daemon=True).start()  # 첫 실행엔 모델을 내려받는다

    def _load_transcriber(self) -> None:
        try:
            self._transcriber.load()
        except Exception:
            traceback.print_exc()

    def _emit(self, event: dict) -> None:
        """Python에서 생긴 일을 화면에 알린다(창이 있을 때만)."""
        if self._window is None:
            return
        try:
            self._window.evaluate_js(
                f"window.dispatchEvent(new CustomEvent('suda', {{detail: {json.dumps(event, ensure_ascii=False)}}}))")
        except Exception:
            traceback.print_exc()

    def _startup_jobs(self) -> None:
        """마무리 안 된 대화를 정리하고, 지난주 평가서를 쓴다."""
        s = self._services
        if not s.run_startup or not s.settings.api_key:
            return
        active = self._conv.session.id if self._conv else None
        pending = self._pending_session()
        try:
            built = run_startup(self._llm.get(), s.store, s.settings, active, self._today(),
                                keep_id=pending.id if pending else None)
        except Exception:
            traceback.print_exc()
            return
        if built:
            self._banner = "지난주 평가서가 도착했어요"
        self._emit({"type": "startup_done", "weekly": bool(built)})

    # ----- 공통 -----
    def boot(self) -> dict:
        s = self._services.settings
        try:   # 앱이 꺼져서 저장할지 묻지 못한 임시 커스텀 페르소나 정리 (이어서 할 수 있는 대화의 것은 남긴다)
            active = self._conv.persona.get("id") if self._conv and self._conv.persona else None
            pending = None if active else self._pending_session()
            if pending and pending.persona:
                active = pending.persona.get("id")
            personas.drop_unsaved(self._services.store, keep_id=active)
        except Exception:
            traceback.print_exc()
        try:   # 예전 실수 기록을 단어장으로 (한 번만)
            vocab.migrate_memory(self._services.store, load_memory(self._services.store), self._now())
        except Exception:
            traceback.print_exc()
        needs_onboarding = load_profile(self._services.store) is None
        first, self._first_boot = self._first_boot, False
        return {"app_name": APP_NAME, "theme": s.theme, "speech": self._services.speech_enabled,
                "has_mic": self._has_mic, "chat_active": self._conv is not None,
                "needs_onboarding": needs_onboarding, "opening": first and not needs_onboarding}

    def nav_badges(self) -> dict:
        """사이드바 알림 배지: 단어장 = 오늘 복습할 때가 된 표현 수."""
        try:
            now = self._now()
            due = sum(vocab.is_due(it, now) for it in vocab.load(self._services.store)["items"])
        except Exception:
            traceback.print_exc()
            due = 0
        return {"vocab": due}

    # ----- 오프닝 · 이어서 하기 -----
    def _pending_session(self):
        """끝내지 않고 앱을 끈 대화 중 '이어서 할지' 물어볼 것 (가장 최근 하나). 승급전과 오래된 대화는 빼고."""
        active = self._conv.session.id if self._conv else None
        oldest = (self._today() - timedelta(days=rules.RESUME_MAX_DAYS)).isoformat()
        for s in reversed(self._services.store.unfinished_sessions()):
            if s.id == active or s.id in self._dropping or s.date < oldest:
                continue
            if s.promo or s.topic.startswith("승급전 · ") or not any(m.role == "user" for m in s.messages):
                continue
            return s
        return None

    def _pending_view(self, s) -> dict:
        label = (s.persona or {}).get("name") or mode_label(s.mode)
        last = next((m.text for m in reversed(s.messages) if m.role == "ai"), "")
        return {"id": s.id, "date": s.date, "date_label": short_date(s.date), "today": s.date == self._today().isoformat(),
                "mode_label": label, "topic": s.topic, "turns": sum(m.role == "user" for m in s.messages),
                "minutes": s.seconds // 60, "last": last[:140]}

    def opening_info(self) -> dict:
        """오프닝 화면: 이름과 이어서 할 수 있는 대화."""
        profile = load_profile(self._services.store)
        pending = self._pending_session()
        return {"name": profile.name if profile else "", "pending": self._pending_view(pending) if pending else None}

    def resume_info(self) -> dict:
        pending = None if self._conv else self._pending_session()
        return {"pending": self._pending_view(pending) if pending else None}

    def resume_chat(self) -> dict:
        """남겨 둔 대화를 이어서 한다. 같은 날이면 그 대화에 그대로, 다른 날이면 오늘 새 대화로 이어 간다
        (하루 대화 시간이 그날에 쌓이도록). 이전 대화는 리포트로 마무리하고, 지난 말은 AI와 화면에 보여 준다."""
        if not self._services.settings.api_key:
            return {"need_key": True, "error": NO_KEY}
        store = self._services.store
        old = None
        with self._lock:
            if self._conv is not None:
                return {"chat": self._chat_info()}
            s = self._pending_session()
            if s is None:
                return {"error": "이어서 할 대화가 없어요. 새로 시작해 볼까요?"}
            same_day = s.date == self._today().isoformat()
            prior = [] if same_day else s.messages[-rules.RESUME_PRIOR_MAX:]
            if s.persona:
                conv = self._persona_conv(personas.get(store, s.persona["id"]) or s.persona, prior=prior)
            else:
                r = self._rank_load()["rank"]
                stage = rank.stage_of(r)
                profile = load_profile(store)
                conv = Conversation(self._llm.get(), store, get_plan(store, self._today()), s.mode, load_memory(store),
                                    level=rank.level_of(r), profile=asdict(profile) if profile else None,
                                    practice=s.practice or None, stage=stage, mix=rules.STAGE_MIX[stage], prior=prior)
            if same_day:
                conv.session = s
            else:
                conv.session.topic, conv.session.continued_from = s.topic, s.id
                conv.prior_date = s.date
                old = s
            self._conv = conv
        if old is not None:
            self._finalize_later(old)
        return {"chat": self._chat_info()}

    def drop_pending(self) -> dict:
        """'새로 시작': 남겨 둔 대화는 지금까지 한 만큼 리포트로 마무리한다 (뒤에서)."""
        s = self._pending_session()
        if s is not None:
            self._finalize_later(s)
        return {"ok": True}

    def _finalize_later(self, session) -> None:
        if session.id in self._dropping:
            return
        self._dropping.add(session.id)

        def job():
            try:
                finalize_session(self._llm.get(), self._services.store, session)
                self._rank_refresh()
            except Exception:
                traceback.print_exc()   # 다음에 앱을 켤 때 다시 정리한다
            finally:
                self._dropping.discard(session.id)

        if self._services.settings.api_key:
            self._background(job)
        else:
            self._dropping.discard(session.id)

    # ----- 홈 -----
    def home(self) -> dict:
        store, today = self._services.store, self._today()
        plan = get_plan(store, today)
        sessions = [x for x in store.list_sessions() if x.messages]
        absent = bool(sessions) and (today - date.fromisoformat(sessions[-1].date)).days > LONG_ABSENCE_DAYS
        picked = self._picked[1] if self._picked and self._picked[0] == today.isoformat() else None
        monday = today - timedelta(days=today.weekday())
        active = {x.date for x in sessions}
        week = []
        for i in range(7):
            d = monday + timedelta(days=i)
            week.append({"name": WEEKDAYS[i], "done": d.isoformat() in active, "today": d == today})
        done, goal = goal_progress(store, today.isoformat(), self._services.settings)
        profile = load_profile(store)
        data, event = self._rank_refresh()
        hello = "다시 와서 반가워요" if absent else "오늘도 한 문장부터"
        name = profile.name if profile and profile.name else ""
        stage = rank.stage_of(data["rank"])
        expr = expressions.peek_expression(store, today, stage)
        quests = rank.quests(data, today, done, goal, expr["text"])
        return {
            "greeting": f"{name}님, {hello}" if name else hello,
            "name": name,
            "initial": name[:1],
            "quote": QUOTES[today.toordinal() % len(QUOTES)],
            "date_label": date_title(today.isoformat()),
            "rank": self._rank_view(data),
            "bars": self._bars(data["rank"], quests),
            "quests": quests,
            "quests_done": sum(q["done"] for q in quests),
            "rewarded": bool(data["days"].get(today.isoformat(), {}).get("rewarded")),
            "promo": self._promo_view(data, today),
            "decay": rank.decay_status(data, today),
            "review": self._review(),
            "tip": self._tip(today),
            "event": event,
            "recommended": plan.recommended,
            "selected": picked or plan.recommended,
            "modes": self._modes(plan),
            "week": week,
            "goal": {"done": done, "goal": goal},
            "banner": self._banner,
            "chat_active": self._conv is not None,
        }

    # ----- 랭크 -----
    def _rank_load(self) -> dict:
        store = self._services.store
        return rank.load(store, start_level=current_level(store), today=self._today())

    def _rank_refresh(self, live_seconds: int = 0) -> tuple[dict, dict | None]:
        """오늘 퀘스트를 확인해 보상·하락을 적용한다. 생긴 일은 화면에 알린다."""
        store, today = self._services.store, self._today()
        self._rank_load()
        done, goal = goal_progress(store, today.isoformat(), self._services.settings, live_seconds=live_seconds)
        try:
            data, event = rank.refresh(store, today, done, goal)
        except Exception:
            traceback.print_exc()
            return self._rank_load(), None
        if event:
            self._emit({"type": "rank", "kind": event["type"], "rank": event.get("rank"),
                        "message": self._rank_message(event)})
        return data, event

    @staticmethod
    def _rank_message(event: dict) -> str:
        r = event.get("rank")
        return {"rank_up": f"오늘의 퀘스트 완료! {r}단으로 올랐어요",
                "promo_bonus": "오늘의 퀘스트 완료! 승급전 기회가 1번 늘었어요",
                "quests_done": "오늘의 퀘스트를 모두 끝냈어요",
                "decay": f"한동안 쉬어서 {r}단으로 내려갔어요"}.get(event.get("type"), "")

    def _rank_view(self, data: dict) -> dict:
        r = data["rank"]
        tier = rank.tier_info(rank.tier_index(r))
        nxt = rank.tier_info(min(tier["index"] + 1, len(rules.TIERS) - 1))
        promo_at = tier["last"] if r < rules.RANK_MAX else None
        stage = rank.stage_of(r)
        return {"rank": r, "max": rules.RANK_MAX, "tier": tier, "next_tier": nxt,
                "promo_at": promo_at if promo_at and promo_at < rules.RANK_MAX else None,
                "left": (promo_at - r) if promo_at else 0, "promo_ready": rank.is_promo_rank(r),
                "stage": stage, "stage_ko": expressions.STAGE_KO[stage], "stage_num": expressions.STAGE_NUM[stage],
                "level": rank.level_of(r)}

    @staticmethod
    def _bars(r: int, quests: list[dict]) -> list[dict]:
        """홈 막대: 지금 티어 첫 단부터 12개. state = done(지난 단)·me(지금)·next(다음 단)·promo(승급전 단)·future."""
        first = rank.tier_first(r)
        out = []
        for n in range(first, min(first + BAR_COUNT, rules.RANK_MAX + 1)):
            state = "done" if n < r else "me" if n == r else "future"
            if n == r + 1 and not rank.is_promo_rank(r):
                state = "next"
            out.append({"n": n, "state": state, "promo": rank.is_promo_rank(n),
                        "tier_start": n > first and (n - 1) % rules.TIER_SIZE == 0,
                        "tier_name": rank.tier_info(rank.tier_index(n))["name"]})
        return out

    def _promo_view(self, data: dict, today) -> dict:
        st = rank.promo_status(data, today)
        i = rank.tier_index(data["rank"])
        st["mission"] = rules.PROMO_MISSIONS[min(i, len(rules.PROMO_MISSIONS) - 1)]["title"]
        st["rules"] = [f"{rules.PROMO_MIN_MINUTES}분 이상 대화 이어 가기", f"교정 {rules.PROMO_MAX_CORRECTIONS}번 이하",
                       f"이번 티어 표현 {rules.PROMO_TIER_EXPRESSIONS}개 쓰기"]
        return st

    def _review(self) -> dict:
        """복습할 표현: 복습할 때가 된 단어장 항목 수와 앞의 몇 개 (틀린 문장 → 고친 문장)."""
        now = self._now()
        items = [it for it in vocab.load(self._services.store)["items"] if vocab.is_due(it, now)]
        items.sort(key=lambda x: (-x.get("mistake_count", 0), x.get("created_at", "")))
        show = []
        for it in items[:REVIEW_SHOW]:
            ctx = it.get("context") or {}
            wrong = ctx.get("sentence") if ctx.get("original") else ""
            show.append({"id": it["id"], "wrong": wrong or "", "right": (ctx.get("corrected") if wrong else "") or it["text"],
                         "meaning_ko": it.get("meaning_ko", "")})
        return {"count": len(items), "items": show, "can_quiz": len(vocab.load(self._services.store)["items"]) >= rules.QUIZ_MIN_ITEMS}

    def rank_guide(self) -> dict:
        """랭크 안내(2-3): 티어 10개, 단계 3개, 오르는 규칙·하락 규칙 (숫자는 rules.py에서)."""
        data = self._rank_load()
        today = self._today()
        tiers = [rank.tier_info(i) for i in range(len(rules.TIERS))]
        stages = []
        for st in expressions.STAGES:
            ts = [t for t in tiers if t["stage"] == st]
            stages.append({"id": st, "num": expressions.STAGE_NUM[st], "name": expressions.STAGE_KO[st],
                           "goal": {"title": expressions.STAGE_GOAL[st], "desc": rules.STAGE_GOAL_DESC[st]}, "tiers": f"{ts[0]['name']} ~ {ts[-1]['name']}",
                           "mix": [{"stage": k, "name": expressions.STAGE_KO[k], "pct": v}
                                   for k, v in rules.STAGE_MIX[st].items()],
                           "topics": rules.STAGE_TOPICS[st], "example": rules.STAGE_EXAMPLE[st]})
        safe = [t for t in tiers if not t["decays"]]
        drop = [t for t in tiers if t["decays"]]
        return {
            "rank": self._rank_view(data), "tiers": tiers, "stages": stages,
            "safe_label": f"{safe[0]['name']} ~ {safe[-1]['name']}", "drop_label": f"{drop[0]['name']} 이상",
            "rules_up": [
                {"title": "하루 퀘스트 3개 완료 → 1단 상승",
                 "text": "대화 시간 채우기, 일일 퀴즈, 오늘의 표현 써먹기를 모두 끝내면 그날 1단이 올라요."},
                {"title": f"{rules.TIER_SIZE}단마다 승급전",
                 "text": f"{rules.TIER_SIZE}단, {rules.TIER_SIZE * 2}단처럼 티어의 마지막 단에서는 승급전을 통과해야 "
                         f"다음 티어 첫 단으로 올라가요. 하루 {rules.PROMO_TRIES_PER_DAY}번 도전할 수 있어요."},
                {"title": "실패해도 단은 그대로",
                 "text": f"승급전에 떨어져도 단은 내려가지 않고, 다음 날 다시 {rules.PROMO_TRIES_PER_DAY}번 기회가 생겨요."},
            ],
            "rules_down": [
                {"title": f"{rules.DECAY_AFTER_DAYS}일 쉬면 하락 시작",
                 "text": f"퀘스트를 {rules.DECAY_AFTER_DAYS}일 동안 하나도 하지 않으면 {rules.DECAY_AFTER_DAYS + 1}일째부터 "
                         f"{rules.DECAY_EVERY_DAYS}일마다 1단씩 천천히 내려가요."},
                {"title": "티어 아래로는 안 떨어져요",
                 "text": f"{drop[0]['name']} {drop[0]['first']}단처럼 티어의 첫 단 아래로는 내려가지 않아요. "
                         "힘들게 오른 티어는 지켜져요."},
                {"title": "미리 알려 주고, 쉴 수도 있어요",
                 "text": f"하락 {rules.DECAY_WARN_DAYS}일 전에 알림을 보내요. 한 달에 {rules.REST_DAYS_PER_MONTH}일은 "
                         "휴식권으로 하락을 멈출 수 있어요."},
            ],
            "decay": rank.decay_status(data, today),
        }

    def use_rest_day(self) -> dict:
        return rank.use_rest_day(self._services.store, self._today())

    def _stage(self) -> str:
        return rank.stage_of(self._rank_load()["rank"])

    # ----- 승급전 (5-1~5-4) -----
    def promo_info(self) -> dict:
        """승급전 준비(5-1): 미션, 통과 조건, 이번 티어 표현 후보, 남은 기회, 통과 보상."""
        data, today = self._rank_load(), self._today()
        r = data["rank"]
        view = self._rank_view(data)
        if not rank.is_promo_rank(r):
            return {"ready": False, "rank": view}
        i = rank.tier_index(r)
        mission = rules.PROMO_MISSIONS[min(i, len(rules.PROMO_MISSIONS) - 1)]
        stage = rank.stage_of(r)
        if not self._promo_pending or self._promo_pending["rank"] != r:
            exprs = promo.pick_expressions(vocab.load(self._services.store)["items"], stage, random.Random())
            self._promo_pending = {"rank": r, "expressions": exprs}
        exprs = self._promo_pending["expressions"]
        nxt_stage = rank.stage_of(r + 1)
        rewards = [f"{view['next_tier']['name']} 배지와 칭호"]
        if nxt_stage != stage:
            rewards.append(f"{expressions.STAGE_KO[nxt_stage]} 표현이 열려요 ({' · '.join(rules.STAGE_TOPICS[nxt_stage])})")
        rewards.append(f"대화가 조금 더 자연스러워져요 (대화 수준 {rank.level_of(r):.1f} → {rank.level_of(r + 1):.1f})")
        st = rank.promo_status(data, today)
        return {
            "ready": True, "rank": view, "mission": mission["title"], "role_ko": mission["role_ko"],
            "desc": f"{view['tier']['name']} 티어에서 배운 표현으로 대화를 이어 가 보세요. AI가 {mission['role_ko']} 역할을 해요.",
            "conditions": [
                {"title": f"{rules.PROMO_MIN_MINUTES}분 이상 대화 이어 가기", "sub": "대답이 끊기지 않게 질문도 해 보세요"},
                {"title": f"교정 {rules.PROMO_MAX_CORRECTIONS}번 이하",
                 "sub": f"원어민 표현 카드가 {rules.PROMO_MAX_CORRECTIONS + 1}번 이상 뜨면 실패예요"},
                {"title": f"이번 티어 표현 {rules.PROMO_TIER_EXPRESSIONS}개 쓰기", "expressions": exprs,
                 "sub": f"중 {rules.PROMO_TIER_EXPRESSIONS}개"},
            ],
            "note": f"{rules.PROMO_MAX_MINUTES}분 안에 조건을 채우면 통과예요. 떨어져도 단은 그대로예요. "
                    f"내일 다시 {rules.PROMO_TRIES_PER_DAY}번 도전할 수 있어요.",
            "tries_left": st["tries_left"], "tries_total": st["tries_total"], "rewards": rewards,
            "chat_active": self._conv is not None,
        }

    def promo_start(self) -> dict:
        if not self._services.settings.api_key:
            return {"need_key": True, "error": NO_KEY}
        info = self.promo_info()
        if not info.get("ready"):
            return {"error": "지금은 승급전 단이 아니에요."}
        if info["tries_left"] <= 0:
            return {"error": "오늘 승급전 기회를 다 썼어요. 내일 다시 도전해요."}
        if self._conv is None:
            self.drop_pending()
        with self._lock:
            if self._conv is not None:
                return {"error": "진행 중인 대화를 먼저 끝내 주세요.", "chat_active": True}
            store = self._services.store
            data = self._rank_load()
            r = data["rank"]
            stage = rank.stage_of(r)
            m = rules.PROMO_MISSIONS[min(rank.tier_index(r), len(rules.PROMO_MISSIONS) - 1)]
            exprs = self._promo_pending["expressions"]
            profile = load_profile(store)
            self._conv = Conversation(self._llm.get(), store, get_plan(store, self._today()), DEFAULT_MODE,
                                      load_memory(store), level=rank.level_of(r),
                                      profile=asdict(profile) if profile else None, stage=stage,
                                      mix=rules.STAGE_MIX[stage], mission={**m, "expressions": exprs})
            view = self._rank_view(data)
            self._promo = promo.new_attempt(r, m, exprs, view["tier"], view["next_tier"])
            self._promo_pending = None
            self._promo_result = None
        return {"chat": self._chat_info()}

    def _promo_live(self, conv) -> dict:
        a = self._promo or {}
        return {"mission": a.get("mission", ""), "role_ko": a.get("role_ko", ""), "rank": a.get("rank"),
                "next_tier": a.get("next_tier"), "expressions": a.get("expressions", []), "used": a.get("used", []),
                "corrections": a.get("corrections", 0), "max_corrections": rules.PROMO_MAX_CORRECTIONS,
                "seconds": conv.session.seconds, "goal_seconds": rules.PROMO_MIN_MINUTES * 60,
                "max_seconds": rules.PROMO_MAX_MINUTES * 60, "need_expressions": rules.PROMO_TIER_EXPRESSIONS}

    def _promo_check(self, conv, quit: bool = False) -> bool:
        """조건을 보고 결과가 났으면 단을 바꾸고 대화를 마무리한다. 결과가 났으면 True."""
        with self._lock:
            attempt = self._promo
            if attempt is None or self._conv is not conv:
                return False
            v = promo.verdict(attempt, conv.session.seconds, quit=quit)
            if v is None:
                return False
            self._promo, self._conv = None, None
        store, session = self._services.store, conv.session
        passed = v == "pass"
        try:
            res = rank.promo_result(store, self._today(), passed)
        except Exception:
            traceback.print_exc()
            res = {"error": OTHER_FAIL}
        new_rank = res.get("rank", attempt["rank"])
        names = {"time": "대화 시간", "corrections": "교정", "expressions": "이번 티어 표현"}
        items = []
        for c in promo.checks(attempt, session.seconds):
            if c["id"] == "time":
                text = f"{c['value'] // 60}분 {c['value'] % 60}초"
            elif c["id"] == "corrections":
                text = f"{c['value']}번"
            else:
                text = f"{c['value']}개"
            items.append({"id": c["id"], "label": names[c["id"]], "value": text, "ok": c["ok"]})
        tier = rank.tier_info(rank.tier_index(new_rank))
        missed = sum(not x["ok"] for x in items)
        result = {
            "passed": passed, "quit": quit and not passed, "rank": new_rank, "tier": tier,
            "prev_tier": attempt["tier"], "mission": attempt["mission"], "checks": items, "missed": missed,
            "tries_left": rank.promo_status(self._rank_load(), self._today())["tries_left"],
            "used": attempt["used"], "error": res.get("error"),
        }
        if passed:
            old_stage, new_stage = rank.stage_of(attempt["rank"]), rank.stage_of(new_rank)
            result["rewards"] = [f"{tier['name']} 배지와 칭호를 받았어요"]
            if old_stage != new_stage:
                result["rewards"].append(f"{expressions.STAGE_KO[new_stage]} 표현이 열렸어요")
                result["stage_unlocked"] = expressions.STAGE_KO[new_stage]
            result["rewards"].append(f"대화 수준이 {rank.level_of(new_rank):.1f}로 올랐어요")
        else:
            result["tips"] = promo.tips(session)
        session.promo = {"rank": attempt["rank"], "mission": attempt["mission"], "expressions": attempt["expressions"],
                         "used": attempt["used"], "corrections": attempt["corrections"],
                         "result": "pass" if passed else "fail", "quit": result["quit"]}
        self._promo_result = result
        threading.Thread(target=self._finish_promo_session, args=(conv,), daemon=True).start()
        self._emit({"type": "promo_done", "passed": passed})
        return True

    def _finish_promo_session(self, conv) -> None:
        try:
            finalize_session(self._llm.get(), self._services.store, conv.session)
            self._rank_refresh()
        except Exception:
            traceback.print_exc()   # 다음에 앱을 켤 때 다시 정리한다

    def promo_last(self) -> dict:
        """승급전 결과(5-3 성공, 5-4 아쉬움). 없으면 {}."""
        return self._promo_result or {}

    def _tip(self, today) -> dict | None:
        """어제 리포트의 '내일 추천' → 오늘 홈의 '오늘의 추천'."""
        try:
            tip = daily_view.latest_tip(self._services.store, today)
        except Exception:
            traceback.print_exc()
            return None
        if tip:
            tip["mode_label"] = mode_label(tip["mode"])
        return tip

    def _modes(self, plan) -> list[dict]:
        tip = self._tip(self._today())
        best = tip["mode"] if tip else plan.recommended   # 어제 리포트의 내일 추천이 있으면 그걸 추천
        return [{"id": m, "label": MODE_LABELS[m], "desc": MODE_DESC[m], "topic": plan.topics[m],
                 "default": m == DEFAULT_MODE, "recommended": m == best} for m in MODE_LABELS]

    def modes(self) -> dict:
        """대화 화면의 모드 고르기 창: 기본 모드 4개 + 오늘 목표 시간."""
        store, today = self._services.store, self._today()
        done, goal = goal_progress(store, today.isoformat(), self._services.settings)
        custom = [{"id": p["id"], "label": p["name"], "desc": personas.summary(p),
                   "badge": "방금 저장" if p["id"] == self._just_saved else "프리셋"}
                  for p in personas.presets(store)]
        return {"modes": self._modes(get_plan(store, today)), "default": DEFAULT_MODE,
                "goal": {"done": done, "goal": goal}, "custom": custom}

    # ----- 커스텀 페르소나 (4-1~4-5) -----
    def persona_form(self, pid: str | None = None) -> dict:
        """만들기(4-1) 또는 수정. 새로 만들 때 이름은 '커스텀 N'."""
        store = self._services.store
        p = personas.get(store, pid) if pid else None
        values = ({k: p[k] for k in ("name", "who", "traits", "level", "situation", "me")} if p else
                  {"name": personas.next_name(personas.load(store)), "who": "", "traits": [],
                   "level": personas.DEFAULT_LEVEL, "situation": "", "me": ""})
        return {"id": p["id"] if p else None, "values": values, "traits": list(personas.TRAITS),
                "levels": [{"id": k, "label": v} for k, v in personas.LEVELS.items()],
                "max_traits": personas.MAX_TRAITS, "initials": personas.initials(values["name"]),
                "chat_active": self._conv is not None}

    def _persona_conv(self, persona: dict, prior: list | None = None) -> Conversation:
        store = self._services.store
        r = self._rank_load()["rank"]
        stage = rank.stage_of(r)
        profile = load_profile(store)
        return Conversation(self._llm.get(), store, get_plan(store, self._today()), "custom", load_memory(store),
                            level=rank.level_of(r), profile=asdict(profile) if profile else None, stage=stage,
                            mix=rules.STAGE_MIX[stage], persona=persona, prior=prior)

    def persona_preview(self, values: dict) -> dict:
        """미리보기 · AI의 첫마디. 저장하지 않는다."""
        if not self._services.settings.api_key:
            return {"error": NO_KEY}
        try:
            p = {"id": "preview", **personas.clean(values)}
            p["name"] = p["name"] or "커스텀"
            text, ko = self._persona_conv(p).first_line()
        except ValueError as exc:
            return {"error": str(exc)}
        except Exception as exc:
            return {"error": _error(exc)}
        return {"text": text, "translation_ko": ko}

    def start_custom(self, values: dict | None = None, pid: str | None = None, opening: dict | None = None) -> dict:
        """커스텀 페르소나로 대화 시작. pid가 있으면 저장한 프리셋, 없으면 새로(임시로) 만든다.
        opening: 미리보기로 받은 첫마디 {text, translation_ko} — 그대로 첫마디로 쓴다."""
        if not self._services.settings.api_key:
            return {"need_key": True, "error": NO_KEY}
        store = self._services.store
        if self._conv is None:
            self.drop_pending()
        with self._lock:
            if self._conv is not None:
                return {"error": "진행 중인 대화를 먼저 끝내 주세요.", "chat_active": True}
            try:
                if pid:
                    p = (personas.update(store, pid, values, self._now()) if values
                         else personas.update(store, pid, personas.get(store, pid) or {}, self._now()))
                    if p is None:
                        return {"error": "이 페르소나를 찾지 못했어요."}
                else:
                    p = personas.create(store, values or {}, self._now())
            except ValueError as exc:
                return {"error": str(exc)}
            conv = self._persona_conv(p)
            if isinstance(opening, dict) and str(opening.get("text") or "").strip():
                conv.seed_opening(str(opening["text"]), opening.get("translation_ko"))
            self._conv = conv
        return {"chat": self._chat_info()}

    def persona_save(self, pid: str, values: dict) -> dict:
        """프리셋 수정 (4-5에서 고른 것을 고칠 때)."""
        try:
            p = personas.update(self._services.store, str(pid), values)
        except ValueError as exc:
            return {"error": str(exc)}
        if p is None:
            return {"error": "이 페르소나를 찾지 못했어요."}
        if values.get("name"):
            personas.keep(self._services.store, p["id"], values["name"])
        return {"ok": True}

    def persona_delete(self, pid: str) -> dict:
        conv = self._conv
        if conv is not None and conv.persona and conv.persona.get("id") == pid:
            return {"error": "지금 대화 중인 페르소나는 대화를 끝낸 뒤 지울 수 있어요."}
        return {"removed": personas.remove(self._services.store, str(pid))}

    def _persona_after_chat(self, conv, choice) -> str | None:
        """대화를 마칠 때 (4-3·4-4): 임시 페르소나를 프리셋으로 저장하거나 지운다. 저장한 이름을 돌려준다."""
        if not conv.persona or not isinstance(choice, dict):
            return None
        store, pid = self._services.store, conv.persona["id"]
        cur = personas.get(store, pid)
        if cur is None or cur.get("saved"):
            return None
        if choice.get("keep"):
            p = personas.keep(store, pid, str(choice.get("name") or ""))
            self._just_saved = pid
            return p["name"] if p else None
        personas.remove(store, pid)   # 일회용: 대화 기록과 리포트는 남는다
        return None

    def pick_mode(self, mode: str) -> None:
        if mode in MODE_LABELS:
            self._picked = (self._today().isoformat(), mode)

    def dismiss_banner(self) -> None:
        self._banner = None

    # ----- 대화 -----
    def _chat_info(self) -> dict | None:
        conv = self._conv
        if conv is None:
            return None
        info = {"mode": conv.mode, "mode_label": mode_label(conv.mode), "topic": conv.session.topic,
                "messages": _messages(conv.session)}
        if conv.prior:   # 다른 날 남겨 둔 대화를 이어 가는 중: 지난 말을 위에 흐리게 보여 준다
            info["prior"] = [m.to_dict() for m in conv.prior]
            info["prior_date"] = short_date(conv.prior_date or conv.session.date)
        if conv.persona:
            p = personas.get(self._services.store, conv.persona["id"]) or conv.persona
            info["mode_label"] = p["name"]
            info["persona"] = {"id": p["id"], "name": p["name"], "who": p["who"], "saved": bool(p.get("saved")),
                               "initials": personas.initials(p["name"])}
        if self._promo is not None:
            info["promo"] = self._promo_live(conv)
        return info

    def start_chat(self, mode: str, practice: list | None = None) -> dict:
        """practice: 단어장·사전에서 고른 연습 표현 (대화에 자연스럽게 녹인다)."""
        if not self._services.settings.api_key:
            return {"need_key": True, "error": NO_KEY}
        if mode not in MODE_LABELS:
            mode = "daily"
        if self._conv is None:
            self.drop_pending()   # 이어서 하지 않고 새로 시작: 남겨 둔 대화는 리포트로 마무리
        with self._lock:
            if self._conv is None:
                store = self._services.store
                plan = get_plan(store, self._today())
                profile = load_profile(store)
                practice = [str(p) for p in practice if isinstance(p, str)] if isinstance(practice, list) else None
                r = self._rank_load()["rank"]
                stage = rank.stage_of(r)
                self._conv = Conversation(self._llm.get(), store, plan, mode, load_memory(store),
                                          level=rank.level_of(r), profile=asdict(profile) if profile else None,
                                          practice=practice, stage=stage, mix=rules.STAGE_MIX[stage])
        return {"chat": self._chat_info()}

    def chat_state(self) -> dict:
        return {"chat": self._chat_info()}

    def opening(self) -> dict:
        conv = self._conv
        if conv is None:
            return {"error": OTHER_FAIL}
        conv.llm = self._llm.get()
        try:
            conv.opening()
        except Exception as exc:
            return {"error": _error(exc)}
        if conv is not self._conv:
            return {"gone": True}
        msg = conv.session.messages[-1]
        self._auto_read(msg.text)
        return {"message": msg.to_dict()}

    def send(self, text: str, via_voice: bool = False) -> dict:
        """사용자 한 마디. AI 첫 마디 없이 사용자가 먼저 시작해도 된다."""
        conv = self._conv
        text = (text or "").strip()
        if conv is None or not text:
            return {"error": OTHER_FAIL, "text": text}
        conv.llm = self._llm.get()
        try:
            conv.send(text, bool(via_voice))
        except Exception as exc:
            return {"error": _error(exc), "text": text}
        if conv is not self._conv:
            return {"gone": True}
        user, ai = conv.session.messages[-2:]
        self._auto_read(ai.text)
        saved, used = self._vocab_after_turn(conv, user, conv.session.turns[-1])
        expr_used = self._quest_after_turn(conv, user.text)
        out = {"messages": [{**user.to_dict(), "autosaved": bool(saved) and user.correction is not None},
                            ai.to_dict()], "saved": saved, "used": used, "expr_used": expr_used}
        attempt = self._promo
        if attempt is not None and conv is self._conv:
            out["promo_used"] = promo.on_turn(attempt, user.text, user.correction)
            out["promo_correction"] = promo.is_correction(user.text, user.correction)
            out["promo"] = self._promo_live(conv)
            out["promo_done"] = self._promo_check(conv)
        return out

    def _quest_after_turn(self, conv: Conversation, text: str) -> str | None:
        """'오늘의 표현 써먹기' 퀘스트: 쓴 문장에 오늘의 표현이 있으면 체크하고 보상을 확인한다."""
        store, today = self._services.store, self._today()
        try:
            expr = expressions.peek_expression(store, today, self._stage())["text"]
            first = vocab.uses(text, expr) and rank.record_expr_used(store, today)
            if first:
                self._rank_refresh(live_seconds=conv.session.seconds)
            return expr if first else None
        except Exception:
            traceback.print_exc()
            return None

    def _vocab_after_turn(self, conv: Conversation, user, turn) -> tuple[list[dict], list[dict]]:
        """교정은 단어장에 자동 저장하고, 단어장 표현을 썼으면 '사용' 횟수를 올린다. 실패해도 대화는 계속한다."""
        store, s = self._services.store, conv.session
        try:
            saved = vocab.save_corrections(
                store, turn.mistakes, self._now(), sentence=user.text,
                corrected=user.correction.native if user.correction else "",
                conversation_id=s.id, mode=s.mode, topic=s.topic)
            used = vocab.mark_used(store, user.text, skip_ids={x["id"] for x in saved})
        except Exception:
            traceback.print_exc()
            return [], []
        return saved, used

    def tick(self, seconds: int = 1, visible: bool = True) -> dict:
        """1초마다 부른다. 창이 보일 때만, 첫 마디가 온 뒤부터 대화 시간을 센다."""
        conv = self._conv
        store, settings = self._services.store, self._services.settings
        live = 0
        if conv is not None:
            if visible and conv.session.messages:
                conv.add_seconds(max(0, min(int(seconds), 5)))
            live = conv.session.seconds
        day = conv.session.date if conv else self._today().isoformat()
        done, goal = goal_progress(store, day, settings, live_seconds=live)
        if conv is not None and done >= goal and self._goal_checked != day:
            self._goal_checked = day   # 목표 시간을 채운 순간 한 번만 퀘스트를 확인한다
            threading.Thread(target=self._rank_refresh, args=(live,), daemon=True).start()
        ready = bool(self._services.speech_enabled and self._has_mic and self._transcriber
                     and self._transcriber.ready)
        out = {"done": done, "goal": goal, "mic_ready": ready, "chat_seconds": live}
        if conv is not None and self._promo is not None:
            out["promo"] = self._promo_live(conv)
            out["promo_done"] = self._promo_check(conv)
        return out

    def end_chat(self, persona: dict | None = None) -> dict:
        """대화를 마무리한다. 내가 한 말이 없으면 버리고 홈으로, 있으면 정리한 뒤 일일 리포트로."""
        if self._promo is not None and self._conv is not None:   # 승급전 '도전 그만하기'
            conv = self._conv
            if any(m.role == "user" for m in conv.session.messages):
                return {"go": "promo_result" if self._promo_check(conv, quit=True) else "home"}
            with self._lock:
                self._promo = None
        with self._lock:
            conv, self._conv = self._conv, None
        if conv is None:
            return {"go": "home"}
        store, session = self._services.store, conv.session
        saved_name = None
        try:
            saved_name = self._persona_after_chat(conv, persona)
        except Exception:
            traceback.print_exc()
        if not any(m.role == "user" for m in session.messages):
            conv.discard()
            store.delete_session(session.id)
            return {"go": "home", **({"saved_persona": saved_name} if saved_name else {})}
        try:
            finalize_session(self._llm.get(), store, session)
        except Exception:
            traceback.print_exc()  # 다음에 앱을 켤 때 다시 정리한다
            return {"go": "home"}
        self._rank_refresh()
        self._daily_ai_later(session.date)
        return {"go": "daily", **({"saved_persona": saved_name} if saved_name else {})}

    # ----- 단어장 · 미니 사전 -----
    def vocab_terms(self) -> dict:
        """점선 밑줄용 단어장 표현 목록."""
        return {"terms": vocab.terms(self._services.store), "toast_seconds": rules.AUTOSAVE_TOAST_SECONDS}

    def vocab_add(self, text: str, meaning_ko: str = "", source: str = "manual", context: dict | None = None,
                  part_of_speech: str = "", stage: str | None = None, extra: dict | None = None) -> dict:
        """extra: 슬랭의 usage_scope·freshness·region (사전·오늘의 표현에서 저장할 때)."""
        extra = {k: v for k, v in (extra or {}).items() if k in ("usage_scope", "freshness", "region")}
        conv = self._conv
        ctx = dict(context or {})
        if conv is not None:
            ctx.setdefault("conversation_id", conv.session.id)
            ctx.setdefault("mode", conv.mode)
            ctx.setdefault("topic", conv.session.topic)
        try:
            item, created = vocab.add(self._services.store, text, self._now(), meaning_ko=meaning_ko,
                                      source=source if source in vocab.SOURCES else "manual", context=ctx,
                                      part_of_speech=part_of_speech, stage=stage, **extra)
        except ValueError as exc:
            return {"error": str(exc)}
        return {"item": {"id": item["id"], "text": item["text"]}, "created": created}

    def vocab_undo(self, saved: list) -> dict:
        return {"undone": vocab.undo(self._services.store, saved if isinstance(saved, list) else [])}

    def vocab_remove(self, item_id: str) -> dict:
        return {"removed": vocab.remove(self._services.store, str(item_id))}

    def _vocab_view(self, it: dict, now: datetime) -> dict:
        ctx = it.get("context") or {}
        status = vocab.status_of(it)
        try:
            day = short_date(it.get("created_at", "")[:10])
        except ValueError:
            day = ""
        return {**it, "status": status, "status_ko": vocab.STATUS_KO[status], "due": vocab.is_due(it, now),
                "frequent": it.get("mistake_count", 0) >= rules.VOCAB_FREQUENT_MISTAKE,
                "date_label": day, "mode": ctx.get("mode", ""), "forms": vocab.variants(it["text"]),
                "mode_label": mode_label(ctx.get("mode", "")) if ctx.get("mode") else "", "conversation_id": ctx.get("conversation_id", "")}

    def vocab_list(self) -> dict:
        """단어장 화면(6-1): 항목 전부(최근순)와 필터 이름표. 거르기는 화면에서 한다."""
        now = self._now()
        items = [self._vocab_view(it, now) for it in vocab.load(self._services.store)["items"]]
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        stage = self._stage()
        return {
            "items": items,
            "summary": {"total": len(items), "learning": sum(x["status"] != "mastered" for x in items),
                        "mastered": sum(x["status"] == "mastered" for x in items),
                        "stage": stage, "stage_num": expressions.STAGE_NUM[stage],
                        "stage_ko": expressions.STAGE_KO[stage]},
            "labels": {"stages": expressions.STAGE_KO, "statuses": vocab.STATUS_KO, "error_types": ERROR_TYPES,
                       "kinds": {"word": "단어", "phrase": "구문·숙어", "grammar": "문법 교정"},
                       "sources": {"manual": "직접 추가", "correction": "교정", "better_phrase": "더 자연스럽게",
                                   "promotion": "승급전"},
                       "modes": MODE_LABELS, "scope": expressions.SCOPE_KO, "stage_goal": expressions.STAGE_GOAL},
            "today": self._today().isoformat(),
        }

    def quiz_start(self, size: int | None = None) -> dict:
        """size: 홈의 '1분 퀴즈'는 퀘스트 수만큼(5문제), 단어장에서는 기본 10문제."""
        items = vocab.load(self._services.store)["items"]
        if len(items) < rules.QUIZ_MIN_ITEMS:
            return {"questions": [], "reason": "단어장에 표현이 2개 이상 있어야 퀴즈를 낼 수 있어요."}
        try:
            size = max(1, min(rules.QUIZ_SIZE, int(size))) if size else rules.QUIZ_SIZE
        except (TypeError, ValueError):
            size = rules.QUIZ_SIZE
        qs = quiz.build(items, self._now(), random.Random(), size)
        return {"questions": qs, "reason": "" if qs else "퀴즈로 낼 수 있는 표현이 아직 없어요."}

    def quiz_answer(self, item_id: str, correct: bool) -> dict:
        r = vocab.record_quiz(self._services.store, str(item_id), bool(correct), self._now())
        if not r:
            return {"error": "이 표현을 찾지 못했어요."}
        try:   # '일일 퀴즈' 퀘스트
            self._rank_load()
            rank.record_quiz(self._services.store, self._today(), bool(correct))
            live = self._conv.session.seconds if self._conv else 0
            self._rank_refresh(live_seconds=live)
        except Exception:
            traceback.print_exc()
        return r

    # ----- 사전 (6-2) -----
    def dict_home(self) -> dict:
        """최근 검색과 이름표 (빠르게). 오늘의 표현은 dict_today로 따로 (AI를 부를 수 있어 느릴 수 있다)."""
        return {"recent": self._dict.recent(), "labels": {
            "stages": expressions.STAGE_KO, "scope": expressions.SCOPE_KO, "stage_goal": expressions.STAGE_GOAL}}

    def dict_today(self) -> dict:
        """오늘의 표현: 하루 한 번 Gemini가 지금 단계에 맞춰 고른다. 키가 없거나 실패하면 기본 목록에서."""
        llm = self._llm.get() if self._services.settings.api_key else None
        stage = self._stage()
        try:
            return expressions.daily_expression(self._services.store, llm, self._today(), stage)
        except Exception:
            traceback.print_exc()
            return {**expressions.today_expression(self._today(), stage), "source": "list"}

    def _my_sentences(self, text: str, limit: int = 2) -> list[dict]:
        out = []
        for sess in reversed(self._services.store.list_sessions()):
            for m in sess.messages:
                if m.role == "user" and vocab.uses(m.text, text):
                    out.append({"text": m.text, "date_label": short_date(sess.date),
                                "mode_label": mode_label(sess.mode), "session_id": sess.id})
                    if len(out) >= limit:
                        return out
        return out

    def dict_search(self, query: str, direction: str = "en") -> dict:
        """영한(en): 한 표현의 뜻·예문·사용 범위·내 대화 속 문장. 한영(ko): 상황별 영어 표현 2~3개."""
        query = " ".join((query or "").split())
        if not query or len(query) > 80:
            return {"error": "찾을 말을 입력해 주세요."}
        llm = self._llm.get() if self._services.settings.api_key else None
        names = {vocab.norm(t["text"]) for t in vocab.terms(self._services.store)}
        try:
            if direction == "ko":
                r = self._dict.ko_to_en(llm, query)
                for o in r.get("options", []):
                    o["in_vocab"] = vocab.norm(o["text"]) in names
            else:
                r = self._dict.entry(llm, query)
                r["in_vocab"] = vocab.norm(r["headword"]) in names or vocab.norm(query) in names
                r["mine"] = self._my_sentences(r["headword"])
                known = expressions.find(r["headword"])
                if known:
                    r.setdefault("freshness", known["freshness"])
                    r.setdefault("region", known["region"])
                if r.get("ai_error") and not r.get("senses") and not r.get("definitions"):
                    r["error"], r["retry"] = r["ai_error"], True   # 보여 줄 뜻이 하나도 없으면 AI 실패를 알린다
                elif not r.get("found") and not r.get("ai_error"):
                    r["error"] = "사전에서 찾지 못했어요. 철자를 확인해 주세요."
                elif not r.get("found"):
                    r["error"], r["retry"] = r["ai_error"], True
        except Exception:
            traceback.print_exc()
            return {"error": OTHER_FAIL}
        if not r.get("error"):
            self._dict.add_recent(query, "ko" if direction == "ko" else "en")
        r["direction"] = "ko" if direction == "ko" else "en"
        return r

    def mini_dict(self, text: str, sentence: str = "") -> dict:
        """단어(또는 드래그한 구) 뜻. 키가 없거나 연결이 안 되면 찾을 수 있는 것만."""
        text = (text or "").strip()
        if not text or len(text) > 80:
            return {"error": "찾을 단어를 다시 골라 주세요."}
        llm = self._llm.get() if self._services.settings.api_key else None
        try:
            entry = self._dict.lookup(llm, text, (sentence or "")[:400])
        except Exception:
            traceback.print_exc()
            return {"error": OTHER_FAIL}
        found = next((t for t in vocab.terms(self._services.store)
                      if vocab.norm(t["text"]) in {vocab.norm(entry["text"]), vocab.norm(entry["lemma"])}), None)
        entry["in_vocab"] = bool(found)
        if not entry["found"]:
            entry["error"] = "뜻을 찾지 못했어요. 인터넷 연결이나 API 키를 확인해 주세요."
        return entry

    # ----- 음성 -----
    def _auto_read(self, text: str) -> None:
        if self._services.speech_enabled and self._services.settings.auto_read:
            threading.Thread(target=self.speak, args=(text,), daemon=True).start()

    def speak(self, text: str, accent: str | None = None) -> dict:
        """accent: 사전의 '미국'·'영국' 발음 버튼 ("us" | "gb"). 없으면 설정한 목소리."""
        if not self._services.speech_enabled:
            return {"error": SPEAK_FAIL}
        from talk.speech import speak

        s = self._services.settings
        voice = s.voice
        if accent in ACCENT_VOICES and not voice.startswith(ACCENT_PREFIX[accent]):
            voice = ACCENT_VOICES[accent]
        try:
            speak(text, voice, s.speed)
        except Exception:
            return {"error": SPEAK_FAIL}
        return {"ok": True}

    def mic_start(self) -> dict:
        if not (self._has_mic and self._transcriber and self._transcriber.ready):
            return {"error": "음성 준비 중이에요"}
        try:
            self._recorder.device = self._services.settings.mic_device
            self._recorder.start()
            self._recording = True
        except Exception:
            return {"error": MIC_FAIL}
        return {"ok": True}

    def mic_stop(self, language: str = "en") -> dict:
        if not self._recording:
            return {"text": ""}
        self._recording = False
        audio = self._recorder.stop()
        if audio.size == 0:
            return {"text": ""}
        try:
            text = self._transcriber.transcribe(audio, "ko" if language == "ko" else "en")
        except Exception:
            return {"error": STT_FAIL}
        return {"text": text} if text else {"error": STT_EMPTY}

    # ----- 일일 리포트 -----
    def daily_list(self) -> list[dict]:
        return [{"date": d, "title": date_title(d)} for d in daily_dates(self._services.store)]

    def daily_view(self, iso: str | None = None) -> dict | None:
        """일일 리포트 (시안 3-3). iso가 없으면 가장 최근 리포트. 리포트가 하나도 없으면 None."""
        store = self._services.store
        if not iso:
            dates = daily_dates(store)
            if not dates:
                return None
            iso = dates[0]
        out = daily_view.view(store, iso, self._today(), mode_label)
        if out:
            out["title"] = date_title(iso)
            out["repeated"] = [dict(r, first_seen_title=short_date(r["first_seen"])) if r.get("first_seen") else r
                               for r in out["repeated"]]
            out["ai"] = self._ai_view(out["ai"])
        return out

    @staticmethod
    def _ai_view(ai: dict | None) -> dict | None:
        return dict(ai, rec_label=mode_label(ai["rec_mode"])) if ai else None

    def daily_ai(self, iso: str) -> dict:
        """AI 코멘트·내일 추천을 만든다 (처음 볼 때 한 번). {ai} 또는 {error}."""
        if not self._services.settings.api_key:
            return {"error": "Gemini API 키를 넣으면 AI 코멘트를 받을 수 있어요", "need_key": True}
        try:
            ai = daily_view.make_ai(self._llm.get(), self._services.store, iso, mode_label)
        except Exception as exc:
            traceback.print_exc()
            return {"error": _error(exc)}
        return {"ai": self._ai_view(ai)}

    def _daily_ai_later(self, iso: str) -> None:
        """대화를 마친 뒤 뒤에서 AI 코멘트를 미리 만들어 둔다. 실패해도 리포트를 열 때 다시 만든다."""
        if not self.auto_daily_ai or not self._services.settings.api_key:
            return

        def run():
            try:
                daily_view.make_ai(self._llm.get(), self._services.store, iso, mode_label)
            except Exception:
                traceback.print_exc()
        threading.Thread(target=run, daemon=True).start()

    def daily(self, iso: str) -> dict | None:
        report = load_daily(self._services.store, iso) if iso else None
        if not report:
            return None
        return {
            "title": date_title(report["date"]),
            "modes": list(dict.fromkeys(mode_label(x["mode"]) for x in report["sessions"])),
            "topics": list(dict.fromkeys(x["topic"] for x in report["sessions"])),
            "minutes": report["seconds"] // 60,
            "user_messages": report["user_messages"],
            "learned": report["learned"],
            "repeated": [dict(r, first_seen_title=short_date(r["first_seen"])) for r in report["repeated"]],
            "now_correct": report["now_correct"],
        }

    # ----- 주간 평가 -----
    def weekly_list(self) -> list[dict]:
        return [{"week": w, "title": week_label(w, self._today())} for w in weekly_ids(self._services.store)]

    def weekly(self, week: str) -> dict | None:
        data = self._services.store.load_json(f"weekly/{week}.json", None) if week else None
        if not data:
            return None
        scores, reasons = data.get("scores", {}), data.get("reasons", {})
        items = []
        for key, name in SCORED:
            reason = reasons.get(key, "")
            if key == "understanding" and scores.get(key) is None:
                reason = NO_TARGETS
            items.append({"name": name, "score": format_score(scores.get(key)), "text": reason})
        items += [{"name": "부족한 점", "score": "", "text": data.get("weak_points", "")},
                  {"name": "다음 주 방안", "score": "", "text": data.get("next_plan", "")}]
        # 대화 수준은 이제 단(랭크)에서 계산하므로 주간 '레벨 상승' 문구는 보여 주지 않는다 (level_* 값은 파일에 남긴다)
        return {"title": week_label(week, self._today()), "letter": data.get("letter", ""), "items": items,
                "level_up": None}

    # ----- 기록 -----
    def sessions(self) -> list[dict]:
        out = []
        for x in reversed([x for x in self._services.store.list_sessions() if x.messages]):
            t = datetime.fromisoformat(x.started)
            out.append({"id": x.id, "title": f"{t.month}월 {t.day}일 {t:%H:%M}",
                        "mode_label": mode_label(x.mode), "topic": x.topic,
                        "minutes": x.seconds // 60})
        return out

    def session(self, sid: str) -> dict | None:
        try:
            x = self._services.store.load_session(sid)
        except (OSError, ValueError, TypeError, KeyError):
            return None
        return {"id": x.id, "messages": [m.to_dict() for m in x.messages]}

    # ----- 설정 -----
    def settings(self) -> dict:
        s = self._services.settings
        mics = self._mics()
        profile = load_profile(self._services.store)
        active = next((x["name"] for x in profile.presets if x["id"] == profile.active_preset), None) if profile else None
        models = list(dict.fromkeys([DEFAULT_MODEL, s.model, *self._models]))
        return {
            "values": dict(asdict(s), speed=speed_value(s.speed)),
            "voices": [{"label": k, "value": v} for k, v in VOICES.items()],
            "speed_range": {"min": MIN_SPEED, "max": MAX_SPEED, "step": 0.05},
            "mics": [{"label": k, "value": v} for k, v in mics.items()],
            "models": [{"value": m, "label": m + (" (기본)" if m == DEFAULT_MODEL else "")} for m in models],
            "goal_options": GOAL_OPTIONS,
            "key_help_url": KEY_HELP_URL,
            "profile_summary": ((profile.name or "이름 없음") + (f" · {active}" if active else "")) if profile else None,
            "speech": self._services.speech_enabled,
        }

    def test_connection(self, api_key: str, model: str) -> dict:
        """입력한 키로 모델 목록을 받아 본다(토큰을 쓰지 않음). 키는 저장하지 않는다."""
        api_key, model = (api_key or "").strip(), (model or "").strip()
        try:
            models = self._model_lister(api_key)
        except LLMError as exc:
            return {"ok": False, "message": exc.message_ko}
        except Exception:
            return {"ok": False, "message": OTHER_FAIL}
        self._models = models
        if model and models and model not in models:
            return {"ok": True, "warning": True, "models": models,
                    "message": f"연결됐어요. 다만 '{model}' 모델은 이 키로 쓸 수 없어요. 목록에서 골라 주세요."}
        return {"ok": True, "models": models, "message": "연결됨 · 키는 이 기기에만 저장돼요"}

    def _mics(self) -> dict[str, int]:
        if not self._services.speech_enabled:
            return {}
        from talk.speech import list_input_devices

        return {f"{i}: {name}": i for i, name in list_input_devices()}

    def set_theme(self, theme: str) -> dict:
        """테마는 고르는 즉시 저장한다(다음 실행에도 유지)."""
        if theme not in THEMES:
            return {"error": "알 수 없는 테마예요"}
        self._save(replace(self._services.settings, theme=theme))
        return {"theme": theme}

    def save_settings(self, values: dict) -> dict:
        s = self._services.settings
        values = values or {}
        try:
            goal = max(1, int(str(values.get("daily_goal_min", s.daily_goal_min)).strip()))
        except ValueError:
            goal = s.daily_goal_min
        voice = values.get("voice", s.voice)
        speed = values.get("speed", s.speed)
        if isinstance(speed, (int, float)) and not isinstance(speed, bool):
            speed = round(speed_value(speed), 2)
        elif speed not in ("slow", "normal", "native"):
            speed = s.speed
        mic = values.get("mic_device", s.mic_device)
        new = replace(
            s,
            api_key=str(values.get("api_key", s.api_key)).strip(),
            model=str(values.get("model", "")).strip() or s.model,
            daily_goal_min=goal,
            voice=voice if voice in VOICES.values() else s.voice,
            speed=speed,
            auto_read=bool(values.get("auto_read", s.auto_read)),
            mic_device=mic if isinstance(mic, int) and mic in self._mics().values() else None,
        )
        self._save(new)
        return {"ok": True, "values": asdict(new)}

    # ----- 프로필 -----
    def profile(self) -> dict:
        p = load_profile(self._services.store)
        return {
            "exists": p is not None,
            "values": asdict(p or Profile()),
            "daily_goal_min": self._services.settings.daily_goal_min,
            "levels": [{"id": k, "name": n, "sub": sub} for k, (n, sub) in LEVELS.items()],
            "goal_choices": GOAL_CHOICES,
            "goal_options": GOAL_OPTIONS,
        }

    def _profile_from(self, values: dict) -> Profile:
        old = load_profile(self._services.store) or Profile()
        p = Profile(name=values.get("name", old.name), level=values.get("level", old.level),
                    goals=values.get("goals", old.goals), interests=values.get("interests", old.interests),
                    presets=old.presets, active_preset=old.active_preset)
        goal = values.get("daily_goal_min")
        if isinstance(goal, int) and not isinstance(goal, bool) and 1 <= goal <= 600:
            self._save(replace(self._services.settings, daily_goal_min=goal))
        return p

    def save_profile(self, values: dict) -> dict:
        save_profile(self._services.store, self._profile_from(values or {}))
        return self.profile()

    def save_preset(self, values: dict, name: str) -> dict:
        p = self._profile_from(values or {})
        save_preset(p, name, self._services.settings.daily_goal_min)
        save_profile(self._services.store, p)
        return self.profile()

    def _edit_presets(self, fn) -> dict:
        p = load_profile(self._services.store)
        if p is None:
            return self.profile()
        try:
            goal = fn(p)
        except KeyError:
            return self.profile()
        if isinstance(goal, int):
            self._save(replace(self._services.settings, daily_goal_min=goal))
        save_profile(self._services.store, p)
        return self.profile()

    def apply_preset(self, preset_id: str) -> dict:
        return self._edit_presets(lambda p: apply_preset(p, preset_id))

    def rename_preset(self, preset_id: str, name: str) -> dict:
        return self._edit_presets(lambda p: rename_preset(p, preset_id, name))

    def delete_preset(self, preset_id: str) -> dict:
        return self._edit_presets(lambda p: delete_preset(p, preset_id))

    def _save(self, new) -> None:
        self._services.settings = new
        save_settings(new, self._services.settings_path)
