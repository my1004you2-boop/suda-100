"""대화 엔진: AI 첫 마디, 턴 주고받기, 세션 저장."""

import threading
from datetime import date, datetime

from talk.llm import BROKEN_MSG, LLM, LLMError
from talk.models import Correction, DayPlan, Message, Mistake, Session, TurnResult
from talk.prompts import (AREA_FALLBACK, AREAS, ERROR_TYPES, OPENING_SCHEMA, STAGES, PROMPT_VERSION, TURN_SCHEMA, build_system_prompt,
                          opening_instruction)
from talk.store import Store, new_session_id

LONG_ABSENCE_DAYS = 3
VOICE_HINT = "\n[This message came from speech recognition and may contain recognition errors.]"
SAVE_EVERY_SECONDS = 30
MAX_PRACTICE = 8   # '이 표현들로 대화하기'로 한 번에 연습할 표현 수


def _area(raw) -> str:
    a = str(raw or "").strip().lower()
    return a if a in AREAS else AREA_FALLBACK


def _mistake(m: dict) -> Mistake:
    et = str(m.get("error_type") or "").strip().lower()
    stage = m.get("stage")
    return Mistake(m["key"], m["original"], m["native"], _area(m["area"]), bool(m.get("voice_sensitive")),
                   error_type=et if et in ERROR_TYPES else ("other" if et else ""),
                   expr=str(m.get("expr") or "").strip(), meaning_ko=str(m.get("meaning_ko") or "").strip(),
                   stage=stage if stage in STAGES else None)


def _parse_turn(data: dict) -> TurnResult:
    reply = data.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        raise LLMError(BROKEN_MSG)
    try:
        corr = data.get("correction")
        return TurnResult(
            reply=reply.strip(),
            reply_ko=data.get("reply_ko") or None,
            correction=Correction(corr["native"], corr["why_ko"], corr.get("extend") or None,
                                  corr.get("alt") or None) if corr else None,
            help_ko=data.get("help_ko") or None,
            help_expr=data.get("help_expr") or None,
            user_asked_question=bool(data.get("user_asked_question")),
            user_led=bool(data.get("user_led")),
            mistakes=[_mistake(m) for m in data.get("mistakes") or []],
            targets_used_correctly=[str(k) for k in data.get("targets_used_correctly") or []],
        )
    except (KeyError, TypeError) as exc:
        raise LLMError(BROKEN_MSG) from exc


