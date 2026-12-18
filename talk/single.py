"""앱을 한 번만 켜기. 이미 켜져 있으면 그 창을 앞으로 가져온다."""

from talk.config import APP_NAME

_mutex = None


def already_running(name: str = "Local\\HoehwaApp") -> bool:
    """이미 켜져 있으면 그 창을 앞으로 가져오고 True. (눈치백단타이머에서 여러 번 눌러도 창은 하나)"""
    import ctypes

    global _mutex
    _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, name)
    if ctypes.windll.kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
        return False
    hwnd = ctypes.windll.user32.FindWindowW(None, APP_NAME)
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        ctypes.windll.user32.SetForegroundWindow(hwnd)
    return True
