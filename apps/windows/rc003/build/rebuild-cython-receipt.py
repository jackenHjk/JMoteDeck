"""One-off recovery helper: rebuild native-build.json from an interrupted Cython stage."""
from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "build"))

import native_inventory

spec = importlib.util.spec_from_file_location(
    "prepare_cython_core", ROOT / "build" / "prepare-cython-core.py"
)
assert spec.loader is not None
prep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prep)


def main() -> int:
    stage = ROOT / "build" / "cython-stage"
    work = ROOT / "build" / "cython-work"
    records: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    for name, source in native_inventory.module_sources(ROOT).items():
        if name in native_inventory.PYTHON_ONLY_MODULES:
            continue
        stem = name.split(".")[-1]
        directory = (
            stage / "scripts"
            if not name.startswith("motedeck.")
            else stage / "src" / Path(*name.split(".")[:-1])
        )
        matches = [
            directory / (stem + suffix)
            for suffix in importlib.machinery.EXTENSION_SUFFIXES
            if (directory / (stem + suffix)).is_file()
        ]
        if len(matches) != 1:
            problems.append(f"{name}: pyd candidates={matches}")
            continue
        native = matches[0]
        records[name] = {
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "output": native.relative_to(stage).as_posix(),
            "sha256": hashlib.sha256(native.read_bytes()).hexdigest(),
        }
        staged_py = directory / f"{stem}.py"
        if staged_py.is_file():
            staged_py.unlink()
        cache = directory / "__pycache__"
        if cache.is_dir():
            for stale in cache.glob(f"{stem}.*.pyc"):
                stale.unlink()
    if problems:
        print("incomplete Cython stage:")
        for problem in problems:
            print(" -", problem)
        return 1
    compiler = prep.compiler_identity()
    work.mkdir(parents=True, exist_ok=True)
    (work / "compiler.json").write_text(json.dumps(compiler), encoding="utf-8")
    (stage / "native-build.json").write_text(
        json.dumps(
            {"scope": "full", "python": sys.version, "compiler": compiler, "modules": records},
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"receipt rebuilt for {len(records)} compiled modules")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
