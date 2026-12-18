"""웹 화면(JS)이 부르는 함수들. pywebview가 메서드마다 따로 스레드를 띄워 부르므로 느린 일(AI, 음성)도 여기서 기다린다.

이름이 _로 시작하는 속성은 JS에 보이지 않는다. 돌려주는 값은 모두 JSON으로 바꿀 수 있어야 한다.
"""

import json
import threading
import traceback
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta

from talk.config import APP_NAME, THEMES, save_settings
from talk.conversation import Conversation
from talk.llm import LLMError
from talk.memory import load_memory
from talk.planner import get_plan
from talk.reports import (current_level, daily_dates, finalize_session, format_score, goal_progress, load_daily,
                          week_label, weekly_ids)
from talk.services import LLMCache, Services
from talk.startup import run_startup

MODE_LABELS = {"daily": "☕ 일상 대화", "business": "💼 비즈니스", "verb": "🔤 동사 집중", "pattern": "🧩 표현·문형"}
WEEKDAYS = "월화수목금토일"
LONG_ABSENCE_DAYS = 3

VOICES = {
    "Ava (미국, 여)": "en-US-AvaMultilingualNeural",
    "Andrew (미국, 남)": "en-US-AndrewMultilingualNeural",
    "Emma (미국, 여)": "en-US-EmmaMultilingualNeural",
    "Brian (미국, 남)": "en-US-BrianMultilingualNeural",
    "Sonia (영국, 여)": "en-GB-SoniaNeural",
    "Ryan (영국, 남)": "en-GB-RyanNeural",
}
SPEEDS = {"천천히": "slow", "보통": "normal", "원어민 속도": "native"}
SCORED = [("sincerity", "성실도"), ("willpower", "의지력"), ("speaking", "회화력"), ("understanding", "교정 이해력"),
          ("leadership", "대화 주도력")]
NO_TARGETS = "이번 주는 연습 대상이 없었어요"

SPEAK_FAIL = "음성을 재생하지 못했어요. 인터넷 연결을 확인해 주세요."
MIC_FAIL = "마이크를 열지 못했어요. 설정에서 마이크를 확인해 주세요."
STT_FAIL = "음성을 글자로 바꾸지 못했어요."
STT_EMPTY = "잘 못 알아들었어요. 다시 말해 주세요."
OTHER_FAIL = "잠시 후 다시 시도해 주세요."
NO_KEY = "Gemini API 키를 먼저 넣어 주세요"


def greeting_text(now: datetime) -> str:
    if 5 <= now.hour < 11:
        return "좋은 아침이에요"
    if 11 <= now.hour < 17:
        return "좋은 오후예요"
    return "좋은 저녁이에요"


def date_title(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month}월 {d.day}일 ({WEEKDAYS[d.weekday()]})"


def short_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month}월 {d.day}일"


def _error(exc: Exception) -> str:
    return exc.message_ko if isinstance(exc, LLMError) else OTHER_FAIL


