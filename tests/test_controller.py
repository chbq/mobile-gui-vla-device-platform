import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mobile_gui_vla_platform.controller import (
    ControllerStore,
    OpenAICompatibleVLLMProvider,
    PolicyController,
    ProviderResult,
)
from mobile_gui_vla_platform.model_boundary import ModelBoundaryError
from mobile_gui_vla_platform.policy_protocol import PROTOCOL_VERSION, PolicyProtocolError


def png():
    return b"\x89PNG\r\n\x1a\n" + b"\0" * 8 + struct.pack(">II", 100, 200) + b"x"


def metadata(image, request_id="request-1"):
    return {
        "protocol_version": PROTOCOL_VERSION,
        "session_id": "session-1",
        "request_id": request_id,
        "step_id": 0,
        "instruction": "Open Settings",
        "observation": {
            "frame_id": "frame-1",
            "sha256": hashlib.sha256(image).hexdigest(),
            "width_px": 100,
            "height_px": 200,
            "orientation": 0,
            "mime_type": "image/png",
            "captured_at": "2026-08-26T00:00:00+00:00",
        },
        "device": {
            "device_alias": "vivo-s20",
            "manufacturer": "vivo",
            "model": "V2429A",
            "android_api": 35,
            "build_fingerprint_hash": "a" * 64,
            "capabilities_hash": "b" * 64,
        },
        "history_tail": [],
        "deadline_ms": 30000,
    }


class FixtureProvider:
    def __init__(self, action=None):
        self.action = action or {"type": "tap", "x_px": 50, "y_px": 100}
        self.calls = 0

    def predict(self, request, image):
        self.calls += 1
        return ProviderResult(self.action, json.dumps(self.action), "fixture")


class FakeHTTPResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class ControllerTests(unittest.TestCase):
    @patch("mobile_gui_vla_platform.controller.urllib.request.urlopen")
    def test_vllm_provider_constrains_qwen_to_canonical_action_schema(self, urlopen):
        urlopen.return_value = FakeHTTPResponse(
            {"choices": [{"message": {"content": '{"type":"tap","x_px":50,"y_px":100}'}}]}
        )
        provider = OpenAICompatibleVLLMProvider(
            "http://127.0.0.1:4243", model="fixture-model"
        )

        result = provider.predict(metadata(png()), png())

        request = urlopen.call_args.args[0]
        body = json.loads(request.data)
        response_format = body["response_format"]
        self.assertEqual(response_format["type"], "json_schema")
        variants = response_format["json_schema"]["schema"]["oneOf"]
        self.assertEqual(
            [variant["properties"]["type"]["const"] for variant in variants],
            ["tap", "swipe", "key", "wait", "done"],
        )
        self.assertEqual(
            variants[0]["properties"]["x_px"]["maximum"], 99
        )
        self.assertEqual(
            variants[0]["properties"]["y_px"]["maximum"], 199
        )
        self.assertEqual(result.action, {"type": "tap", "x_px": 50, "y_px": 100})

    def test_duplicate_request_returns_same_decision_without_second_inference(self):
        image = png()
        with tempfile.TemporaryDirectory() as root:
            provider = FixtureProvider()
            controller = PolicyController(
                provider, ControllerStore(Path(root) / "controller.sqlite3")
            )
            first = controller.decide(metadata(image), image)
            second = controller.decide(metadata(image), image)
            self.assertEqual(first, second)
            self.assertEqual(provider.calls, 1)
            self.assertEqual(first["action"]["type"], "tap")
            audit = controller.store.get_provider_output("request-1")
            self.assertEqual(audit["model_id"], "fixture")
            self.assertEqual(
                json.loads(audit["raw_output"]), first["action"]
            )

    def test_reused_request_id_with_different_bytes_is_rejected(self):
        image = png()
        with tempfile.TemporaryDirectory() as root:
            controller = PolicyController(
                FixtureProvider(), ControllerStore(Path(root) / "controller.sqlite3")
            )
            controller.decide(metadata(image), image)
            changed = metadata(image)
            changed["instruction"] = "Different"
            with self.assertRaisesRegex(PolicyProtocolError, "reused"):
                controller.decide(changed, image)

    def test_provider_action_is_validated_in_original_frame_pixels(self):
        image = png()
        with tempfile.TemporaryDirectory() as root:
            controller = PolicyController(
                FixtureProvider({"type": "tap", "x_px": 100, "y_px": 1}),
                ControllerStore(Path(root) / "controller.sqlite3"),
            )
            with self.assertRaises(ModelBoundaryError):
                controller.decide(metadata(image), image)

    def test_ack_is_bound_to_stored_decision_and_idempotent(self):
        image = png()
        with tempfile.TemporaryDirectory() as root:
            controller = PolicyController(
                FixtureProvider(), ControllerStore(Path(root) / "controller.sqlite3")
            )
            decision = controller.decide(metadata(image), image)
            ack = {
                "protocol_version": PROTOCOL_VERSION,
                "session_id": decision["session_id"],
                "request_id": decision["request_id"],
                "step_id": decision["step_id"],
                "action_id": decision["action_id"],
                "observation_sha256": decision["observation_sha256"],
                "status": "SUCCESS",
                "action_dispatch_ms": 3.0,
                "next_observation_sha256": "c" * 64,
                "error": None,
            }
            controller.acknowledge(ack)
            controller.acknowledge(ack)
            conflicting = dict(ack, status="FAILED")
            with self.assertRaisesRegex(PolicyProtocolError, "conflicting"):
                controller.acknowledge(conflicting)


if __name__ == "__main__":
    unittest.main()
