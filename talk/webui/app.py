"""수다백단 앱 창(pywebview). 화면은 static/의 HTML·CSS·JS, 일은 Api(talk/webui/api.py)가 한다."""

import socket
import threading
from pathlib import Path

from talk.config import APP_NAME, DATA_DIR, load_settings
from talk.llm import GeminiLLM
from talk.services import Services
from talk.single import already_running
from talk.store import Store
from talk.webui.api import Api

STATIC = Path(__file__).resolve().parent / "static"
ICON = Path(__file__).resolve().parents[2] / "assets" / "suda100.ico"   # tools/make_icon.py로 그린다
# 작업 표시줄에서 '파이썬'이 아니라 수다백단 아이콘으로 따로 보이게 하는 이름
APP_ID = "Suda100.App"
# 창이 뜨는 순간 흰 화면이 번쩍이지 않게, 테마의 --bg 색으로 창 바탕을 칠해 둔다 (tokens.css와 같은 값)
WINDOW_BG = {"light": "#F7F3EA", "dark": "#171B2A"}


def windows_prefers_dark() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def resolved_theme(theme: str) -> str:
    if theme in ("light", "dark"):
        return theme
    return "dark" if windows_prefers_dark() else "light"


def icon_ok(path: Path) -> bool:
    """Windows가 실제로 읽을 수 있는 아이콘인지. 망가진 아이콘을 넘기면 창이 뜨다가 꺼진다."""
    if not path.exists():
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.LoadImageW.restype = ctypes.c_void_p
        handle = user32.LoadImageW(None, str(path), 1, 32, 32, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
    except (AttributeError, OSError):
        return True   # Windows가 아니면 확인하지 않는다
    if not handle:
        return False
    user32.DestroyIcon(ctypes.c_void_p(handle))
    return True


def free_port() -> int:
    """화면용 내부 웹 서버 번호. pywebview는 1023~65535에서 아무 번호나 고르는데, 그중 1719·5060·6667 같은 번호는
    Edge(Chromium)가 보안상 막아서 화면이 안 열린다. 운영체제가 주는 임시 번호(Windows 49152~)는 막힌 번호가 없다."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def set_app_id() -> None:
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        pass   # Windows가 아니면 할 일 없음


def run() -> None:
    if already_running():
        return
    import webview

    set_app_id()
    services = Services(store=Store(DATA_DIR), settings=load_settings(),
                        llm_factory=lambda s: GeminiLLM(s.api_key, s.model))
    api = Api(services)
    try:
        api._setup_speech()
    except Exception:
        services.speech_enabled = False  # 음성 장치가 없어도 채팅은 된다

    window = webview.create_window(
        APP_NAME, url=str(STATIC / "index.html"), js_api=api,
        width=1280, height=860, min_size=(480, 560),
        background_color=WINDOW_BG[resolved_theme(services.settings.theme)],
        text_select=True,
    )
    api._window = window

    started = threading.Event()

    def on_loaded():  # 페이지를 다시 읽어도 시작 정리는 한 번만
        if not started.is_set():
            started.set()
            threading.Thread(target=api._startup_jobs, daemon=True).start()

    window.events.loaded += on_loaded
    webview.start(gui="edgechromium", http_server=True, http_port=free_port(), icon=str(ICON) if icon_ok(ICON) else None)
