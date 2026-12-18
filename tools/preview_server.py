"""화면 미리보기용 서버: 앱 창 없이 브라우저에서 화면을 본다(시안 비교 스크린샷용).

    python tools/preview_server.py <데이터 폴더> [포트]
    → http://127.0.0.1:8765/index.html?preview#/home

AI와 인터넷 사전은 부르지 않는다(가짜 응답). 데이터 폴더는 꼭 복사본을 쓴다: 대화를 시작하면 그 폴더에 기록이 생긴다.
"""

import json
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from talk.config import Settings, load_settings  # noqa: E402
from talk.daily_view import AI_SCHEMA as DAILY_AI_SCHEMA  # noqa: E402
from talk.dictionary import ENTRY_SCHEMA, EXPLAIN_SCHEMA, KO_SCHEMA  # noqa: E402
from talk.expressions import DAILY_SCHEMA, EXPRESSIONS  # noqa: E402
from talk.prompts import OPENING_SCHEMA  # noqa: E402
from talk.services import Services  # noqa: E402
from talk.store import Store  # noqa: E402
from talk.webui.api import Api  # noqa: E402

STATIC = ROOT / "talk" / "webui" / "static"


OPENING = {"reply": "Hi! How was your weekend? Did you do anything fun?",
           "reply_ko": "안녕하세요! 주말 어땠어요? 재미있는 거 했어요?"}
TURN = {
    "reply": "That sounds lovely! Chicken by the river is a classic. Was it crowded?",
    "reply_ko": "좋았겠다! 강가에서 치킨은 국룰이지. 사람 많았어?",
    "correction": {"native": "I went to the Han River with a friend and had some chicken.",
                   "why_ko": "지난 일이라 과거형(went), 음식은 eat보다 have를 자주 써요",
                   "extend": None, "alt": "My friend and I had a chicken picnic by the Han River."},
    "help_ko": None, "help_expr": None, "user_asked_question": False, "user_led": True,
    "mistakes": [
        {"key": "go_past_tense", "original": "go", "native": "went", "area": "grammar", "error_type": "tense",
         "expr": "went", "meaning_ko": "갔다 (go의 과거)", "stage": None},
        {"key": "have_food", "original": "eat chicken", "native": "had some chicken", "area": "expression",
         "error_type": "verb_choice", "expr": "have (food)", "meaning_ko": "(음식을) 먹다", "stage": "colloquial"}],
    "targets_used_correctly": [],
}
EXPLAIN = {"lemma": "crowded", "pos": "adjective", "meaning_ko": "붐비는, 사람이 많은",
           "context_ko": "\"(한강에) 사람 많았어요?\"라고 묻는 말이에요", "stage": None}


ENTRY = {
    "found": True, "headword": "follow up on", "pos": "phrasal verb", "stage": "colloquial",
    "usage_scope": {"friend": "ok", "work": "ok", "formal": "caution"},
    "senses": [{"meaning_ko": "(일·문제를) 후속 조치하다, 이어서 처리하다",
                "example_en": "I'll follow up on the schedule tomorrow.", "example_ko": "내일 일정 건은 제가 이어서 챙길게요."},
               {"meaning_ko": "(연락·질문을) 다시 확인하다", "example_en": "Just following up on my last email.",
                "example_ko": "지난번 메일 관련해서 다시 연락드려요."}],
    "common_mistake": {"wrong": "follow up the schedule", "right": "follow up on the schedule"},
    "similar": [{"text": "check in on", "meaning_ko": "진행 상황을 가볍게 확인"},
                {"text": "get back to", "meaning_ko": "나중에 답을 주다"}, {"text": "look into", "meaning_ko": "알아보다, 조사하다"}],
}
KO = {"options": [
    {"text": "make plans", "situation": "일상", "desc_ko": "친구와 놀 약속 · 일상", "example_en": "Let's make plans for Saturday.",
     "natural": True, "stage": "colloquial"},
    {"text": "set up a meeting", "situation": "비즈니스", "desc_ko": "회의·미팅 일정 · 업무",
     "example_en": "Can we set up a meeting next week?", "natural": False, "stage": None},
    {"text": "make an appointment", "situation": "예약", "desc_ko": "병원·미용실 등 예약",
     "example_en": "I made an appointment with my dentist.", "natural": False, "stage": None}],
    "practice_ko": "AI 친구와 주말 약속을 잡아 보세요"}

DAILY_AI = {"comment": "주말 이야기를 길게 이어 간 점이 좋았어요. 지난 일을 말할 때 아직 현재형이 나와요. "
                       "내일은 과거형 동사를 의식하면서 어제 한 일을 이야기해 보세요.",
            "focus": "과거형 동사", "rec_mode": "verb", "rec_text": "과거형으로 어제 한 일 말하기", "rec_minutes": 5}


class PreviewLLM:
    """응답 모양(스키마)에 맞춰 정해진 가짜 답을 준다."""
    model = "preview"

    def generate_json(self, system, history, schema):
        if schema is OPENING_SCHEMA:
            return OPENING
        if schema is EXPLAIN_SCHEMA:
            word = history[-1][1].split("\n")[0].removeprefix("Word: ")
            return {**EXPLAIN, "lemma": word} if word != "crowded" else EXPLAIN
        if schema is ENTRY_SCHEMA:
            return {**ENTRY, "headword": history[-1][1]} if history[-1][1] != "follow up on" else ENTRY
        if schema is KO_SCHEMA:
            return KO
        if schema is DAILY_AI_SCHEMA:
            return DAILY_AI
        if schema is DAILY_SCHEMA:
            return EXPRESSIONS[8]
        if "mistakes" in schema.get("properties", {}):
            return TURN
        return {"topic_summary": "Weekend at the Han River.", "new_facts": []}


def fake_free(word):
    return {"word": word, "ipa": "/ˈkraʊdɪd/" if word == "crowded" else "", "meanings": []}


class Handler(SimpleHTTPRequestHandler):
    api: Api

    def do_POST(self):
        name = self.path.removeprefix("/api/")
        method = getattr(self.api, name, None)
        if name.startswith("_") or not callable(method):
            self.send_error(404)
            return
        args = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"[]")
        body = json.dumps(method(*args), ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main() -> None:
    data = Path(sys.argv[1])
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
    settings_path = data / "preview_settings.json"
    settings = load_settings(settings_path) if settings_path.exists() else Settings(api_key="preview")
    llm = PreviewLLM()
    services = Services(store=Store(data), settings=settings, llm_factory=lambda s: llm,
                        speech_enabled=False, run_startup=False, settings_path=settings_path)
    Handler.api = Api(services)
    Handler.api._dict._fetch = fake_free   # 미리보기는 인터넷 사전도 부르지 않는다
    server = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(STATIC)))
    print(f"http://127.0.0.1:{port}/index.html?preview#/home", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
