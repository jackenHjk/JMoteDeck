"""录制并重放鼠标路径（移动、左右键点击、延时）。

数据是纯粹的步骤列表，便于配置序列化、编辑与单元测试；Win32 的鼠标读取和
注入只在真正录制/回放时按需加载，不影响其它平台的导入。
"""
from __future__ import annotations

import ctypes
import threading
import time
from typing import Iterable, Optional, Sequence

from . import key_mapping

MAX_MOUSE_MACRO_STEPS = 4096
MAX_STEP_DURATION_MS = 60000
MIN_MOVE_DURATION_MS = 16
# 扩展屏/副屏位于主屏左侧或上方时，Windows 虚拟桌面坐标会是负数。
MIN_COORDINATE = -65535
MAX_COORDINATE = 65535
# 采样噪声阈值：位移平方和不超过该值的平方视为手抖，不单独落盘。
MOUSE_JITTER_THRESHOLD_PX = 3
MAX_RECORD_SECONDS = 30
VK_RCONTROL = 0xA3

MOUSE_MACRO_MOVE = "move"
MOUSE_MACRO_CLICK = "click"
MOUSE_MACRO_DELAY = "delay"
MOUSE_MACRO_STEP_KINDS = frozenset(
    {MOUSE_MACRO_MOVE, MOUSE_MACRO_CLICK, MOUSE_MACRO_DELAY}
)
MOUSE_MACRO_BUTTONS = frozenset({"left", "right"})
_NO_NAME = object()

# 内部使用定长元组，避免可变 dict 混进冻结的 ButtonAction。
# move: (kind, x, y, duration_ms, "")
# click: (kind, 0, 0, 0, button)
# delay: (kind, 0, 0, duration_ms, "")
MouseMacroStep = tuple[str, int, int, int, str]


def _as_int(value: object, name: str) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be an integer") from exc
    return result


def _is_meaningful_move(
    position: tuple[int, int], anchor: tuple[int, int]
) -> bool:
    """位移超过手抖阈值才算真实移动。"""
    delta_x = position[0] - anchor[0]
    delta_y = position[1] - anchor[1]
    return (
        delta_x * delta_x + delta_y * delta_y
        > MOUSE_JITTER_THRESHOLD_PX * MOUSE_JITTER_THRESHOLD_PX
    )


def normalize_steps(raw: object) -> tuple[MouseMacroStep, ...]:
    """校验并归一化步骤列表；任何非法步骤都整体拒绝。"""
    if not isinstance(raw, (list, tuple)):
        raise ValueError("mouse macro steps must be a list")
    if not raw:
        raise ValueError("mouse macro must contain at least one step")
    if len(raw) > MAX_MOUSE_MACRO_STEPS:
        raise ValueError("mouse macro contains too many steps")
    normalized: list[MouseMacroStep] = []
    for item in raw:
        if isinstance(item, dict):
            kind = str(item.get("kind") or "").strip().lower()
            x = _as_int(item.get("x", 0), "x")
            y = _as_int(item.get("y", 0), "y")
            duration = _as_int(item.get("duration_ms", 0), "duration_ms")
            button = str(item.get("button") or "").strip().lower()
        elif isinstance(item, (list, tuple)) and len(item) == 5:
            kind = str(item[0] or "").strip().lower()
            x = _as_int(item[1], "x")
            y = _as_int(item[2], "y")
            duration = _as_int(item[3], "duration_ms")
            button = str(item[4] or "").strip().lower()
        else:
            raise ValueError("invalid mouse macro step")
        if kind not in MOUSE_MACRO_STEP_KINDS:
            raise ValueError("unknown mouse macro step kind")
        if (
            x < MIN_COORDINATE
            or x > MAX_COORDINATE
            or y < MIN_COORDINATE
            or y > MAX_COORDINATE
        ):
            raise ValueError("mouse macro coordinate out of range")
        if duration < 0 or duration > MAX_STEP_DURATION_MS:
            raise ValueError("mouse macro duration out of range")
        if kind == MOUSE_MACRO_MOVE:
            duration = max(duration, MIN_MOVE_DURATION_MS)
            normalized.append((kind, x, y, duration, ""))
        elif kind == MOUSE_MACRO_CLICK:
            if button not in MOUSE_MACRO_BUTTONS:
                raise ValueError("mouse macro click button must be left or right")
            normalized.append((kind, 0, 0, 0, button))
        else:
            if duration <= 0:
                raise ValueError("mouse macro delay must be positive")
            normalized.append((kind, 0, 0, duration, ""))
    return tuple(normalized)


