"""Durable "the user stopped the bridge" intent, shared across processes.

A manual stop is not a fault. Once the user clicks Stop (in Settings) or
chooses Exit bridge (in the tray), only an explicit Start click may bring the
service back. Automatic restarts, BLE advertisements, AEP reconnects and the
settings-window auto-restore must all respect this state, including after the
settings window is closed and reopened.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Union

FILENAME = "bridge-user-stop.json"
SCHEMA_VERSION = 1


def state_path(config_root: Union[Path, str]) -> Path:
    return Path(config_root) / FILENAME


def mark_stopped(config_root: Union[Path, str]) -> None:
    """Record an explicit user stop, durable across processes/restarts."""

    path = state_path(config_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {"schema": SCHEMA_VERSION, "stopped": True, "updated_at": time.time()},
        ensure_ascii=True,
        sort_keys=True,
    )
    temp = path.with_name(path.name + f".tmp.{os.getpid()}")
    try:
        temp.write_text(payload, encoding="utf-8")
        os.replace(temp, path)
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass


def clear(config_root: Union[Path, str]) -> None:
    """Clear the manual-stop latch. Only an explicit Start click does this."""

    path = state_path(config_root)
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def is_stopped(config_root: Union[Path, str]) -> bool:
    path = state_path(config_root)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return False
    return isinstance(data, dict) and data.get("stopped") is True