class Api:
    def __init__(self, services: Services, today=date.today, now=datetime.now):
        self._services = services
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
        try:
            built = run_startup(self._llm.get(), s.store, s.settings, active, self._today())
        except Exception:
            traceback.print_exc()
            return
        if built:
            self._banner = "지난주 평가서가 도착했어요"
        self._emit({"type": "startup_done", "weekly": bool(built)})

    # ----- 공통 -----
    def boot(self) -> dict:
        s = self._services.settings
        return {"app_name": APP_NAME, "theme": s.theme, "speech": self._services.speech_enabled,
                "has_mic": self._has_mic, "chat_active": self._conv is not None}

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
        return {
            "greeting": "다시 와서 반가워요" if absent else greeting_text(self._now()),
            "recommended": plan.recommended,
            "selected": picked or plan.recommended,
            "modes": [{"id": m, "label": MODE_LABELS[m], "topic": plan.topics[m]} for m in MODE_LABELS],
            "week": week,
            "goal": {"done": done, "goal": goal},
            "banner": self._banner,
            "chat_active": self._conv is not None,
        }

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
        return {"mode": conv.mode, "mode_label": MODE_LABELS[conv.mode], "topic": conv.session.topic,
                "messages": [m.to_dict() for m in conv.session.messages]}

    def start_chat(self, mode: str) -> dict:
        if not self._services.settings.api_key:
            return {"need_key": True, "error": NO_KEY}
        if mode not in MODE_LABELS:
            mode = "daily"
        with self._lock:
            if self._conv is None:
                store = self._services.store
                plan = get_plan(store, self._today())
                self._conv = Conversation(self._llm.get(), store, plan, mode, load_memory(store),
                                          level=current_level(store))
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
        conv = self._conv
        text = (text or "").strip()
        if conv is None or not text or not conv.session.messages:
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
        return {"messages": [user.to_dict(), ai.to_dict()]}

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
        ready = bool(self._services.speech_enabled and self._has_mic and self._transcriber
                     and self._transcriber.ready)
        return {"done": done, "goal": goal, "mic_ready": ready}

    def end_chat(self) -> dict:
        """대화를 마무리한다. 내가 한 말이 없으면 버리고 홈으로, 있으면 정리한 뒤 일일 리포트로."""
        with self._lock:
            conv, self._conv = self._conv, None
        if conv is None:
            return {"go": "home"}
        store, session = self._services.store, conv.session
        if not any(m.role == "user" for m in session.messages):
            conv.discard()
            store.delete_session(session.id)
            return {"go": "home"}
        try:
            finalize_session(self._llm.get(), store, session)
        except Exception:
            traceback.print_exc()  # 다음에 앱을 켤 때 다시 정리한다
            return {"go": "home"}
        return {"go": "daily"}

    # ----- 음성 -----
    def _auto_read(self, text: str) -> None:
        if self._services.speech_enabled and self._services.settings.auto_read:
            threading.Thread(target=self.speak, args=(text,), daemon=True).start()

    def speak(self, text: str) -> dict:
        if not self._services.speech_enabled:
            return {"error": SPEAK_FAIL}
        from talk.speech import speak

        s = self._services.settings
        try:
            speak(text, s.voice, s.speed)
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

    def mic_stop(self) -> dict:
        if not self._recording:
            return {"text": ""}
        self._recording = False
        audio = self._recorder.stop()
        if audio.size == 0:
            return {"text": ""}
        try:
            text = self._transcriber.transcribe(audio)
        except Exception:
            return {"error": STT_FAIL}
        return {"text": text} if text else {"error": STT_EMPTY}

    # ----- 일일 리포트 -----
    def daily_list(self) -> list[dict]:
        return [{"date": d, "title": date_title(d)} for d in daily_dates(self._services.store)]

    def daily(self, iso: str) -> dict | None:
        report = load_daily(self._services.store, iso) if iso else None
        if not report:
            return None
        return {
            "title": date_title(report["date"]),
            "modes": list(dict.fromkeys(MODE_LABELS.get(x["mode"], x["mode"]) for x in report["sessions"])),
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
        before, after = data.get("level_before"), data.get("level_after")
        level_up = None
        if isinstance(before, (int, float)) and isinstance(after, (int, float)) and after > before:
            level_up = f"다음 주부터 대화가 조금 더 자연스러워져요 (레벨 {before:.1f} → {after:.1f})"
        return {"title": week_label(week, self._today()), "letter": data.get("letter", ""), "items": items,
                "level_up": level_up}

    # ----- 기록 -----
    def sessions(self) -> list[dict]:
        out = []
        for x in reversed([x for x in self._services.store.list_sessions() if x.messages]):
            t = datetime.fromisoformat(x.started)
            out.append({"id": x.id, "title": f"{t.month}월 {t.day}일 {t:%H:%M}",
                        "mode_label": MODE_LABELS.get(x.mode, x.mode), "topic": x.topic,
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
        return {
            "values": asdict(s),
            "voices": [{"label": k, "value": v} for k, v in VOICES.items()],
            "speeds": [{"label": k, "value": v} for k, v in SPEEDS.items()],
            "mics": [{"label": k, "value": v} for k, v in mics.items()],
            "speech": self._services.speech_enabled,
        }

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
        mic = values.get("mic_device", s.mic_device)
        new = replace(
            s,
            api_key=str(values.get("api_key", s.api_key)).strip(),
            model=str(values.get("model", "")).strip() or s.model,
            daily_goal_min=goal,
            voice=voice if voice in VOICES.values() else s.voice,
            speed=speed if speed in SPEEDS.values() else s.speed,
            auto_read=bool(values.get("auto_read", s.auto_read)),
            mic_device=mic if isinstance(mic, int) and mic in self._mics().values() else None,
        )
        self._save(new)
        return {"ok": True, "values": asdict(new)}

    def _save(self, new) -> None:
        self._services.settings = new
        save_settings(new, self._services.settings_path)