def serialize_steps(steps: Sequence[MouseMacroStep]) -> list[dict]:
    """给配置与编辑弹窗使用的 JSON 友好结构。"""
    result = []
    for step in normalize_steps(steps):
        kind, x, y, duration, button = step
        if kind == MOUSE_MACRO_MOVE:
            result.append({"kind": kind, "x": x, "y": y, "duration_ms": duration})
        elif kind == MOUSE_MACRO_CLICK:
            result.append({"kind": kind, "button": button})
        else:
            result.append({"kind": kind, "duration_ms": duration})
    return result


def describe_steps(steps: Sequence[MouseMacroStep]) -> str:
    """按键页一行摘要，例如「移动 3 · 点击 2 · 延时 1」。"""
    counts = {MOUSE_MACRO_MOVE: 0, MOUSE_MACRO_CLICK: 0, MOUSE_MACRO_DELAY: 0}
    for step in normalize_steps(steps):
        counts[step[0]] += 1
    parts = []
    if counts[MOUSE_MACRO_MOVE]:
        parts.append(f"移动 {counts[MOUSE_MACRO_MOVE]}")
    if counts[MOUSE_MACRO_CLICK]:
        parts.append(f"点击 {counts[MOUSE_MACRO_CLICK]}")
    if counts[MOUSE_MACRO_DELAY]:
        parts.append(f"延时 {counts[MOUSE_MACRO_DELAY]}")
    return " · ".join(parts) or "空"


