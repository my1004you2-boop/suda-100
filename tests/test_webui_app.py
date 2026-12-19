"""앱 창 실행 설정: 화면용 내부 웹 서버 번호."""

import socket

from talk.webui import app

# Chromium이 막는 번호 가운데 1023 위쪽 (net/base/port_util.cc). 가장 큰 것이 10080.
CHROMIUM_BLOCKED = {1719, 1720, 1723, 2049, 3659, 4045, 5060, 5061, 6000, 6566, 6665, 6666, 6667, 6668, 6669,
                    6679, 6697, 10080}


def test_free_port_is_usable_and_never_a_blocked_port():
    for _ in range(50):
        port = app.free_port()
        assert port not in CHROMIUM_BLOCKED and port > max(CHROMIUM_BLOCKED)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))   # 실제로 비어 있다
