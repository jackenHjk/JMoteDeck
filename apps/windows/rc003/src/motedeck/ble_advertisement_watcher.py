"""常驻的遥控器 BLE 广播监听（不是配对表轮询）。

2026-12-03：`bluetooth_repair` 里的 advertisement watcher 只在用户点「修复连接」
时跑 25 秒，平时程序完全看不到遥控器重新激活的广播，只能等 Windows 自己把
链路重新关联回来，现场表现就是 2~3 分钟才能连上。本模块把同款 WinRT
watcher 变成常驻观察通道：

- 子进程里跑一个永不停歇的 `BluetoothLEAdvertisementWatcher`，只写入一个
  极小的状态文件（序号、时间、RSSI）；不解绑、不配对、不打开 GATT；
- 匹配条件与修复流程完全一致：广播名 `chromecast remote`，或 HID 服务
  0x1812 + Google 公司 ID 0x00E0；
- 只认「以前在本机连接过」的遥控器型号签名；具体身份复核仍由
  `chromecast_device_windows.SelectedDevice.open()` 用保存的 ContainerId
  摘要完成，绝不会因为附近别人的同款遥控器而连错设备；
- 原始蓝牙地址不写进状态文件，也不跨越进程边界。

WinRT 的原生崩溃风险与修复流程一样用一次性子进程隔离：主进程（Qt/bridge）
只做进程生命周期管理 + 严格校验过的状态文件读取。所有 WinRT 导入都在
子进程入口或 `start()` 里，纯 Python 环境下 import 本模块是安全的。
"""

from __future__ import annotations

import json
import logging
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from . import atomic_files, bluetooth_repair, windows_diagnostics

FLAG = "--watch-remote-advertisements"
STATUS_FILENAME = "remote-advertisement-status.json"
SCHEMA_VERSION = 1
# 遥控器唤醒后每 20~100ms 一帧广播；0.5s 一次写盘足够秒级响应且不会刷盘。
WRITE_INTERVAL_SECONDS = 0.5
# 消费端口径：只认刚发生的广播，且必须有一段安静期才算「新的一次到场」。
MAX_STATUS_AGE_SECONDS = 2.0
BURST_GAP_SECONDS = 2.5
# 子进程意外退出后的重启节流，避免 WinRT 不兼容的机器上疯狂拉起进程。
RESTART_COOLDOWN_SECONDS = 5.0
_MAX_STATUS_BYTES = 8 * 1024
_WATCHER_RUNNING_STATUS = 1  # BluetoothLEAdvertisementWatcherStatus.Started
_logger = logging.getLogger(__name__)


def status_path(config_root: Path) -> Path:
    return Path(config_root) / STATUS_FILENAME


def is_target_advertisement(
    *,
    name: object = "",
    service_uuids: Iterable[object] = (),
    company_ids: Iterable[object] = (),
) -> bool:
    """纯函数：是否是我们关心的 Chromecast 遥控器广播。"""
    if str(name or "").strip().casefold() == bluetooth_repair.CHROMECAST_NAME:
        return True
    services = {str(item).casefold() for item in (service_uuids or ())}
    companies = set()
    for item in (company_ids or ()):
        try:
            companies.add(int(item))
        except (TypeError, ValueError, OverflowError):
            continue
    return (
        bluetooth_repair.HID_SERVICE.casefold() in services
        and bluetooth_repair.GOOGLE_COMPANY_ID in companies
    )


def _watcher_running(watcher: Any) -> bool:
    """WinRT watcher 是否仍在运行；平台差异一律按「需要重建」处理。"""
    try:
        return int(watcher.status) == _WATCHER_RUNNING_STATUS
    except Exception:  # noqa: BLE001 - 只读状态，拿不到就交给重建流程
        return True


def read_status(
    config_root: Path,
    *,
    now: Optional[float] = None,
    max_age_seconds: float = MAX_STATUS_AGE_SECONDS,
    path: Optional[Path] = None,
) -> Optional[dict]:
    """读取并严格校验广播状态；任何异常/过期数据都返回 None。"""
    current = time.time() if now is None else float(now)
    target = Path(path) if path is not None else status_path(config_root)
    try:
        if not target.is_file() or target.stat().st_size > _MAX_STATUS_BYTES:
            return None
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return None
    if (
        not isinstance(payload, dict)
        or payload.get("schema") != SCHEMA_VERSION
        or set(payload) != {"schema", "seq", "observed_at", "rssi"}
    ):
        return None
    seq, observed_at = payload.get("seq"), payload.get("observed_at")
    rssi = payload.get("rssi")
    if (
        type(seq) is not int or seq < 1
        or type(observed_at) not in (int, float)
        or observed_at != observed_at  # NaN
        or not -5.0 <= current - observed_at <= max_age_seconds
        or (rssi is not None and (type(rssi) is not int or not -127 <= rssi <= 20))
    ):
        return None
    return {"schema": SCHEMA_VERSION, "seq": seq, "observed_at": float(observed_at), "rssi": rssi}


