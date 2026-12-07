"""Repair a stale Windows Bluetooth pairing for the selected remote.

Why this exists (2026-11-12): a previously paired Chromecast Remote can make
Windows Settings alternate between "已配对" and "已连接" forever. The only
reliable manual fix is removing the device and adding it again. Windows does
not need the remote to enter a special pairing mode for this model; it starts
advertising automatically after the removal, so the whole sequence can be
automated:

1. watch BLE advertisements for the Google HID signature (HID service
   0x1812 + Google company id 0x00E0) or the expected name;
2. ONLY after a fresh advertisement confirms the remote is discoverable,
   find the paired ``DeviceInformation`` by the saved ContainerId digest and
   ``DeviceInformationPairing.UnpairAsync()`` it;
3. open the advertised address, accept ``CONFIRM_ONLY`` and pair;
4. verify the device is back in the paired list.

When no advertisement is seen the stale bond is deliberately left untouched:
a remote that is asleep, out of range or connected to another host must never
lose its Windows pairing just because a repair was attempted. This ordering
was changed on 2026-11-19 after the old "unpair first, scan second" flow
repeatedly removed the pairing and then reported ``scan_timeout``.

WinRT enumeration/pairing has crashed natively on real machines before, so
the work runs in a disposable child process (same isolation as the device
scan). The parent only ever reads a small, strict result JSON; raw Bluetooth
addresses, names and exception text never cross that boundary.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time
from typing import Optional

from . import remote_selection

REPAIR_FLAG = "--repair-remote-pairing"
SCHEMA_VERSION = 1
CHROMECAST_NAME = "chromecast remote"
HID_SERVICE = "00001812-0000-1000-8000-00805f9b34fb"
GOOGLE_COMPANY_ID = 0x00E0
DEFAULT_TIMEOUT_SECONDS = 150.0
# Every WinRT call inside the child has its own hard bound. Win10 leaves
# DeviceInformation.FindAllAsync pending for 25+ seconds on a damaged pairing
# (the bridge logs the same "query_timeout"); an unbounded await here used to
# outlive the parent's process timeout right after the unpair had succeeded,
# which is exactly the field symptom "the device is removed but repair fails".
ENUM_TIMEOUT_SECONDS = 10.0
UNPAIR_TIMEOUT_SECONDS = 20.0
PAIR_TIMEOUT_SECONDS = 15.0
SCAN_TIMEOUT_SECONDS = 25.0
_MAX_RESULT_BYTES = 16 * 1024
_VALID_STAGES = frozenset({
    "not_paired", "unpair_failed", "scan_timeout", "pin_required",
    "pair_failed", "verify_failed", "paired", "unavailable", "error",
    "unverified", "key_changed", "no_advertisement",
})
# Stages reachable ONLY after Windows confirmed the stale bond was removed.
# The controller uses this to restart the bridge and guide the user through
# re-adding the device even when the automatic re-pair did not complete.
# ``no_advertisement`` is deliberately absent: scan happens BEFORE unpair now,
# so that stage means the old pairing is still in place and untouched.
STAGES_AFTER_UNPAIR = frozenset({
    "scan_timeout", "pin_required", "pair_failed", "verify_failed",
    "unverified", "key_changed",
})
# Benign outcomes: the Windows pairing was not damaged and must not be counted
# as a repair failure (which would back off automatic retries to 60 minutes)
# nor trigger the "re-add the device" guidance. ``no_advertisement`` means the
# scan found no discoverable remote so nothing was unpaired; ``unverified``
# means re-pair was attempted but enumeration could not confirm it.
BENIGN_STAGES = frozenset({"no_advertisement", "unverified"})
# Outcomes where Windows pairing was NOT changed. A manual click that ends
# here must not start the 15-minute repair cooldown: nothing was removed, so
# the automatic policy still has to be free to act as soon as the remote
# becomes discoverable again.
NO_PAIRING_CHANGE_STAGES = frozenset({"no_advertisement", "unpair_failed"})


def _result(*, ok: bool, stage: str, detail: str = "", new_key: str = "") -> dict:
    result = {"schema": SCHEMA_VERSION, "ok": bool(ok), "stage": stage,
              "detail": detail}
    if new_key:
        result["new_key"] = new_key
    return result


async def _paired_devices() -> Optional[list]:
    """List paired BLE devices with a hard wall-clock bound.

    ``None`` means the enumeration could NOT be confirmed (WinRT timed out or
    raised); an empty list means Windows really reported no paired devices.
    Callers must never confuse the two: a timeout is not proof of absence.
    """

    try:
        from . import ble_transport_winrt
        winrt = ble_transport_winrt._import_winrt()
        selector = winrt.bluetooth_le_device.get_device_selector_from_pairing_state(True)
        devices = await asyncio.wait_for(
            winrt.device_information.find_all_async_aqs_filter_and_additional_properties(
                selector, ["System.Devices.Aep.ContainerId"]
            ),
            ENUM_TIMEOUT_SECONDS,
        )
    except Exception:
        return None
    return list(devices or [])


async def _find_paired(key: str):
    devices = await _paired_devices()
    if not devices:
        return None
    for info in devices:
        try:
            if remote_selection.candidate_key(info) == key:
                return info
        except (remote_selection.SelectionError, OSError, TypeError, ValueError):
            continue
    return None


async def _find_paired_by_name(name: str):
    """Fallback when the saved ContainerId no longer resolves.

    A stale/duplicated Chromecast HID host is the exact failure we repair;
    Windows then often hides the original entity from enumeration even though
    a same-named paired entry still exists. Removing that entry is the only
    way to let the remote advertise as a fresh device again.
    """

    devices = await _paired_devices()
    if not devices:
        return None
    wanted = name.strip().casefold()
    for info in devices:
        if (info.name or "").strip().casefold() == wanted:
            return info
    return None


async def _unpair(info) -> int:
    # A damaged Win10 pairing can expose a DeviceInformation whose pairing
    # object is null. Windows already considers that bond gone; treating it
    # as an error used to abort every repair before the fresh pair could run.
    pairing = getattr(info, "pairing", None)
    if pairing is None:
        return 1  # ALREADY_UNPAIRED
    result = await asyncio.wait_for(
        pairing.unpair_async(), UNPAIR_TIMEOUT_SECONDS)
    return int(result.status)


async def _scan_for_address(name: str, timeout: float) -> Optional[int]:
    from winrt.windows.devices.bluetooth.advertisement import (
        BluetoothLEAdvertisementWatcher,
        BluetoothLEScanningMode,
    )

    watcher = BluetoothLEAdvertisementWatcher()
    watcher.scanning_mode = BluetoothLEScanningMode.ACTIVE
    found: queue.Queue = queue.Queue()
    wanted = name.strip().casefold()

    def received(_sender, args):
        try:
            advertisement = args.advertisement
            local_name = (advertisement.local_name or "").strip().casefold()
            services = {str(uuid).casefold() for uuid in advertisement.service_uuids}
            companies = set()
            for item in advertisement.manufacturer_data:
                try:
                    companies.add(int(item.company_id))
                except Exception:
                    continue
            if local_name == wanted or (
                HID_SERVICE in services and GOOGLE_COMPANY_ID in companies
            ):
                found.put(int(args.bluetooth_address))
        except Exception:
            return

    try:
        token = watcher.add_received(received)
        watcher.start()
    except Exception:
        # Win10 can refuse to start the advertisement watcher right after an
        # unpair. Report that as "no advertisement found" instead of an opaque
        # error that hides the successful removal.
        return None
    try:
        deadline = time.monotonic() + max(1.0, timeout)
        while time.monotonic() < deadline:
            try:
                return found.get_nowait()
            except queue.Empty:
                await asyncio.sleep(0.1)
        return None
    finally:
        try:
            watcher.remove_received(token)
        except Exception:
            pass
        watcher.stop()


async def _pair(address: int) -> tuple[int, bool]:
    from winrt.windows.devices.bluetooth import BluetoothLEDevice
    from winrt.windows.devices.enumeration import (
        DevicePairingKinds,
        DevicePairingProtectionLevel,
    )

    pin_required = False
    device = await BluetoothLEDevice.from_bluetooth_address_async(address)
    if device is None:
        return -1, False
    try:
        info = device.device_information
        if info is None:
            return -1, False
        custom = info.pairing.custom
        if custom is None:
            return -1, False

        def requested(_sender, args):
            nonlocal pin_required
            kind = args.pairing_kind
            try:
                if kind == DevicePairingKinds.CONFIRM_ONLY:
                    args.accept()
                elif kind in (DevicePairingKinds.DISPLAY_PIN,
                              DevicePairingKinds.CONFIRM_PIN_MATCH):
                    args.accept()
                elif kind == DevicePairingKinds.PROVIDE_PIN:
                    pin_required = True
            except Exception:
                pass

        token = custom.add_pairing_requested(requested)
        try:
            for level in (
                DevicePairingProtectionLevel.NONE,
                DevicePairingProtectionLevel.DEFAULT,
            ):
                try:
                    result = await asyncio.wait_for(
                        custom.pair_with_protection_level_async(
                            DevicePairingKinds.CONFIRM_ONLY, level
                        ),
                        PAIR_TIMEOUT_SECONDS,
                    )
                except Exception:
                    continue
                if int(result.status) == 0:
                    return 0, pin_required
                if pin_required:
                    return int(result.status), True
            return -1, pin_required
        finally:
            try:
                custom.remove_pairing_requested(token)
            except Exception:
                pass
    finally:
        device.close()


async def _repair(key: str, name: str, *, scan_timeout: float) -> dict:
    try:
        # 先扫描确认遥控器真的在广播、可被重新发现，再动 Windows 配对。
        # 旧实现先 unpair 再 scan，扫不到时旧配对已被删除，用户被留在
        # "配对已移除但又加不回来"的死胡同（2026-11-19 现场问题）。
        # 扫不到就原样保留旧配对，遥控器唤醒后仍有机会自动连回。
        address = await _scan_for_address(name, scan_timeout)
        if address is None:
            return _result(
                ok=False, stage="no_advertisement",
                detail="未发现遥控器广播，Windows 配对保持不变；请靠近电脑，按住「主页 + 返回」约 3 秒直到指示灯闪烁后重试。",
            )

        # A missing stale entry is NOT a failure. A damaged pairing is often
        # invisible to enumeration; re-pairing from a fresh advertisement is
        # exactly what brings the remote back. The old code returned
        # "not_paired" here and could never repair the real-world failure.
        info = await _find_paired(key)
        if info is None:
            info = await _find_paired_by_name(name)
        if info is not None:
            try:
                status = await _unpair(info)
            except Exception as exc:
                # Only a fixed exception type name crosses the process
                # boundary. The numeric WinRT status below is the detail the
                # 2026-11-20 field log was missing.
                return _result(ok=False, stage="unpair_failed",
                               detail=f"移除 Windows 配对失败（{type(exc).__name__}）。")
            # 0 = UNPAIRED, 1 = ALREADY_UNPAIRED; both mean the stale bond is gone.
            if status not in (0, 1):
                return _result(ok=False, stage="unpair_failed",
                               detail=f"Windows 没有确认移除配对（status={status}）。")

        status, pin_required = await _pair(address)
        if pin_required:
            return _result(ok=False, stage="pin_required",
                           detail="旧配对已移除；这台遥控器要求输入配对码，请在 Windows 设置中手动完成配对。")
        if status != 0:
            return _result(ok=False, stage="pair_failed",
                           detail="旧配对已移除，自动重新配对没有成功，请在 Windows 设置中手动完成。")

        # 2026-11-19 现场复核：配对命令 status=0 曾直接报 paired/ok，但接收
        # 服务按 SelectedDevice.open() 的同款条件仍找不到设备，重启后立刻
        # source_unconfirmed。这里必须与接收链路一致地按 key + 名称复核，
        # 枚举超时则如实报 unverified，不能把「命令已发出」当成「修复成功」。
        paired_now = await _paired_devices()
        if paired_now is None:
            return _result(
                ok=False, stage="unverified",
                detail="配对命令已完成，但 Windows 没有返回已配对设备列表；请重启服务后确认。",
            )
        if not paired_now:
            return _result(ok=False, stage="verify_failed",
                           detail="配对命令已完成，但系统没有确认设备回到已配对列表。")
        wanted = name.strip().casefold()
        matched, named = [], []
        for candidate in paired_now:
            try:
                if remote_selection.candidate_key(candidate) == key:
                    matched.append(candidate)
            except (remote_selection.SelectionError, OSError, TypeError, ValueError):
                pass
            if (getattr(candidate, "name", "") or "").strip().casefold() == wanted:
                named.append(candidate)
        if len(matched) == 1 and (getattr(matched[0], "name", "") or "").strip().casefold() == wanted:
            return _result(ok=True, stage="paired", detail="已自动重新配对。")
        # Windows 重新配对后可能给设备换一个新的 AEP ContainerId；保存的 key
        # 仍与 PnP ContainerId 一致，不能据此把配对判断为失败，但也不能继续
        # 谎报 ok。把新 key 报给上层记录，让接收侧的名称回退链路兜底。
        if len(named) == 1:
            try:
                new_key = remote_selection.candidate_key(named[0])
            except (remote_selection.SelectionError, OSError, TypeError, ValueError):
                new_key = ""
            if new_key and new_key != key:
                return _result(
                    ok=False, stage="key_changed", new_key=new_key,
                    detail="旧配对已移除，Windows 为遥控器分配了新的身份标识；请重启服务后确认。",
                )
        return _result(ok=False, stage="verify_failed",
                       detail="配对命令已完成，但当前已配对列表里没有确认到所选遥控器；请重启服务后确认。")
    except Exception:
        return _result(ok=False, stage="error",
                       detail="自动修复未能完成；请重试或在 Windows 设置中手动配对。")


def repair_main(args: list[str]) -> int:
    if len(args) != 3 or not remote_selection.valid_key(args[0]) or not args[1]:
        return 2
    key, name, result_path = args
    try:
        result = asyncio.run(_repair(key, name, scan_timeout=SCAN_TIMEOUT_SECONDS))
        Path(result_path).write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        return 1
    return 0


def _read_result(result_path: str, returncode: int) -> dict:
    path = Path(result_path)
    if returncode != 0 or not path.is_file() or path.stat().st_size > _MAX_RESULT_BYTES:
        raise remote_selection.SelectionError("自动修复失败，请重试。")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise remote_selection.SelectionError("自动修复失败，请重试。") from None
    allowed = {"schema", "ok", "stage", "detail", "new_key"}
    required = {"schema", "ok", "stage", "detail"}
    if (
        not isinstance(payload, dict)
        or not required <= set(payload)
        or not set(payload) <= allowed
        or payload.get("schema") != SCHEMA_VERSION
        or not isinstance(payload.get("ok"), bool)
        or payload.get("stage") not in _VALID_STAGES
        or not isinstance(payload.get("detail", ""), str)
        or len(payload.get("detail", "")) > 512
        or not isinstance(payload.get("new_key", ""), str)
        or (payload.get("new_key") and not remote_selection.valid_key(payload["new_key"]))
    ):
        raise remote_selection.SelectionError("自动修复失败，请重试。")
    return payload


def repair_paired(
    key: str,
    name: str,
    *,
    cancel_event: Optional[threading.Event] = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict:
    from . import windows_diagnostics

    if not remote_selection.valid_key(key) or not name.strip():
        raise remote_selection.SelectionError("没有可修复的已配对遥控器。")
    with tempfile.TemporaryDirectory(prefix="remote-mic-repair-") as directory:
        result = Path(directory) / "result.json"
        command = [sys.executable]
        if not getattr(sys, "frozen", False):
            command += ["-m", "motedeck"]
        command += [REPAIR_FLAG, key, name.strip(), str(result)]
        return windows_diagnostics._run_ble_diagnostics_subprocess(
            command,
            result_path=str(result),
            cancel_event=cancel_event or threading.Event(),
            timeout=timeout,
            result_reader=_read_result,
        )
