"""Policy and persistent state for fully automatic Chromecast pairing repair.

A previously paired Chromecast Remote can leave Windows alternating between
"已配对" (paired, not connected) and "已连接" (connected) while the PnP HID
host entry behind the saved ContainerId is stale or duplicated. The bridge
then stops with ``hid_source_unconfirmed`` (see
``chromecast_hid_tap_windows.py``: it requires exactly one Google HID host for
the selected entity). Restarting the service cannot repair a stale Windows
pairing, which is why the manual workaround is unpair -> pair again -> restart.

**The one and only automatic trigger** is link flapping: a remote that was
paired/connected on this machine before must flip between connected and
disconnected several times inside a short window. A single reconnect, a
disconnected device, a failed service restart, or a healthy service are all
explicitly *not* triggers. ``SettingsController.runAutomaticMaintenance`` only
executes what this module decides; it has no Qt or WinRT dependency.

Other safety rules:

* the reconnect caused by a repair is re-baselined so it cannot immediately
  look like more flapping;
* a cooldown separates attempts. Repeated failures never lock the feature
  out permanently (the user asked for effectively unlimited retries); they
  only stretch the gap between attempts so a permanently unrepairable remote
  is not unpaired in a tight loop. A manual repair always bypasses the gate.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional, Union

from . import atomic_files, remote_selection

SCHEMA_VERSION = 2
STATE_FILENAME = "chromecast-pairing-autofix.json"
_MAX_STATE_BYTES = 64 * 1024
_MAX_DEVICES = 32
_MAX_TRANSITION_SAMPLES = 64

# "短时间内反复切换": four real flips (e.g. connected -> paired -> connected
# -> paired) inside two minutes. A single disconnect/reconnect is two flips at
# most and must never unpair a healthy remote.
FLAP_WINDOW_SECONDS = 120.0
FLAP_MIN_TRANSITIONS = 4

REPAIR_COOLDOWN_SECONDS = 15 * 60.0
# After repeated failures, slow automatic attempts down instead of disabling
# them forever. A hard ceiling used to strand real installations: one buggy
# build could burn all attempts and the button would never come back.
REPAIR_BACKOFF_COOLDOWN_SECONDS = 60 * 60.0
MAX_CONSECUTIVE_REPAIR_FAILURES = 8
AUTO_RESTART_COOLDOWN_SECONDS = 20.0
MAX_AUTO_RESTART_ATTEMPTS = 2
# A repair that changed nothing (no advertisement / refused unpair) must not
# start the 15-minute cooldown, but it still needs a short throttle so the
# 25-second BLE scan is not restarted every maintenance tick.
AUTO_RETRY_COOLDOWN_SECONDS = 60.0
# The bridge's "paired but unconfirmed" diagnosis is persistent evidence that
# survives app/service restarts. Keep the first-seen time on disk so a user
# who restarts every few seconds cannot starve the automatic repair trigger.
BROKEN_PERSIST_SECONDS = 30.0


def state_path(config_root: Union[Path, str]) -> Path:
    return Path(config_root) / STATE_FILENAME


def empty_state() -> dict:
    return {"schema": SCHEMA_VERSION, "devices": {}}


def _float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return default


def _normalize_transitions(value: object) -> list:
    if not isinstance(value, list):
        return []
    result = []
    for item in value[-_MAX_TRANSITION_SAMPLES:]:
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            result.append(float(item))
    return result


def _normalize_row(row: dict) -> dict:
    connected = row.get("last_connected")
    failures = row.get("consecutive_failures")
    return {
        "seen_connected": bool(row.get("seen_connected")),
        "last_connected": connected if connected is True or connected is False else None,
        "last_repair_at": _float(row.get("last_repair_at")),
        "last_attempt_at": _float(row.get("last_attempt_at")),
        "consecutive_failures": int(
            failures if isinstance(failures, int) and not isinstance(failures, bool)
            and 0 <= failures <= MAX_CONSECUTIVE_REPAIR_FAILURES else 0
        ),
        "awaiting_baseline": bool(row.get("awaiting_baseline")),
        "broken_since": max(0.0, _float(row.get("broken_since"))),
        "transitions": _normalize_transitions(row.get("transitions")),
    }


def _peek(state: dict, key: str) -> dict:
    devices = state.get("devices")
    if not isinstance(devices, dict):
        return _normalize_row({})
    row = devices.get(key)
    return _normalize_row(row) if isinstance(row, dict) else _normalize_row({})


def _device(state: dict, key: str) -> dict:
    if not remote_selection.valid_key(key):
        raise ValueError("invalid_remote_key")
    state.setdefault("devices", {})[key] = _peek(state, key)
    return state["devices"][key]


def load_state(config_root: Union[Path, str]) -> dict:
    """Read the state defensively; a damaged/old-schema file starts fresh."""

    try:
        path = state_path(config_root)
        if path.stat().st_size > _MAX_STATE_BYTES:
            return empty_state()
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return empty_state()
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA_VERSION:
        return empty_state()
    devices = payload.get("devices")
    if not isinstance(devices, dict) or len(devices) > _MAX_DEVICES:
        return empty_state()
    cleaned = {}
    for key, row in devices.items():
        if not remote_selection.valid_key(key) or not isinstance(row, dict):
            return empty_state()
        cleaned[key] = _normalize_row(row)
    return {"schema": SCHEMA_VERSION, "devices": cleaned}


def save_state(config_root: Union[Path, str], state: dict) -> bool:
    try:
        atomic_files.write_text_atomic(
            state_path(config_root),
            json.dumps(state, ensure_ascii=True, sort_keys=True),
        )
    except (OSError, TypeError, ValueError):
        return False
    return True


def mark_previously_connected(state: dict, key: str) -> bool:
    """A saved active remote is proof it was paired/connected here before.

    The flap detector must not act on a remote this machine has never used.
    """

    if not key or not remote_selection.valid_key(key):
        return False
    row = _device(state, key)
    if row["seen_connected"]:
        return False
    row["seen_connected"] = True
    return True


def observe_connection(
    state: dict,
    key: str,
    connected: Optional[bool],
    *,
    now: Optional[float] = None,
    window: float = FLAP_WINDOW_SECONDS,
    min_transitions: int = FLAP_MIN_TRANSITIONS,
) -> tuple[bool, bool]:
    """Record a live link observation; return ``(changed, flapping)``.

    ``flapping`` is true only when the short window holds enough *real*
    connected/paired flips. ``None`` (a stale/missing monitor snapshot) is
    ignored on purpose: it must never be mistaken for a disconnect.
    """

    if not key or not remote_selection.valid_key(key):
        return (False, False)
    row = _device(state, key)
    current = time.time() if now is None else float(now)
    row["transitions"] = [
        moment for moment in row["transitions"]
        if 0 <= current - moment <= window
    ][-_MAX_TRANSITION_SAMPLES:]
    if connected is not True and connected is not False:
        return (False, False)
    if row["awaiting_baseline"]:
        # The link that comes back right after an unpair/pair is our own doing.
        # Re-baseline it instead of treating it as new flapping.
        row["awaiting_baseline"] = False
        row["last_connected"] = connected
        row["seen_connected"] = True
        row["transitions"] = []
        return (True, False)
    previous = row["last_connected"]
    changed = previous is not connected
    if (previous is True or previous is False) and previous is not connected:
        row["transitions"].append(current)
        row["transitions"] = row["transitions"][-_MAX_TRANSITION_SAMPLES:]
    row["last_connected"] = connected
    if connected is True:
        row["seen_connected"] = True
    return (changed, len(row["transitions"]) >= min_transitions)


def flapping_detected(
    state: dict,
    key: str,
    *,
    now: Optional[float] = None,
    window: float = FLAP_WINDOW_SECONDS,
    min_transitions: int = FLAP_MIN_TRANSITIONS,
) -> bool:
    """Whether the short-window flip count currently qualifies as flapping."""

    row = _peek(state, key)
    current = time.time() if now is None else float(now)
    recent = [
        moment for moment in row["transitions"]
        if 0 <= current - moment <= window
    ]
    return len(recent) >= min_transitions


def connected_now(state: dict, key: str) -> bool:
    return _peek(state, key)["last_connected"] is True


def repair_gate(
    state: dict,
    key: str,
    *,
    now: Optional[float] = None,
    cooldown: float = REPAIR_COOLDOWN_SECONDS,
) -> str:
    """Return an empty string when an automatic repair is allowed.

    Note there is deliberately no "currently connected" requirement: the
    flapping may end on the "已配对" (paired, not connected) side, and that is
    exactly the state that needs the pairing rebuilt.
    """

    row = _peek(state, key)
    current = time.time() if now is None else float(now)
    if not row["seen_connected"]:
        return "never_connected"
    effective_cooldown = (
        max(cooldown, REPAIR_BACKOFF_COOLDOWN_SECONDS)
        if repairs_exhausted(state, key) else cooldown
    )
    if current - row["last_repair_at"] < effective_cooldown:
        return "cooldown"
    if current - row["last_attempt_at"] < AUTO_RETRY_COOLDOWN_SECONDS:
        return "retry_cooldown"
    return ""


def repairs_exhausted(state: dict, key: str) -> bool:
    """True once repeated automatic failures must stop the recovery loop."""

    return (
        _peek(state, key)["consecutive_failures"]
        >= MAX_CONSECUTIVE_REPAIR_FAILURES
    )


def record_attempt(state: dict, key: str, *, now: Optional[float] = None) -> dict:
    """Throttle the *next* attempt without counting a real repair failure.

    Used for outcomes where Windows pairing was not touched (nothing was
    unpaired). The 2026-11-20 field log had four manual attempts that all
    ended this way; calling ``record_repair`` for them started a 15-minute
    cooldown and blocked the automatic path exactly when it was needed.
    """

    if not remote_selection.valid_key(key):
        return state
    row = _device(state, key)
    row["last_attempt_at"] = time.time() if now is None else float(now)
    return state


def observe_identity_mismatch(
    state: dict,
    key: str,
    active: bool,
    *,
    now: Optional[float] = None,
) -> tuple[bool, bool]:
    """Persist the bridge's "paired but unconfirmed" evidence.

    Returns ``(changed, persistent)``. ``persistent`` becomes true once the
    signal has been seen continuously for ``BROKEN_PERSIST_SECONDS``; unlike
    an in-memory poll counter it survives service/app restarts, which the
    2026-11-20 field log showed can happen faster than three polls.
    """

    if not key or not remote_selection.valid_key(key):
        return (False, False)
    row = _device(state, key)
    current = time.time() if now is None else float(now)
    if active:
        if row["broken_since"] <= 0:
            row["broken_since"] = current
            return (True, False)
        return (False, current - row["broken_since"] >= BROKEN_PERSIST_SECONDS)
    if row["broken_since"] > 0:
        row["broken_since"] = 0.0
        return (True, False)
    return (False, False)


def record_repair(
    state: dict,
    key: str,
    *,
    ok: bool,
    now: Optional[float] = None,
) -> dict:
    """Commit a repair result and re-baseline the connection."""

    if not remote_selection.valid_key(key):
        return state
    row = _device(state, key)
    row["last_repair_at"] = time.time() if now is None else float(now)
    row["last_attempt_at"] = row["last_repair_at"]
    row["consecutive_failures"] = (
        0 if ok else min(MAX_CONSECUTIVE_REPAIR_FAILURES,
                         row["consecutive_failures"] + 1)
    )
    row["awaiting_baseline"] = True
    row["last_connected"] = None
    row["seen_connected"] = True
    row["broken_since"] = 0.0
    row["transitions"] = []
    return state
