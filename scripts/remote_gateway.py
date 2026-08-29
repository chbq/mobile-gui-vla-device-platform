#!/usr/bin/env python3
"""Run read-only admission or a bounded cloud-policy Android trajectory."""

from __future__ import annotations

import hashlib
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mobile_gui_vla_platform.gateway import (
    ActionGuardedADBAdapter,
    admit_device,
    require_loopback_controller,
    stop_file_requested,
)
from mobile_gui_vla_platform.gateway_adb import GatewayADBDeviceAdapter
from mobile_gui_vla_platform.gateway_trajectory import run_gateway_trajectory
from mobile_gui_vla_platform.paths import PathConfig
from mobile_gui_vla_platform.remote_policy import ActionLedger, RemotePolicyClient
from mobile_gui_vla_platform.trajectory import TrajectoryRecorder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="vivo S20-capable outbound cloud policy gateway"
    )
    parser.add_argument("--serial", required=True, help="local ADB endpoint; never logged")
    parser.add_argument("--alias", default="vivo-s20")
    parser.add_argument("--adb")
    parser.add_argument("--expected-manufacturer", default="vivo")
    parser.add_argument("--expected-model", default="V2429A")
    parser.add_argument("--admission-only", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--allow-package", action="append", default=[])
    parser.add_argument("--instruction")
    parser.add_argument("--max-steps", type=int, default=8)
    parser.add_argument("--post-action-settle-seconds", type=float, default=0.5)
    parser.add_argument("--controller-url", default="http://127.0.0.1:8080")
    parser.add_argument(
        "--token-env",
        default="GUI_VLA_CONTROLLER_TOKEN",
        help="environment variable containing the controller bearer token",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--stop-file", type=Path)
    args = parser.parse_args(argv)

    if args.admission_only == args.execute:
        parser.error("choose exactly one of --admission-only or --execute")
    if args.execute and not args.instruction:
        parser.error("--instruction is required with --execute")
    if args.execute and not args.allow_package:
        parser.error("--execute requires at least one --allow-package")
    require_loopback_controller(args.controller_url)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    paths = PathConfig.from_env()
    output = args.output or (
        paths.runtime_root / "trajectories" / f"remote-gateway-{timestamp}"
    )
    adapter = GatewayADBDeviceAdapter(
        args.serial,
        alias=args.alias,
        adb_path=args.adb or os.environ.get("ADB", "adb"),
    )
    try:
        admission = admit_device(
            adapter,
            expected_manufacturer=args.expected_manufacturer or None,
            expected_model=args.expected_model or None,
        )
        if args.admission_only:
            output.mkdir(parents=True, exist_ok=False)
            report = output / "admission.json"
            report.write_text(
                json.dumps(admission.to_dict(), indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            print(json.dumps(admission.to_dict(), indent=2, sort_keys=True))
            print(f"admission_report={report}")
            return 0

        guarded = ActionGuardedADBAdapter(
            adapter,
            execute_enabled=True,
            allowed_packages=args.allow_package,
        )
        recorder = TrajectoryRecorder(
            output,
            instruction=args.instruction,
            device=admission.manifest.shareable,
            model={
                "model_id": "remote-policy-controller",
                "protocol_version": "mobile-gui-vla.policy.v1",
                "controller": args.controller_url,
            },
            notes=(
                "Remote policy run. Physical-device and model-quality claims require "
                "separate review of this trajectory."
            ),
        )
        (output / "admission.json").write_text(
            json.dumps(admission.to_dict(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        ledger_alias = hashlib.sha256(args.alias.encode("utf-8")).hexdigest()[:16]
        ledger_path = args.ledger or (
            paths.runtime_root
            / "gateway"
            / f"device-{ledger_alias}-action-ledger.jsonl"
        )
        stop_path = args.stop_file or output / "STOP"
        client = RemotePolicyClient(
            args.controller_url,
            device=admission.manifest.policy_device(),
            ledger=ActionLedger(ledger_path),
            bearer_token=os.environ.get(args.token_env),
        )
        result = run_gateway_trajectory(
            guarded,
            client,
            recorder,
            instruction=args.instruction,
            max_steps=args.max_steps,
            post_action_settle_seconds=args.post_action_settle_seconds,
            should_stop=lambda: stop_file_requested(stop_path),
        )
        print(json.dumps(recorder.summary, indent=2, sort_keys=True))
        print(f"trajectory_directory={output}")
        print(f"action_ledger={ledger_path}")
        print(f"stop_file={stop_path}")
        return 0 if result.status == "COMPLETE" else 3
    except Exception as exc:
        print(f"gateway failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
