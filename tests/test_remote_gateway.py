import json
import struct
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from mobile_gui_vla_platform.contracts import Frame, TapAction
from mobile_gui_vla_platform.gateway import ActionGuardedADBAdapter, ActionPolicyError
from mobile_gui_vla_platform.gateway_trajectory import run_gateway_trajectory
from mobile_gui_vla_platform.policy_protocol import (
    PROTOCOL_VERSION,
    PolicyProtocolError,
    decode_multipart,
    sha256_hex,
    utc_now,
)
from mobile_gui_vla_platform.remote_policy import ActionLedger, RemotePolicyClient
from mobile_gui_vla_platform.trajectory import TrajectoryRecorder


def frame(marker):
    image = (
        b"\x89PNG\r\n\x1a\n"
        + b"\0" * 8
        + struct.pack(">II", 100, 200)
        + bytes([marker])
    )
    return Frame(
        f"frame-{marker}",
        "2026-08-26T00:00:00+00:00",
        float(marker),
        1.0,
        100,
        200,
        0,
        420,
        "vivo-s20",
        "secret-serial",
        image,
    )


def device():
    return {
        "device_alias": "vivo-s20",
        "manufacturer": "vivo",
        "model": "V2429A",
        "android_api": 35,
        "build_fingerprint_hash": "a" * 64,
        "capabilities_hash": "b" * 64,
    }


class FixtureTransport:
    def __init__(self, actions, fixed_action_id=None, confirmation=False):
        self.actions = list(actions)
        self.fixed_action_id = fixed_action_id
        self.confirmation = confirmation
        self.step_requests = []
        self.acks = []

    def request(self, method, url, body, headers, timeout):
        del method, timeout
        if url.endswith("/v1/policy/step"):
            metadata, image = decode_multipart(headers["Content-Type"], body)
            self.step_requests.append(metadata)
            action = self.actions[len(self.step_requests) - 1]
            payload = {
                "protocol_version": PROTOCOL_VERSION,
                "session_id": metadata["session_id"],
                "request_id": metadata["request_id"],
                "step_id": metadata["step_id"],
                "observation_sha256": sha256_hex(image),
                "action_id": self.fixed_action_id or f"action-{metadata['step_id']}",
                "action": action,
                "not_after": (utc_now() + timedelta(seconds=30)).isoformat(),
                "requires_confirmation": self.confirmation,
                "reason_code": "FIXTURE",
            }
            return 200, {}, json.dumps(payload).encode()
        self.acks.append(json.loads(body))
        return 200, {}, b'{"status":"recorded"}'


class FakeAdapter:
    def __init__(self):
        self.frames = [frame(1), frame(2)]
        self.calls = []

    def screenshot(self):
        return self.frames.pop(0)

    def tap(self, x, y):
        TapAction(x, y).validate(
            type("Display", (), {"width_px": 100, "height_px": 200})()
        )
        self.calls.append(("tap", x, y))
        return 2.0

    def swipe(self, *args):
        self.calls.append(("swipe", *args))
        return 2.0

    def back(self):
        self.calls.append(("back",))
        return 2.0


class GuardTarget(FakeAdapter):
    def __init__(self, package):
        super().__init__()
        self.package = package

    def get_foreground_package(self):
        return self.package

    def is_alive(self):
        return True


