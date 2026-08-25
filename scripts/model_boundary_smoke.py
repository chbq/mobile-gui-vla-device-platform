#!/usr/bin/env python3
"""Run one real ADB step through the deterministic model-boundary fixture."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mobile_gui_vla_platform.adb import ADBDeviceAdapter, ADBError
from mobile_gui_vla_platform.model_boundary import (
    FixtureTapModelClient,
    ModelBoundaryError,
    run_one_step,
)
from mobile_gui_vla_platform.paths import PathConfig


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run one screenshot/pixel-tap step with a deterministic contract fixture; "
            "this is not GUI-VLA inference"
        )
    )
    parser.add_argument("--serial", required=True, help="exact adb serial")
    parser.add_argument("--alias", help="human-friendly device identity")
    parser.add_argument("--instruction", required=True)
    parser.add_argument("--x-px", type=int, required=True)
    parser.add_argument("--y-px", type=int, required=True)
    parser.add_argument("--settle-seconds", type=float, default=1.0)
    parser.add_argument("--adb", help="ADB executable path")
    parser.add_argument("--output", type=Path, help="new external run directory")
    args = parser.parse_args()

    paths = PathConfig.from_env()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = args.output or (
        paths.runtime_root / "runs" / f"model-boundary-fixture-{timestamp}"
    )
    output.mkdir(parents=True, exist_ok=False)

    adapter = ADBDeviceAdapter(args.serial, alias=args.alias, adb_path=args.adb)
    client = FixtureTapModelClient(args.x_px, args.y_px)
    try:
        result = run_one_step(
            adapter,
            client,
            instruction=args.instruction,
            settle_seconds=args.settle_seconds,
        )
    except (ADBError, ModelBoundaryError, OSError, ValueError) as exc:
        parser.error(str(exc))

    (output / "screen_t.png").write_bytes(result.observation.png_bytes)
    (output / "screen_t_plus_1.png").write_bytes(result.next_observation.png_bytes)
    manifest = result.to_manifest()
    manifest["fixture_only"] = True
    manifest["observation"]["path"] = "screen_t.png"
    manifest["next_observation"]["path"] = "screen_t_plus_1.png"
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    print(f"run_directory={output}")
    return 0 if manifest["observable_ui_change"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
