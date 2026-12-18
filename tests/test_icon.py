"""앱 아이콘: 창·바로가기가 같은 파일을 쓰고, 작은 크기부터 큰 크기까지 들어 있다."""

import struct

from talk import shortcut
from talk.webui import app


def ico_sizes(path) -> set[int]:
    data = path.read_bytes()
    _, kind, count = struct.unpack_from("<HHH", data, 0)
    assert kind == 1   # 1 = 아이콘
    return {(data[6 + 16 * i] or 256) for i in range(count)}   # 0은 256px


def test_window_and_shortcut_share_icon_with_all_sizes():
    assert app.ICON == shortcut.ICON and app.ICON.exists()
    assert {16, 24, 32, 48, 256} <= ico_sizes(app.ICON)
