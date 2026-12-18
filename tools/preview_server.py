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
from talk.dictionary import EXPLAIN_SCHEMA  # noqa: E402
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


class PreviewLLM:
    """응답 모양(스키마)에 맞춰 정해진 가짜 답을 준다."""
    model = "preview"

    def generate_json(self, system, history, schema):
        if schema is OPENING_SCHEMA:
            return OPENING
        if schema is EXPLAIN_SCHEMA:
            word = history[-1][1].split("\n")[0].removeprefix("Word: ")
            return {**EXPLAIN, "lemma": word} if word != "crowded" else EXPLAIN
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
