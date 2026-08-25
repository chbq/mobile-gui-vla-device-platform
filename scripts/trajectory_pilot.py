#!/usr/bin/env python3
"""Run a bounded real-ADB trajectory with an explicitly scripted fixture client."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mobile_gui_vla_platform.adb import ADBDeviceAdapter
from mobile_gui_vla_platform.paths import PathConfig
from mobile_gui_vla_platform.screenrecord import ADBScreenRecorder
from mobile_gui_vla_platform.trajectory import (
    FixtureSequenceModelClient,
    TrajectoryRecorder,
    run_trajectory,
)


def _read_actions(path: Path) -> list[dict]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list) or not value:
        raise ValueError("actions JSON must be a non-empty list")
    if any(not isinstance(action, dict) for action in value):
        raise ValueError("every fixture action must be a JSON object")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run bounded trajectory capture with scripted fixture actions; "
            "this is non-model engineering evidence"
        )
    )
    parser.add_argument("--serial", required=True)
    parser.add_argument("--alias", default="reference-avd")
    parser.add_argument("--instruction", required=True)
    parser.add_argument("--actions-json", type=Path, required=True)
    parser.add_argument("--max-steps", type=int, required=True)
    parser.add_argument("--post-action-settle-seconds", type=float, default=0.5)
    parser.add_argument("--adb")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--screenrecord",
        action="store_true",
        help="opt in to diagnostic raw ADB screen recording (off by default)",
    )
    parser.add_argument("--screenrecord-size")
    parser.add_argument("--screenrecord-bitrate", type=int)
    parser.add_argument("--screenrecord-time-limit", type=int, default=180)
    args = parser.parse_args()

    actions = _read_actions(args.actions_json)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    paths = PathConfig.from_env()
    output = args.output or (
        paths.runtime_root / "trajectories" / f"trajectory-fixture-{timestamp}"
    )
    adb_path = args.adb or os.environ.get("ADB", "adb")
    adapter = ADBDeviceAdapter(
        args.serial, alias=args.alias, adb_path=adb_path
    )
    device = adapter.get_device_info().to_dict()
    device["display"] = adapter.get_display_info().to_dict()
    recorder = TrajectoryRecorder(
        output,
        instruction=args.instruction,
        device=device,
        model={
            "model_id": "scripted-fixture-not-a-model",
            "fixture_only": True,
        },
        notes="Scripted fixture client; engineering I/O evidence, not model quality.",
    )

    screen_recorder = None
    video_error = None
    if args.screenrecord:
        screen_recorder = ADBScreenRecorder(
            serial=args.serial,
            host_path=recorder.visual_dir / "device_screen.mp4",
            adb_path=adb_path,
            size=args.screenrecord_size,
            bitrate=args.screenrecord_bitrate,
            time_limit_seconds=args.screenrecord_time_limit,
        )
        try:
            screen_recorder.start()
        except Exception as exc:
            video_error = f"screenrecord start failed: {exc}"
            screen_recorder = None

    try:
        result = run_trajectory(
            adapter,
            FixtureSequenceModelClient(actions),
            recorder,
            instruction=args.instruction,
            max_steps=args.max_steps,
            post_action_settle_seconds=args.post_action_settle_seconds,
        )
    finally:
        if screen_recorder is not None:
            try:
                recorder.add_visual_artifact(screen_recorder.stop_and_pull())
            except Exception as exc:
                video_error = f"screenrecord stop/pull failed: {exc}"
    if video_error is not None:
        recorder.add_visual_artifact(
            {
                "type": "raw_device_screen_recording",
                "capture_method": "adb_shell_screenrecord",
                "status": "ERROR",
                "error": video_error,
                "evidence_role": "diagnostic_demo_not_clean_latency",
            }
        )

    print(json.dumps(recorder.summary, indent=2, sort_keys=True))
    print(f"trajectory_directory={output}")
    if video_error is not None:
        print(f"video_error={video_error}", file=sys.stderr)
    return 0 if result.status == "COMPLETE" else 3


if __name__ == "__main__":
    raise SystemExit(main())
