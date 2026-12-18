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


def test_icon_images_are_intact_and_windows_can_load_it(tmp_path):
    data = app.ICON.read_bytes()
    count = struct.unpack_from("<H", data, 4)[0]
    for i in range(count):
        size, offset = struct.unpack_from("<II", data, 6 + 16 * i + 8)
        assert offset + size <= len(data)
        img = data[offset:offset + size]
        assert img[:8] == b"\x89PNG\r\n\x1a\n" or struct.unpack_from("<I", img)[0] == 40   # PNG 또는 BMP
    assert app.icon_ok(app.ICON)
    broken = tmp_path / "broken.ico"
    broken.write_bytes(data.replace(b"\r\n", b"\n"))   # 줄 끝 변환으로 망가진 파일
    assert not app.icon_ok(broken)