class RemoteGatewayTests(unittest.TestCase):
    def test_remote_client_binds_source_and_records_dispatch_before_ack(self):
        with tempfile.TemporaryDirectory() as root:
            transport = FixtureTransport([{"type": "tap", "x_px": 1, "y_px": 2}])
            ledger = ActionLedger(Path(root) / "ledger.jsonl")
            client = RemotePolicyClient(
                "http://127.0.0.1:8080",
                device=device(),
                ledger=ledger,
                transport=transport,
                session_id="session-1",
            )
            observation = frame(1)
            prediction = client.predict("Open Settings", observation, ())
            action = TapAction(1, 2)
            client.before_action_dispatch(prediction, action, observation)
            self.assertEqual(ledger.state("action-0"), "DISPATCHING")
            client.finalize_action(
                prediction,
                status="SUCCESS",
                action_dispatch_ms=2.0,
                next_observation=frame(2),
            )
            self.assertEqual(ledger.state("action-0"), "EXECUTED")
            self.assertEqual(transport.acks[0]["action_id"], "action-0")

    def test_persisted_action_id_cannot_be_reserved_again(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "ledger.jsonl"
            first = ActionLedger(path)
            first.reserve("same-action", {"request_id": "one"})
            second = ActionLedger(path)
            with self.assertRaisesRegex(PolicyProtocolError, "already exists"):
                second.reserve("same-action", {"request_id": "two"})

    def test_unattended_confirmation_is_denied_before_reservation(self):
        with tempfile.TemporaryDirectory() as root:
            client = RemotePolicyClient(
                "http://127.0.0.1:8080",
                device=device(),
                ledger=ActionLedger(Path(root) / "ledger.jsonl"),
                transport=FixtureTransport(
                    [{"type": "tap", "x_px": 1, "y_px": 2}],
                    confirmation=True,
                ),
            )
            with self.assertRaisesRegex(PolicyProtocolError, "confirmation"):
                client.predict("Open Settings", frame(1), ())

    def test_gateway_loop_executes_once_then_done_and_acks_both(self):
        with tempfile.TemporaryDirectory() as root:
            transport = FixtureTransport(
                [{"type": "tap", "x_px": 1, "y_px": 2}, {"type": "done"}]
            )
            client = RemotePolicyClient(
                "http://127.0.0.1:8080",
                device=device(),
                ledger=ActionLedger(Path(root) / "ledger.jsonl"),
                transport=transport,
            )
            adapter = FakeAdapter()
            recorder = TrajectoryRecorder(
                Path(root) / "trajectory",
                instruction="Open Settings",
                device=device(),
            )
            result = run_gateway_trajectory(
                adapter,
                client,
                recorder,
                instruction="Open Settings",
                max_steps=2,
                post_action_settle_seconds=0,
            )
            self.assertEqual(result.termination_reason, "DONE")
            self.assertEqual(adapter.calls, [("tap", 1, 2)])
            self.assertEqual(len(transport.acks), 2)
            self.assertEqual(recorder.summary["step_count"], 1)

    def test_human_stop_prevents_capture_and_policy_request(self):
        with tempfile.TemporaryDirectory() as root:
            transport = FixtureTransport([{"type": "done"}])
            client = RemotePolicyClient(
                "http://127.0.0.1:8080",
                device=device(),
                ledger=ActionLedger(Path(root) / "ledger.jsonl"),
                transport=transport,
            )
            recorder = TrajectoryRecorder(
                Path(root) / "trajectory",
                instruction="Stop",
                device=device(),
            )
            result = run_gateway_trajectory(
                object(),
                client,
                recorder,
                instruction="Stop",
                max_steps=1,
                should_stop=lambda: True,
            )
            self.assertEqual(result.termination_reason, "HUMAN_STOP")
            self.assertEqual(transport.step_requests, [])

    def test_human_stop_after_slow_policy_return_prevents_dispatch(self):
        with tempfile.TemporaryDirectory() as root:
            transport = FixtureTransport([{"type": "tap", "x_px": 1, "y_px": 2}])
            ledger = ActionLedger(Path(root) / "ledger.jsonl")
            client = RemotePolicyClient(
                "http://127.0.0.1:8080",
                device=device(),
                ledger=ledger,
                transport=transport,
            )
            adapter = FakeAdapter()
            recorder = TrajectoryRecorder(
                Path(root) / "trajectory",
                instruction="Stop after inference",
                device=device(),
            )
            checks = 0

            def stop_after_policy():
                nonlocal checks
                checks += 1
                return checks >= 3

            result = run_gateway_trajectory(
                adapter,
                client,
                recorder,
                instruction="Stop after inference",
                max_steps=1,
                post_action_settle_seconds=0,
                should_stop=stop_after_policy,
            )
            self.assertEqual(result.termination_reason, "HUMAN_STOP")
            self.assertEqual(adapter.calls, [])
            self.assertEqual(ledger.state("action-0"), "FAILED")
            self.assertEqual(transport.acks[0]["status"], "FAILED")

    def test_local_package_allowlist_blocks_before_adb_action(self):
        target = GuardTarget("com.example.sensitive")
        guarded = ActionGuardedADBAdapter(
            target,
            execute_enabled=True,
            allowed_packages=["com.android.settings"],
        )
        with self.assertRaises(ActionPolicyError):
            guarded.tap(1, 2)
        self.assertEqual(target.calls, [])


if __name__ == "__main__":
    unittest.main()
