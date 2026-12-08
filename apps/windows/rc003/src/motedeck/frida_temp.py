"""Keep Frida's per-attach helper blobs out of the system temp directory.

Frida 17.15.3 on Windows extracts about 52 MB of helper and agent binaries
into a new ``frida-<md5>`` directory for *every* ``frida.attach()`` and never
removes it: not on ``script.unload()``, not on ``session.detach()``, and not
on process exit.  The Chromecast HID receiver retries attaches frequently, so
the system temp directory can grow by gigabytes per day.

Usage:

* ``prepare()`` once at process start, before Frida is imported: redirects
  ``TMP``/``TEMP`` to ``<LOCALAPPDATA>\\MoteDeck\\cache\\frida-temp`` and
  purges leftovers older than ``STALE_SECONDS``.
* ``snapshot()`` immediately before an attach and ``collect(before)`` after
  the session is detached: removes only the directories that attach created.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path

_PREFIX = "frida-"
STALE_SECONDS = 300
# Left by versions before the managed temp root existed. Removed once on
# startup so upgrading machines do not keep them forever.
_LEGACY_ICON_CACHE = "rc003-app-icons"
_LEGACY_COMTYPES = ("MoteDeck-312", "MoteDeckHidHelper-312")
_LEGACY_TEST_PATTERNS = ("remote-mic-native-tests-*", "motedeck-tests-*.log")
_ROOT: Path | None = None


def root() -> Path:
    """Return the private, managed root, creating it on first use."""
    global _ROOT
    if _ROOT is None:
        base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        _ROOT = Path(base) / "MoteDeck" / "cache" / "frida-temp"
        _ROOT.mkdir(parents=True, exist_ok=True)
    return _ROOT


def prepare() -> None:
    """Redirect this process's temp directory and purge stale/MoteDeck blobs."""
    system_temp = Path(os.environ.get("TEMP") or tempfile.gettempdir())
    _purge_legacy(system_temp)
    directory = root()
    os.environ["TEMP"] = str(directory)
    os.environ["TMP"] = str(directory)
    tempfile.tempdir = str(directory)
    cutoff = time.time() - STALE_SECONDS
    for entry in directory.glob(_PREFIX + "*"):
        try:
            if entry.is_dir() and entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            pass


def _purge_legacy(system_temp: Path) -> None:
    """Remove only MoteDeck-owned artifacts from the real system temp."""
    comtypes = system_temp / "comtypes_cache"
    for entry in (system_temp / _LEGACY_ICON_CACHE,
                  *(comtypes / name for name in _LEGACY_COMTYPES)):
        try:
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            pass
    cutoff = time.time() - 600
    for pattern in _LEGACY_TEST_PATTERNS:
        try:
            for entry in system_temp.glob(pattern):
                if entry.stat().st_mtime > cutoff:
                    continue  # a test/build may still be using it
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                elif entry.is_file():
                    entry.unlink()
        except OSError:
            pass
    try:
        if comtypes.is_dir() and not any(comtypes.iterdir()):
            comtypes.rmdir()
    except OSError:
        pass


def snapshot() -> set[Path]:
    """Return the managed Frida directories that currently exist."""
    try:
        return {entry for entry in root().glob(_PREFIX + "*") if entry.is_dir()}
    except OSError:
        return set()


def collect(before: set[Path]) -> None:
    """Remove only the Frida directories created after ``before``."""
    for entry in snapshot() - before:
        _remove(entry)


def remove(directories: set[Path]) -> None:
    """Remove explicitly recorded Frida directories (idempotent)."""
    for entry in directories:
        _remove(entry)


def _remove(entry: Path) -> None:
    # The elevated helper may still have the DLLs mapped for a few
    # milliseconds after detach; retry briefly instead of leaking the folder.
    for _ in range(10):
        try:
            shutil.rmtree(entry)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.05)
