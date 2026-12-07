"""按稳定应用身份激活一个正在运行的窗口。

按键映射里的「切换到指定应用」用这里的实现。目标只保存可执行文件名
（或规范化后的完整路径）和一个可选的「放映中」提示；窗口标题、文档名、
PID 都不是长期身份，因此 Office/WPS 打开不同文件、同一应用有多个进程时
仍然按进程名/应用族命中。PPT 放映用窗口类名/样式识别，不读文件名。
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence

from . import key_mapping, running_apps_windows

logger = logging.getLogger(__name__)

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_SW_SHOW = 5
_SW_RESTORE = 9
_GWL_STYLE = -16
_WS_CAPTION = 0x00C00000
_SM_CXSCREEN = 0
_SM_CYSCREEN = 1
_FLASHW_ALL = 0x00000003
_FLASHW_TIMERNOFG = 0x0000000C

# 同一产品族的不同进程归一：WPS/Office 的多文档窗口可能由不同进程承载，
# 但「用户认定的软件」是这一整个族。未列出的程序按进程名自身成一族。
_APPLICATION_FAMILIES = {
    "winword.exe": "microsoft-word",
    "excel.exe": "microsoft-excel",
    "powerpnt.exe": "microsoft-powerpoint",
    "wps.exe": "wps-writer",
    "et.exe": "wps-spreadsheet",
    "wpp.exe": "wps-presentation",
    "wpspdf.exe": "wps-pdf",
}

_FAMILY_NAMES = {
    "microsoft-word": "Microsoft Word",
    "microsoft-excel": "Microsoft Excel",
    "microsoft-powerpoint": "Microsoft PowerPoint",
    "wps-writer": "WPS 文字",
    "wps-spreadsheet": "WPS 表格",
    "wps-presentation": "WPS 演示",
    "wps-pdf": "WPS PDF",
}

_PRESENTATION_FAMILIES = frozenset(
    {"microsoft-powerpoint", "wps-presentation"}
)

# PowerPoint 放映窗口的类名是 pwrap；其它名字覆盖常见放映容器实现。不把
# wpp/PPTFrameClass 这类普通文档窗口类名算进去，否则会误切到编辑窗口。
_SLIDESHOW_CLASS_NAMES = frozenset(
    {"pwrap", "pptshowclass", "pptshowwindow", "slideshowwindow", "wpsslideshow"}
)
_SLIDESHOW_CLASS_FRAGMENTS = ("slideshow", "pptshow", "pwrap")
# 这些词只作为「无标题栏演示窗口」的辅助证据，绝不按具体文件名匹配。
_SLIDESHOW_TITLE_MARKERS = ("幻灯片放映", "放映中", "slide show", "presenting")
_FULLSCREEN_AREA_RATIO = 0.7


@dataclass(frozen=True)
class ApplicationWindow:
    """An enumerated top-level window (``hwnd`` order follows Z-order)."""

    hwnd: int
    pid: int
    executable: str
    process: str
    class_name: str
    title: str
    style: int = 0
    area: int = 0
    screen_area: int = 0


def process_name(path: str) -> str:
    return running_apps_windows.process_name_from_path(path)


def application_family(process_or_path: str) -> str:
    """Stable family key for a process name or executable path."""

    name = process_name(process_or_path).casefold()
    if not name:
        return ""
    return _APPLICATION_FAMILIES.get(name, name)


def family_display_name(family: str, executable: str = "") -> str:
    key = str(family or "").casefold()
    named = _FAMILY_NAMES.get(key)
    if named:
        return named
    process = process_name(executable or family)
    if process:
        return running_apps_windows.file_description(executable) or Path(process).stem
    return ""


def is_slideshow_window(window: ApplicationWindow) -> bool:
    """Whether a window is a presentation slideshow, without reading its file name."""

    class_name = str(window.class_name or "").strip().casefold()
    if class_name in _SLIDESHOW_CLASS_NAMES or any(
        fragment in class_name for fragment in _SLIDESHOW_CLASS_FRAGMENTS
    ):
        return True
    if application_family(window.executable) not in _PRESENTATION_FAMILIES:
        return False
    # 放映窗口通常没有标题栏并铺满屏幕。标题文字只在这种情况下作为辅助
    # 证据；普通编辑窗口即使文件名里带 "slide show" 也不会被误判。
    if int(window.style or 0) & _WS_CAPTION:
        return False
    title = str(window.title or "").casefold()
    if any(marker in title for marker in _SLIDESHOW_TITLE_MARKERS):
        return True
    screen_area = max(int(window.screen_area or 0), 1)
    return int(window.area or 0) >= screen_area * _FULLSCREEN_AREA_RATIO


def identity_matches(target: str, executable: str) -> bool:
    """Match a stored application identity against a running process path.

    A full path stays exact; a bare process name matches the normalised
    application family so multiple documents and processes collapse to one
    user-visible application.
    """

    wanted = str(target or "").strip().strip('"')
    if not wanted or not executable:
        return False
    if "/" in wanted or "\\" in wanted:
        return os.path.normcase(os.path.abspath(wanted)) == os.path.normcase(
            os.path.abspath(executable)
        )
    return application_family(wanted) == application_family(executable)


def window_matches(
    window: ApplicationWindow,
    target: str,
    hint: str = "",
) -> bool:
    if not identity_matches(target, window.executable):
        return False
    if key_mapping.normalize_switch_hint(hint) == key_mapping.SWITCH_HINT_SLIDESHOW:
        return is_slideshow_window(window)
    return True


def select_window(
    windows: Iterable[ApplicationWindow],
    target: str,
    hint: str = "",
) -> Optional[ApplicationWindow]:
    """Pick one matching visible window; never fall back to another app."""

    candidates = [
        window
        for window in windows
        if window.hwnd and window_matches(window, target, hint)
    ]
    if not candidates:
        return None
    # EnumWindows is in Z-order (topmost first). Prefer larger slideshow
    # windows when several displays are in use, otherwise keep that order.
    return max(candidates, key=lambda window: int(window.area or 0))


def _query_image_path(kernel32, pid: int) -> str:
    handle = kernel32.OpenProcess(
        _PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
    )
    if not handle:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return buffer.value
    finally:
        kernel32.CloseHandle(handle)


def _window_text(user32, hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(wintypes.HWND(hwnd))
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    if not user32.GetWindowTextW(wintypes.HWND(hwnd), buffer, length + 1):
        return ""
    return buffer.value


def _window_class(user32, hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    if not user32.GetClassNameW(wintypes.HWND(hwnd), buffer, len(buffer)):
        return ""
    return buffer.value


def enumerate_windows() -> tuple[ApplicationWindow, ...]:
    """Enumerate visible top-level windows with their owning process path."""

    if sys.platform != "win32":
        raise OSError("window enumeration is unavailable")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
    ]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    screen_area = max(
        int(user32.GetSystemMetrics(_SM_CXSCREEN)) * int(user32.GetSystemMetrics(_SM_CYSCREEN)),
        1,
    )
    rows: list[ApplicationWindow] = []

    def visit(hwnd, _lparam):
        try:
            handle = wintypes.HWND(hwnd)
            if not user32.IsWindowVisible(handle):
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
            if int(pid.value) == os.getpid():
                return True
            executable = _query_image_path(kernel32, int(pid.value))
            if not executable:
                return True
            class_name = _window_class(user32, hwnd)
            title = _window_text(user32, hwnd)
            if not title and not class_name:
                return True
            rect = wintypes.RECT()
            area = 0
            if user32.GetWindowRect(handle, ctypes.byref(rect)):
                area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
            style = int(user32.GetWindowLongW(handle, _GWL_STYLE) or 0)
            rows.append(
                ApplicationWindow(
                    hwnd=int(hwnd),
                    pid=int(pid.value),
                    executable=executable,
                    process=process_name(executable),
                    class_name=class_name,
                    title=title,
                    style=style,
                    area=area,
                    screen_area=screen_area,
                )
            )
        except (OSError, ValueError):
            return True
        return True

    user32.EnumWindows(callback_type(visit), 0)
    return tuple(rows)


def list_switch_targets(
    *,
    enumerator: Optional[Callable[[], Sequence[ApplicationWindow]]] = None,
) -> list[dict]:
    """Running applications grouped by app family, slideshow state preserved.

    One row per application family: multiple documents and processes collapse
    into one entry, and an active slideshow is preferred as the representative
    window so re-picking the same app keeps the 「放映中」 hint.
    """

    try:
        windows = (enumerator or enumerate_windows)()
    except Exception:  # noqa: BLE001 - enumeration is best effort for the UI
        logger.debug("switch application enumeration failed", exc_info=True)
        return []
    grouped: dict[str, dict] = {}
    for window in windows:
        family = application_family(window.executable)
        if not family:
            continue
        key = family.casefold()
        slideshow = is_slideshow_window(window)
        row = grouped.get(key)
        if row is None or (slideshow and not row["slideshow"]):
            grouped[key] = {
                "family": family,
                "process": window.process,
                "executable": window.executable,
                "name": family_display_name(family, window.executable),
                "title": window.title,
                "slideshow": slideshow,
                "hint": key_mapping.SWITCH_HINT_SLIDESHOW if slideshow else "",
            }
    return list(grouped.values())


def _flash_window(user32, hwnd: int) -> None:
    class FlashWindowInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("hwnd", wintypes.HWND),
            ("dwFlags", wintypes.UINT),
            ("uCount", wintypes.UINT),
            ("dwTimeout", wintypes.UINT),
        ]

    user32.FlashWindowEx.argtypes = [ctypes.POINTER(FlashWindowInfo)]
    user32.FlashWindowEx.restype = wintypes.BOOL
    info = FlashWindowInfo()
    info.cbSize = ctypes.sizeof(FlashWindowInfo)
    info.hwnd = wintypes.HWND(hwnd)
    info.dwFlags = _FLASHW_ALL | _FLASHW_TIMERNOFG
    info.uCount = 5
    user32.FlashWindowEx(ctypes.byref(info))


def activate_window(hwnd: int) -> bool:
    """Restore and foreground one window; flash it if Windows refuses focus."""

    if sys.platform != "win32":
        raise OSError("window activation is unavailable")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    handle = wintypes.HWND(hwnd)
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, _SW_RESTORE)
    else:
        user32.ShowWindow(handle, _SW_SHOW)
    user32.BringWindowToTop(handle)
    if bool(user32.SetForegroundWindow(handle)):
        return True
    # Windows 会限制后台进程抢焦点；闪烁任务栏至少让用户看见目标，不会
    # 静默切到别的程序。
    _flash_window(user32, hwnd)
    return False


def switch_to_application(
    action: key_mapping.ButtonAction,
    *,
    enumerator: Optional[Callable[[], Sequence[ApplicationWindow]]] = None,
    activate: Optional[Callable[[int], bool]] = None,
) -> bool:
    """Activate the configured application; report failure honestly."""

    if action.kind != key_mapping.ActionKind.SWITCH_TO_APPLICATION:
        return False
    try:
        target = key_mapping.normalize_application_target(action.target)
        hint = key_mapping.normalize_switch_hint(action.switch_hint)
    except (TypeError, ValueError):
        logger.warning("switch application action has an invalid target")
        return False
    try:
        windows = (enumerator or enumerate_windows)()
    except Exception:  # noqa: BLE001 - a failed enumeration is not a match
        logger.warning("switch application enumeration failed", exc_info=True)
        return False
    window = select_window(windows, target, hint)
    if window is None:
        logger.warning(
            "switch application target is not running: target=%s hint=%s",
            target,
            hint or "none",
        )
        return False
    try:
        ok = bool((activate or activate_window)(window.hwnd))
    except Exception:  # noqa: BLE001 - the key callback must not crash
        logger.warning("switch application activation failed", exc_info=True)
        return False
    if not ok:
        logger.info("switch application could not take foreground: target=%s", target)
    return ok
