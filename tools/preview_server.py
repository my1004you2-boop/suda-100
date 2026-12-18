"""화면 미리보기용 서버: 앱 창 없이 브라우저에서 화면을 본다(시안 비교 스크린샷용).

    python tools/preview_server.py <데이터 폴더> [포트]
    → http://127.0.0.1:8765/index.html?preview#/home

AI는 부르지 않는다(가짜 응답). 데이터 폴더는 꼭 복사본을 쓴다: 대화를 시작하면 그 폴더에 기록이 생긴다.
"""

import json
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from talk.config import Settings, load_settings  # noqa: E402
from talk.llm import FakeLLM  # noqa: E402
from talk.services import Services  # noqa: E402
from talk.store import Store  # noqa: E402
from talk.webui.api import Api  # noqa: E402

STATIC = ROOT / "talk" / "webui" / "static"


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
    opening = {"reply": "Hi! How was your weekend? Did you do anything fun?",
               "reply_ko": "안녕하세요! 주말 어땠어요? 재미있는 거 했어요?"}
    services = Services(store=Store(data), settings=settings, llm_factory=lambda s: FakeLLM([opening] * 50),
                        speech_enabled=False, run_startup=False, settings_path=settings_path)
    Handler.api = Api(services)
    server = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(STATIC)))
    print(f"http://127.0.0.1:{port}/index.html?preview#/home", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