def watch_main(
    args: list[str],
    *,
    clock: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
    write: Callable[[Path, str], None] = atomic_files.write_text_atomic,
    stop_event: Optional[threading.Event] = None,
) -> int:
    """子进程入口：一直监听广播，命中就把最新一帧写进状态文件。"""
    if len(args) != 1 or not args[0]:
        return 2
    from winrt.windows.devices.bluetooth.advertisement import (
        BluetoothLEAdvertisementWatcher,
        BluetoothLEScanningMode,
    )

    target = Path(args[0])
    found: queue.Queue = queue.Queue()
    seq = 0
    last_write = 0.0

    def received(_sender: Any, event: Any) -> None:
        try:
            advertisement = event.advertisement
            company_ids = []
            for item in advertisement.manufacturer_data:
                try:
                    company_ids.append(int(item.company_id))
                except Exception:
                    continue
            rssi = None
            try:
                rssi = int(event.signal_strength_in_dbm)
            except Exception:
                pass
            if is_target_advertisement(
                name=getattr(advertisement, "local_name", "") or "",
                service_uuids=getattr(advertisement, "service_uuids", ()) or (),
                company_ids=company_ids,
            ):
                found.put((clock(), rssi))
        except Exception:  # noqa: BLE001 - 原生回调里绝不能抛出异常
            return

    def create_watcher():
        watcher = BluetoothLEAdvertisementWatcher()
        watcher.scanning_mode = BluetoothLEScanningMode.ACTIVE
        token = watcher.add_received(received)
        watcher.start()
        return watcher, token

    try:
        watcher, token = create_watcher()
    except Exception:
        return 1

    next_restart_at = 0.0
    pending = None  # 只保留最新一帧，防止高频广播把队列撑爆
    try:
        while stop_event is None or not stop_event.is_set():
            while True:
                try:
                    pending = found.get_nowait()
                except queue.Empty:
                    break
            now = clock()
            if pending is not None and now - last_write >= WRITE_INTERVAL_SECONDS:
                seen, rssi = pending
                seq += 1
                try:
                    write(target, json.dumps({
                        "schema": SCHEMA_VERSION,
                        "seq": seq,
                        "observed_at": seen,
                        "rssi": rssi,
                    }, separators=(",", ":")))
                except Exception:  # noqa: BLE001 - 写盘失败不能停掉监听
                    pass
                last_write = now
                pending = None
            if now >= next_restart_at and not _watcher_running(watcher):
                # 驱动/蓝牙栈会自行停掉 watcher（休眠、radio reset）；重建
                # 而不是退出，这样遥控器一恢复广播就还能被看见。重建失败时
                # 退避 1 秒，避免不兼容的机器上每 100ms 抛一次异常。
                next_restart_at = now + 1.0
                try:
                    watcher.stop()
                except Exception:
                    pass
                try:
                    watcher.remove_received(token)
                except Exception:
                    pass
                try:
                    watcher, token = create_watcher()
                    next_restart_at = 0.0
                except Exception:
                    pass
            sleep(0.1)
    finally:
        try:
            watcher.stop()
            watcher.remove_received(token)
        except Exception:
            pass
    return 0


def build_watcher_command(status_file: Path) -> list[str]:
    command = [sys.executable]
    if not getattr(sys, "frozen", False):
        command += ["-m", "motedeck"]
    command += [FLAG, str(status_file)]
    return command


class AdvertisementWatcher:
    """在设置进程里管理常驻广播监听子进程；不持有任何 WinRT 对象。"""

    def __init__(
        self,
        config_root: Path,
        *,
        logger: Optional[logging.Logger] = None,
        popen: Callable[..., "subprocess.Popen"] = subprocess.Popen,
        command: Optional[list[str]] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._path = status_path(config_root)
        self._command = list(command) if command else build_watcher_command(self._path)
        self._logger = logger or _logger
        self._popen = popen
        self._clock = clock
        self._lock = threading.Lock()
        self._process: Optional[subprocess.Popen] = None
        self._last_start_at = 0.0

    @property
    def running(self) -> bool:
        process = self._process
        return bool(process is not None and process.poll() is None)

    def start(self) -> bool:
        now = self._clock()
        with self._lock:
            if self.running:
                return True
            if now - self._last_start_at < RESTART_COOLDOWN_SECONDS:
                return False
            try:
                process = self._popen(
                    self._command, **windows_diagnostics._popen_kwargs())
            except Exception as exc:  # noqa: BLE001 - 可选观察通道，绝不致命
                self._logger.info(
                    "advertisement watcher start failed: error_type=%s", type(exc).__name__)
                return False
            self._process = process
            self._last_start_at = now
        self._logger.info("remote advertisement watcher started")
        return True

    def stop(self) -> bool:
        with self._lock:
            process, self._process = self._process, None
        if process is None:
            return True
        if process.poll() is not None:
            return True
        confirmed = windows_diagnostics._terminate_and_confirm_exit(
            process, terminate_wait=2.0, kill_wait=1.0)
        if confirmed:
            self._logger.info("remote advertisement watcher stopped")
        else:
            self._logger.warning("remote advertisement watcher exit unconfirmed")
        return confirmed