class Conversation:
    def __init__(self, llm: LLM, store: Store, plan: DayPlan, mode: str, memory: dict, now=datetime.now,
                 level: float = 1.0, profile: dict | None = None, practice: list[str] | None = None,
                 stage: str | None = None, mix: dict | None = None, mission: dict | None = None,
                 persona: dict | None = None, prior: list[Message] | None = None):
        """prior: 다른 날 남겨 둔 대화를 이어 갈 때의 지난 말 (AI에게 보여 주기만 하고 이 세션에는 저장하지 않는다)."""
        self.level = level
        self.stage, self.mix = stage, mix
        self.mission = mission   # 승급전: {title, role_en, expressions}
        self.persona = persona   # 커스텀 페르소나 (mode = "custom")
        self.profile = profile
        self.practice = [p.strip() for p in practice or [] if p and p.strip()][:MAX_PRACTICE]
        self.llm, self.store, self.plan, self.mode, self.memory, self.now = llm, store, plan, mode, memory, now
        started = now()
        self.session = Session(
            id=new_session_id(started), date=started.date().isoformat(), mode=mode,
            topic=(f"{persona['name']} · {persona['who']}") if persona else
            ("승급전 · " + mission["title"]) if mission else
            ("표현 연습 · " + ", ".join(self.practice[:3])) if self.practice else plan.topics.get(mode, ""),
            style=plan.style, practice=list(self.practice), started=started.isoformat(timespec="seconds"),
            persona=dict(persona) if persona else None,
            seconds=0, model=getattr(llm, "model", ""), prompt_version=PROMPT_VERSION,
        )
        self.prior = list(prior or [])
        self.prior_date: str | None = None   # 지난 말을 한 날 (화면 표시용)
        self.discarded = False
        self._lock = threading.Lock()

    def discard(self) -> None:
        """버려진 대화. 늦게 도착한 AI 답장이 세션 파일을 다시 만들지 않게 한다."""
        self.discarded = True

    def _system(self) -> str:
        return build_system_prompt(self.mode, self.plan, self.memory, self._question_streak(), self.level,
                                   self.profile, self.practice, self.stage, self.mix, self.mission, self.persona)

    def _question_streak(self) -> int:
        n = 0
        for m in reversed([m for m in self.session.messages if m.role == "ai"]):
            if not m.text.rstrip().endswith("?"):
                break
            n += 1
        return n

    def _history(self) -> list[tuple[str, str]]:
        out = []
        for m in self.prior + self.session.messages:
            text = m.text + (VOICE_HINT if m.via_voice else "")
            out.append(("model" if m.role == "ai" else "user", text))
        return out

    def _absence_days(self) -> int | None:
        past = [s for s in self.store.list_sessions() if s.id != self.session.id and s.messages]
        if not past:
            return None
        days = (date.fromisoformat(self.session.date) - date.fromisoformat(past[-1].date)).days
        return days if days > LONG_ABSENCE_DAYS else None

    def first_line(self) -> tuple[str, str | None]:
        """AI의 첫마디(영어, 한국어 번역)를 만든다. 대화에는 넣지 않는다 (커스텀 미리보기에도 쓴다)."""
        history = []
        if self.prior:   # 이어서 하기: 지난 대화를 보여 주고, 다시 온 사람을 맞으며 하던 이야기로 돌아간다
            system = self._system() + "\n\nThe learner has come back to continue the conversation above after a " \
                "break. Welcome them back in one short line and pick up right where you left off (stay in " \
                "character if you have a role). reply_ko = its natural Korean translation."
            history = self._history() + [("user", "[I'm back. Let's continue.]")]
        elif self.mission or self.persona:   # 승급전·커스텀은 역할대로 먼저 말을 건다
            system = self._system() + "\n\nStart the scene now, in character, with your first line (reply, and " \
                "reply_ko = its natural Korean translation)."
        else:
            system = self._system() + "\n\n" + opening_instruction(self._absence_days(), self.plan.style)
        data = self.llm.generate_json(system, history, OPENING_SCHEMA)
        text = data.get("reply")
        if not isinstance(text, str) or not text.strip():
            raise LLMError(BROKEN_MSG)
        return text.strip(), data.get("reply_ko") or None

    def opening(self) -> str:
        text, ko = self.first_line()
        data = {"reply_ko": ko}
        with self._lock:
            if self.discarded:
                return text.strip()
            self.session.messages.append(Message("ai", text.strip(), self._ts(),
                                                 translation_ko=data.get("reply_ko") or None))
            self.store.save_session(self.session)
        return text.strip()

    def seed_opening(self, text: str, translation_ko: str | None = None) -> None:
        """미리보기로 이미 받은 첫마디를 그대로 쓴다 (AI를 한 번 덜 부른다)."""
        with self._lock:
            if self.session.messages or self.discarded:
                return
            self.session.messages.append(Message("ai", text.strip(), self._ts(), translation_ko=translation_ko or None))
            self.store.save_session(self.session)

    def send(self, text: str, via_voice: bool = False) -> TurnResult:
        user = Message("user", text, self._ts(), via_voice=via_voice)
        history = self._history() + [("user", text + (VOICE_HINT if via_voice else ""))]
        result = _parse_turn(self.llm.generate_json(self._system(), history, TURN_SCHEMA))
        user.correction, user.help_ko = result.correction, result.help_ko
        with self._lock:
            if self.discarded:
                return result
            self.session.messages += [user, Message("ai", result.reply, self._ts(), translation_ko=result.reply_ko)]
            self.session.turns.append(result)
            self.store.save_session(self.session)
        return result

    def add_seconds(self, n: int) -> None:
        with self._lock:
            self.session.seconds += n
            if self.session.seconds % SAVE_EVERY_SECONDS < n and not self.discarded:
                self.store.save_session(self.session)

    def _ts(self) -> str:
        return self.now().isoformat(timespec="seconds")