class MouseMacroRecorder:
    """轮询式录制器：记录过滤掉手抖和静止后的移动点与左右键点击。"""

    _instance: Optional["MouseMacroRecorder"] = None
    _instance_lock = threading.Lock()

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._steps: list[MouseMacroStep] = []
        self._error = ""

    @classmethod
    def shared(cls) -> "MouseMacroRecorder":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    @property
    def recording(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    @property
    def error(self) -> str:
        with self._lock:
            return self._error

    def start(self, interval: float = 0.02) -> bool:
        """开始录制；已有录制在跑时返回 False。"""
        with self._lock:
            if self.recording:
                return False
            self._stop = threading.Event()
            self._steps = []
            self._error = ""
            self._thread = threading.Thread(
                target=self._run,
                args=(max(0.01, min(float(interval), 0.2)),),
                name="motedeck-mouse-macro-recorder",
                daemon=True,
            )
            self._thread.start()
            return True

    def stop(self) -> tuple[MouseMacroStep, ...]:
        """停止录制并返回过滤掉手抖和静止后的完整步骤。"""
        with self._lock:
            self._stop.set()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        with self._lock:
            self._thread = None
            steps = tuple(self._steps)
        if not steps:
            return ()
        try:
            return normalize_steps(steps)
        except ValueError:
            return ()

    def _run(self, interval: float) -> None:
        try:
            import ctypes.wintypes as wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
            user32.GetCursorPos.restype = wintypes.BOOL
            user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
            user32.GetAsyncKeyState.restype = ctypes.c_short

            point = wintypes.POINT()
            started_at = time.monotonic()
            last_activity_at = started_at
            last_recorded_position: Optional[tuple[int, int]] = None
            last_move_at = started_at
            button_down = {"left": False, "right": False}

            while not self._stop.is_set():
                now = time.monotonic()
                if user32.GetAsyncKeyState(VK_RCONTROL) & 0x8000:
                    self._stop.set()
                    break
                if now - started_at >= MAX_RECORD_SECONDS:
                    self._stop.set()
                    break
                if user32.GetCursorPos(ctypes.byref(point)):
                    position = (
                        max(MIN_COORDINATE, min(int(point.x), MAX_COORDINATE)),
                        max(MIN_COORDINATE, min(int(point.y), MAX_COORDINATE)),
                    )
                    # 静止或小幅抖动也算“有活动”，避免点击前因长时间停留
                    # 额外插入延时空记录；停留本身仍只保留首条坐标。
                    last_activity_at = now
                    if last_recorded_position is None:
                        # 开始录制时的鼠标位置本身就是轨迹的第一点。
                        self._append(
                            (
                                MOUSE_MACRO_MOVE,
                                position[0],
                                position[1],
                                MIN_MOVE_DURATION_MS,
                                "",
                            ),
                            now,
                        )
                        last_recorded_position = position
                        last_move_at = now
                    elif _is_meaningful_move(position, last_recorded_position):
                        # 只过滤采样噪声；超过阈值的真实移动仍逐点保留。
                        duration = int((now - last_move_at) * 1000)
                        duration = max(
                            MIN_MOVE_DURATION_MS,
                            min(duration, MAX_STEP_DURATION_MS),
                        )
                        self._append(
                            (
                                MOUSE_MACRO_MOVE,
                                position[0],
                                position[1],
                                duration,
                                "",
                            ),
                            now,
                        )
                        last_recorded_position = position
                        last_move_at = now
                for button, virtual_key in (("left", 0x01), ("right", 0x02)):
                    down = bool(user32.GetAsyncKeyState(virtual_key) & 0x8000)
                    if down and not button_down[button]:
                        self._append_gap(now, last_activity_at)
                        self._append(
                            (MOUSE_MACRO_CLICK, 0, 0, 0, button), now
                        )
                        last_activity_at = now
                    button_down[button] = down
                time.sleep(interval)
        except BaseException as exc:  # noqa: BLE001 - recorder must never crash UI
            with self._lock:
                self._error = f"{type(exc).__name__}: {exc}"

    def _append(self, step: MouseMacroStep, now: float) -> None:
        with self._lock:
            if len(self._steps) >= MAX_MOUSE_MACRO_STEPS:
                self._stop.set()
                return
            self._steps.append(step)

    def _append_gap(self, now: float, last_event_at: float) -> None:
        gap = int((now - last_event_at) * 1000)
        if gap >= 150:
            self._append(
                (MOUSE_MACRO_DELAY, 0, 0, min(gap, MAX_STEP_DURATION_MS), ""),
                now,
            )


def _default_set_cursor(x: int, y: int) -> None:
    if not ctypes.windll.user32.SetCursorPos(int(x), int(y)):
        raise OSError("SetCursorPos failed")


def _default_click(button: str) -> None:
    from . import win32_input

    win32_input.send_mouse_button_click(button)


def replay_steps(
    steps: Iterable[MouseMacroStep],
    *,
    move_to=None,
    click=None,
    sleep=None,
) -> None:
    """按录制顺序回放；注入函数可替换以便测试。"""
    set_cursor = move_to or _default_set_cursor
    send_click = click or _default_click
    wait = sleep or time.sleep
    normalized = normalize_steps(tuple(steps))
    for kind, x, y, duration, button in normalized:
        if kind == MOUSE_MACRO_MOVE:
            start_x, start_y = _current_cursor()
            slices = max(1, duration // 16)
            for index in range(1, slices + 1):
                target_x = round(start_x + (x - start_x) * index / slices)
                target_y = round(start_y + (y - start_y) * index / slices)
                set_cursor(target_x, target_y)
                wait(0.016)
        elif kind == MOUSE_MACRO_CLICK:
            send_click(button)
        else:
            wait(duration / 1000.0)


def _current_cursor() -> tuple[int, int]:
    try:
        import ctypes.wintypes as wintypes

        point = wintypes.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(point)):
            return int(point.x), int(point.y)
    except BaseException:  # noqa: BLE001 - headless tests inject move_to
        pass
    return 0, 0


def action_for_steps(
    steps: Sequence[MouseMacroStep], name: object = _NO_NAME
) -> key_mapping.ButtonAction:
    # 不传 name 时兼容旧的无名称动作；显式传空串表示用户没填名称，必须拒绝。
    mouse_name = "" if name is _NO_NAME else key_mapping.normalize_mouse_macro_name(name)
    return key_mapping.ButtonAction(
        key_mapping.ActionKind.MOUSE_MACRO,
        mouse_steps=normalize_steps(steps),
        mouse_name=mouse_name,
    )


def steps_for_action(action: key_mapping.ButtonAction) -> tuple[MouseMacroStep, ...]:
    if action.kind != key_mapping.ActionKind.MOUSE_MACRO:
        raise ValueError("action is not a mouse macro")
    return normalize_steps(action.mouse_steps)
