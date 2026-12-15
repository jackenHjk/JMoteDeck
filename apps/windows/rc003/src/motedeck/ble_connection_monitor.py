"""Passive monitor for Bluetooth remotes this installation has used before.

The BLE supervisor already reacts to a notification from the live
``BluetoothLEDevice`` object, but while it is waiting out its retry backoff
(up to 60 seconds) it has no way to learn that the remote came back. This
module adds a second, passive observation channel:

- it polls Windows' paired-BLE association endpoints (never opens a GATT
  connection and never wakes the remote) on one daemon thread;
- it keeps the live connection state of the remotes saved in
  ``config.json``'s ``remote_selection`` (the "history" this installation has
  used before), publishing it to a small JSON file for the settings window;
  the AEP ``SignalStrength`` is a WinRT-boxed RSSI in dBm, unboxed and mapped
  to a 0..100 display percentage;
- it invokes ``on_selected_changed`` when the *selected* remote transitions,
  so the bridge can wake its retry backoff immediately instead of waiting for
  the next scheduled attempt, and can request a reconnect if the OS reports
  the link is gone before the GATT disconnect event does.

Only SHA-256 ContainerId digests (the same keys already stored in
``config.json``) and booleans are written; raw Bluetooth addresses, device
paths and names never leave memory.

Pure-Python and import-safe: WinRT is imported lazily by ``start()`` (or the
caller may inject a module bundle), so importing this module - and every
test that only needs its state/validation code - never requires the optional
``winrt-Windows.*`` packages.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

from . import atomic_files

STATUS_FILENAME = "remote-connection-status.json"
_SCOPED_STATUS_FILENAME_TEMPLATE = "remote-connection-status-{scope}.json"
SCHEMA_VERSION = 1
CONTAINER_PROPERTY = "System.Devices.Aep.ContainerId"
# Windows 10/BARROT can report a different ContainerId to AEP and PnP. The
# paired scan already reads both; the live connection monitor must do the same
# or the saved active key can never be matched to its own connected device.
PNP_CONTAINER_PROPERTY = "System.Devices.ContainerId"
CONNECTED_PROPERTY = "System.Devices.Aep.IsConnected"
# Some Win10 Bluetooth stacks (notably BARROT) never populate the AEP flag for
# a paired HID remote; the classic device interface property is the fallback.
DEVICE_CONNECTED_PROPERTY = "System.Devices.Connected"
PRESENT_PROPERTY = "System.Devices.Aep.IsPresent"
SIGNAL_PROPERTY = "System.Devices.Aep.SignalStrength"
CONNECTED_AT_KEY = "connected_at"
# Win10 Bluetooth stacks can stall a native enumeration for many seconds.
# Poll a little less often and bound every WinRT call (see _read_paired_states)
# so a wedged radio never leaves a thread stuck while the bridge restarts.
DEFAULT_POLL_SECONDS = 2.0
_WINRT_POLL_TIMEOUT_SECONDS = 6.0
DEFAULT_MAX_AGE_SECONDS = 30.0
_MAX_DEVICES = 128
_MAX_STATUS_BYTES = 64 * 1024
# Stop responsiveness: the poll sleeps in small slices so stop() never waits a
# whole poll interval; the bridge's shutdown budget is several seconds.
_STOP_SLICE_SECONDS = 0.25

_logger = logging.getLogger(__name__)


def _shared_status_scope(session_id: Optional[int]) -> str:
    """Reuse bridge_runtime_status' per-logon-session isolation rule.

    Our 0.2.4 branch exposed a public ``status_scope`` wrapper for local
    status files; upstream 0.2.7 kept only the private ``_status_scope``.
    Resolve either form so this module always reads and writes exactly the
    scope the bridge process uses, on both code lines.
    """

    from . import bridge_runtime_status

    scope_fn = getattr(bridge_runtime_status, "status_scope", None)
    if scope_fn is None:
        scope_fn = bridge_runtime_status._status_scope
    return str(scope_fn(session_id))


def status_path(
    config_root: Path,
    *,
    session_id: Optional[int] = None,
) -> Path:
    """Session-scoped path, matching bridge_runtime_status's isolation.

    Two logons of the same Windows user share ``%LOCALAPPDATA%``, so an
    unscoped file would let one session's bridge publish a state the other
    session's settings window reads as its own.
    """

    scope = _shared_status_scope(session_id)
    filename = (
        _SCOPED_STATUS_FILENAME_TEMPLATE.format(scope=scope)
        if scope
        else STATUS_FILENAME
    )
    return Path(config_root) / filename


def _unbox_int(value: object) -> Optional[int]:
    """Return the int behind a WinRT boxed value, or a plain int unchanged.

    ``DeviceInformation.properties`` is an ``IMap<String, Object>``; pywinrt
    hands back every scalar as a boxed ``_winrt.Object``. ``int(boxed)`` raises
    ``TypeError``, which is why the AEP signal used to be discarded as "not
    reported". ``unbox_int32`` is type-strict (a boxed bool is rejected), so a
    single attempt is enough. Import stays lazy to keep this module importable
    without the optional winrt packages.
    """

    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    try:
        from winrt.system import unbox_int32
    except ImportError:
        return None
    try:
        return int(unbox_int32(value))
    except (OSError, TypeError, ValueError, OverflowError):
        return None


def _unbox_bool(value: object) -> Optional[bool]:
    """Return the bool behind a WinRT boxed value, or a plain bool unchanged."""

    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    try:
        from winrt.system import unbox_boolean
    except ImportError:
        return None
    try:
        return bool(unbox_boolean(value))
    except (OSError, TypeError, ValueError):
        return None


def tristate_bool(value: object) -> Optional[bool]:
    """Read a property that may be bool, 0/1, a boxed bool or a boxed string.

    ``None`` means "the platform did not report this property". Callers must
    keep that distinct from ``False``: an unavailable property is not evidence
    that the remote disconnected.
    """

    result = _unbox_bool(value)
    if result is not None:
        return result
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return None


# BLE RSSI endpoints used for the display mapping. A paired remote a few
# centimetres away reads around -40 dBm; -90 dBm is the edge of a usable link.
RSSI_DBM_FULL = -40
RSSI_DBM_EMPTY = -90


def dbm_to_percent(dbm: int) -> int:
    """Map a BLE RSSI (dBm, negative) to a display percentage.

    Linear between ``RSSI_DBM_EMPTY`` (0%) and ``RSSI_DBM_FULL`` (100%),
    clamped outside that range. Kept separate from ``signal_percent`` so the
    curve can be tuned without touching the status-file normalization.
    """

    return max(0, min(100, int(round(
        (dbm - RSSI_DBM_EMPTY) / (RSSI_DBM_FULL - RSSI_DBM_EMPTY) * 100))))


def signal_percent(value: object) -> Optional[int]:
    """Normalize an AEP signal reading to a 0..100 display percentage.

    Two shapes reach this function:

    * raw ``System.Devices.Aep.SignalStrength`` from ``_read_paired_states``:
      a WinRT-boxed RSSI in dBm (negative), mapped via ``dbm_to_percent``;
    * a percentage already stored in the status file (0..100), clamped
      unchanged so the read path is idempotent.

    ``None`` means the platform did not report a signal.
    """

    number = _unbox_int(value)
    if number is None:
        return None
    if number < 0:
        return dbm_to_percent(number)
    return max(0, min(100, number))


def _normalize_device_row(row: object) -> Optional[dict]:
    if not isinstance(row, dict) or not set(row) <= {
            "connected", "present", "signal", CONNECTED_AT_KEY}:
        return None
    result = {}
    for name in ("connected", "present"):
        if name not in row:
            result[name] = None
            continue
        value = tristate_bool(row[name])
        if row[name] is not None and value is None:
            return None
        result[name] = value
    result["signal"] = signal_percent(row.get("signal"))
    connected_at = row.get(CONNECTED_AT_KEY)
    result[CONNECTED_AT_KEY] = (
        float(connected_at)
        if isinstance(connected_at, (int, float))
        and not isinstance(connected_at, bool)
        else None
    )
    return result


def read_status(
    config_root: Path,
    *,
    max_age_seconds: Optional[float] = DEFAULT_MAX_AGE_SECONDS,
    now: Optional[float] = None,
    session_id: Optional[int] = None,
) -> Optional[dict]:
    """Return the last published monitor state, or None when unusable/stale.

    A stale file is deliberately treated as "unknown" instead of showing a
    connection that a previous process observed: the settings window must not
    claim a remote is live after the bridge (the only writer) stopped.
    """

    from . import remote_selection

    path = status_path(config_root, session_id=session_id)
    try:
        if path.stat().st_size > _MAX_STATUS_BYTES:
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("schema") != SCHEMA_VERSION:
        return None
    observed_at = payload.get("observed_at")
    if (
        not isinstance(observed_at, (int, float))
        or isinstance(observed_at, bool)
        or observed_at <= 0
    ):
        return None
    if max_age_seconds is not None:
        current = time.time() if now is None else float(now)
        if current - float(observed_at) > max(0.0, float(max_age_seconds)):
            return None
    devices = payload.get("devices")
    if not isinstance(devices, dict) or len(devices) > _MAX_DEVICES:
        return None
    normalized = {}
    for key, row in devices.items():
        if not remote_selection.valid_key(key):
            return None
        parsed = _normalize_device_row(row)
        if parsed is None:
            return None
        normalized[key] = parsed
    selected_key = payload.get("selected_key")
    if not isinstance(selected_key, str) or (
        selected_key and not remote_selection.valid_key(selected_key)
    ):
        return None
    return {
        "schema": SCHEMA_VERSION,
        "observed_at": float(observed_at),
        "selected_key": selected_key,
        "devices": normalized,
    }


class RemoteConnectionMonitor:
    """Poll paired BLE remotes and publish/announce their link state.

    ``winrt`` is injectable solely so tests can supply an in-memory fake with
    the same ``bluetooth_le_device``/``device_information`` call shape as
    ``ble_transport_winrt.WinRTModules``. Production callers never pass it.
    """

    def __init__(
        self,
        *,
        config_root: Path,
        watch_keys: Iterable[str],
        selected_key: str,
        on_selected_changed: Optional[Callable[[bool], None]] = None,
        winrt: Any = None,
        poll_seconds: float = DEFAULT_POLL_SECONDS,
        logger: Optional[logging.Logger] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._config_root = Path(config_root)
        keys = [str(key) for key in watch_keys if key]
        self._selected_key = str(selected_key or "")
        if self._selected_key and self._selected_key not in keys:
            keys.append(self._selected_key)
        self._watch_keys = tuple(dict.fromkeys(keys))
        self._on_selected_changed = on_selected_changed
        self._winrt = winrt
        self._poll_seconds = max(0.05, float(poll_seconds))
        self._logger = logger or _logger
        self._clock = clock
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state_lock = threading.Lock()
        self._states: dict[str, dict] = {}
        self._published_signature: Optional[tuple] = None
        self._last_poll_error_log = 0.0
        # A single negative poll can be a lagging/transient property read; only
        # a second consecutive one is reported as a disconnect, and only after
        # this monitor has actually observed the selected link as connected.
        self._disconnected_polls = 0
        self._seen_connected = False
        # Only this writer may remove its own publication: a device switch can
        # stop one monitor and start the next in quick succession, and the old
        # thread must never delete the new monitor's fresh state.
        self._monitor_id = uuid.uuid4().hex

    @property
    def running(self) -> bool:
        thread = self._thread
        return bool(thread is not None and thread.is_alive())

    def snapshot(self) -> dict[str, dict]:
        with self._state_lock:
            return {key: dict(row) for key, row in self._states.items()}

    def start(self) -> bool:
        if self.running:
            return True
        if not self._watch_keys and not self._selected_key:
            return False
        if self._winrt is None:
            from . import ble_transport_winrt

            try:
                self._winrt = ble_transport_winrt._import_winrt()
            except Exception as exc:  # noqa: BLE001 - optional platform feature
                self._logger.info(
                    "remote connection monitor unavailable: error_type=%s",
                    type(exc).__name__,
                )
                return False
        self._stop.clear()
        thread = threading.Thread(
            target=self._run,
            name="remote-connection-monitor",
            daemon=True,
        )
        self._thread = thread
        try:
            thread.start()
        except Exception as exc:  # noqa: BLE001 - never fail the bridge start
            self._thread = None
            self._logger.info(
                "remote connection monitor start failed: error_type=%s",
                type(exc).__name__,
            )
            return False
        return True

    def stop(self) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._clear_own_publication()

    def _clear_own_publication(self) -> None:
        """Remove the status file only when this monitor wrote the current one."""

        path = status_path(self._config_root)
        try:
            if path.stat().st_size > _MAX_STATUS_BYTES:
                return
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                return
            if payload.get("monitor_id") != self._monitor_id:
                return
            path.unlink()
        except (OSError, UnicodeError, json.JSONDecodeError):
            return

    # -- worker thread -----------------------------------------------------

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            loop.run_until_complete(self._poll_forever())
        except Exception as exc:  # noqa: BLE001 - monitor never escapes its thread
            self._logger.info(
                "remote connection monitor stopped by error: error_type=%s",
                type(exc).__name__,
            )
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:  # noqa: BLE001 - best effort during teardown
                pass
            loop.close()

    async def _poll_forever(self) -> None:
        while not self._stop.is_set():
            try:
                observed = await self._read_paired_states()
                if self._stop.is_set():
                    # A poll can finish after stop()'s bounded join while a
                    # native WinRT call was still in flight; never publish a
                    # state after the owner asked to stop.
                    return
                self._apply(observed)
            except Exception as exc:  # noqa: BLE001 - one failed poll must not
                # end the monitor; WinRT can transiently fail while the radio
                # is reset or the device is being paired/unpaired, and a
                # callback bug must not silently disable reconnection.
                now = time.monotonic()
                if now - self._last_poll_error_log >= 60.0:
                    self._last_poll_error_log = now
                    self._logger.info(
                        "remote connection monitor poll failed: error_type=%s",
                        type(exc).__name__,
                    )
            await self._interruptible_sleep(self._poll_seconds)

    async def _interruptible_sleep(self, seconds: float) -> None:
        deadline = time.monotonic() + max(0.0, seconds)
        while not self._stop.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            await asyncio.sleep(min(_STOP_SLICE_SECONDS, remaining))

    async def _read_paired_states(self) -> dict[str, dict]:
        from . import remote_selection

        winrt = self._winrt
        selector = (
            winrt.bluetooth_le_device.get_device_selector_from_pairing_state(True)
        )
        devices = await asyncio.wait_for(
            winrt.device_information.
            find_all_async_aqs_filter_and_additional_properties(
                selector,
                [CONTAINER_PROPERTY, PNP_CONTAINER_PROPERTY,
                 CONNECTED_PROPERTY, DEVICE_CONNECTED_PROPERTY,
                 PRESENT_PROPERTY, SIGNAL_PROPERTY],
            ),
            timeout=_WINRT_POLL_TIMEOUT_SECONDS,
        )
        # Windows Settings itself uses the "connected devices" AQS selector;
        # the AEP properties are unreliable on some Win10 stacks (现场截图里
        # 系统显示「已配对」而属性仍报连接). Ask the same selector so the
        # settings window follows the OS exactly. If the call fails we fall
        # back to the property-derived value rather than claiming a disconnect.
        def identity_keys(info: object, primary: str) -> set[str]:
            """All saved keys that name this one physical remote."""
            keys = set()
            try:
                keys.update(remote_selection.device_bound_keys(info))
            except (OSError, TypeError, ValueError):
                pass
            if remote_selection.valid_key(primary):
                keys.add(primary)
            return keys

        connected_keys: set[str] | None = None
        try:
            connected_selector = (
                winrt.bluetooth_le_device
                .get_device_selector_from_connection_status(
                    winrt.bluetooth_connection_status.CONNECTED)
            )
            # The locked winrt 3.2.1 projection exposes the AQS-filtered
            # DeviceInformation overload under this distinct name (there is no
            # ``find_all_async(selector)`` overload). Requesting the container
            # property explicitly is required because candidate_key() reads it
            # from info.properties. Getting either detail wrong raises here and
            # used to be swallowed below, leaving connected=None forever -
            # which is exactly the "system says paired, software says connecting"
            # symptom. Fall back to the AEP properties only on a genuine OS
            # error, and log why so the next field report can tell them apart.
            find_connected = getattr(
                winrt.device_information,
                "find_all_async_aqs_filter_and_additional_properties",
                None,
            )
            if find_connected is None:
                raise AttributeError(
                    "DeviceInformation.find_all_async_aqs_filter_and_additional_properties")
            connected_devices = await asyncio.wait_for(
                find_connected(
                    connected_selector,
                    [CONTAINER_PROPERTY, PNP_CONTAINER_PROPERTY],
                ),
                timeout=_WINRT_POLL_TIMEOUT_SECONDS,
            )

            connected_keys = set()
            for info in connected_devices:
                try:
                    primary = remote_selection.candidate_key(info)
                except (
                    remote_selection.SelectionError,
                    OSError,
                    TypeError,
                    ValueError,
                ):
                    continue
                connected_keys.update(identity_keys(info, primary))
        except Exception as exc:  # noqa: BLE001 - optional OS signal, never fatal
            self._logger.info(
                "remote connection monitor connected-list query failed: "
                "error_type=%s message=%s",
                type(exc).__name__, exc)
            connected_keys = None
        observed: dict[str, dict] = {}
        owners: dict[str, str] = {}
        for info in devices:
            try:
                primary = remote_selection.candidate_key(info)
            except (
                remote_selection.SelectionError,
                OSError,
                TypeError,
                ValueError,
            ):
                continue
            # pywinrt projects DeviceInformation.properties as a dict, but a
            # future projection could expose another mapping type; duck-typing
            # ``.get`` keeps this read working for either without trusting an
            # absent property as False.
            properties = getattr(info, "properties", None)
            if properties is None:
                continue
            try:
                connected = properties.get(CONNECTED_PROPERTY)
                if connected is None:
                    connected = properties.get(DEVICE_CONNECTED_PROPERTY)
                present = properties.get(PRESENT_PROPERTY)
                signal = properties.get(SIGNAL_PROPERTY)
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
            connected_value = (
                bool(identity_keys(info, primary) & connected_keys)
                if connected_keys is not None
                else tristate_bool(connected)
            )
            row = {
                "connected": connected_value,
                "present": tristate_bool(present),
                "signal": signal_percent(signal),
            }
            for alias in identity_keys(info, primary):
                owner = owners.setdefault(alias, primary)
                # Two devices claiming one container key are ambiguous; never
                # let that alias masquerade as a live selected link.
                if owner != primary:
                    observed[alias] = dict(row, connected=False)
                else:
                    observed[alias] = row
        return observed

    # -- state publication -------------------------------------------------

    @staticmethod
    def _signature(states: Mapping[str, Mapping[str, object]]) -> tuple:
        return tuple(
            sorted(
                (key, row.get("connected"), row.get("present"),
                 row.get("signal"), row.get(CONNECTED_AT_KEY))
                for key, row in states.items()
            )
        )

    def _apply(self, observed: Mapping[str, dict]) -> None:
        now = float(self._clock())
        with self._state_lock:
            previous = self._states
            first = not previous
            states = {}
            for key in self._watch_keys:
                row = observed.get(key) or {}
                previous_row = previous.get(key) or {}
                connected_at = previous_row.get(CONNECTED_AT_KEY)
                if (
                    not first
                    and row.get("connected") is True
                    and previous_row.get("connected") is not True
                ):
                    # A→B→A: the remote came back to this host; the Qt side
                    # uses this stamp to re-enumerate the HID lease.
                    connected_at = now
                states[key] = {
                    "connected": row.get("connected"),
                    "present": row.get("present"),
                    "signal": row.get("signal"),
                    CONNECTED_AT_KEY: connected_at,
                    "observed_at": now,
                }
            selected_before = (
                previous.get(self._selected_key, {}).get("connected")
                if previous
                else None
            )
            selected_now = (
                states.get(self._selected_key, {}).get("connected")
                if self._selected_key
                else None
            )
            present_before = (
                previous.get(self._selected_key, {}).get("present")
                if previous
                else None
            )
            present_now = (
                states.get(self._selected_key, {}).get("present")
                if self._selected_key
                else None
            )
            self._states = states
            signature = self._signature(states)
            signature_changed = signature != self._published_signature
            self._published_signature = signature
            if selected_now is True:
                self._disconnected_polls = 0
                self._seen_connected = True
            elif selected_now is False:
                self._disconnected_polls += 1
            else:
                self._disconnected_polls = 0

        notify = self._transition(selected_before, selected_now, first)
        if notify is False and self._disconnected_polls < 2:
            notify = None
        elif (
            notify is None
            and selected_now is False
            and self._disconnected_polls == 2
            and self._seen_connected
        ):
            notify = False
        if notify is None and not first and present_now and not present_before:
            # Windows sometimes reports a paired BLE HID remote as present
            # before its link state flips to connected. A positive presence
            # transition is still the right moment to retry; a negative one is
            # not, because the GATT link may still be alive.
            notify = True
        self._publish(states, now, signature_changed)
        if notify is not None and self._on_selected_changed is not None:
            try:
                self._on_selected_changed(notify)
            except Exception as exc:  # noqa: BLE001 - a callback failure must
                # never end monitoring or the bridge's retry loop.
                self._logger.info(
                    "remote connection monitor callback failed: error_type=%s",
                    type(exc).__name__,
                )

    @staticmethod
    def _transition(
        before: Optional[bool],
        after: Optional[bool],
        first: bool,
    ) -> Optional[bool]:
        """Return only real transitions; an unreadable property is not one."""

        if after is None:
            return None
        if first or before is None:
            # Only a positive observation is safe to act on here. A first/unknown
            # "disconnected" may be a lagging property or a device that the live
            # GATT session already owns; reacting to it could tear down a healthy
            # connection immediately after the monitor starts.
            return True if after else None
        return after if after != before else None

    def _publish(self, states: Mapping[str, dict], now: float, changed: bool) -> None:
        payload = {
            "schema": SCHEMA_VERSION,
            "monitor_id": self._monitor_id,
            "observed_at": now,
            "selected_key": self._selected_key,
            "devices": {
                key: {
                    "connected": row.get("connected"),
                    "present": row.get("present"),
                    "signal": row.get("signal"),
                    CONNECTED_AT_KEY: row.get(CONNECTED_AT_KEY),
                }
                for key, row in states.items()
            },
        }
        try:
            atomic_files.write_text_atomic(
                status_path(self._config_root),
                json.dumps(payload, ensure_ascii=True, sort_keys=True),
            )
        except OSError as exc:
            self._logger.info(
                "remote connection monitor status write failed: error_type=%s "
                "changed=%s",
                type(exc).__name__,
                changed,
            )
