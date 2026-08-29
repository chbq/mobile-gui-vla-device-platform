import json
import struct
import tempfile
import threading
import unittest
from pathlib import Path

from mobile_gui_vla_platform.contracts import Frame, TapAction
from mobile_gui_vla_platform.controller import (
    ControllerStore,
    PolicyController,
    ProviderResult,
    serve_controller,
)
from mobile_gui_vla_platform.remote_policy import (
    ActionLedger,
    PolicyTransportError,
    RemotePolicyClient,
)


class Provider:
    def predict(self, metadata, image):
        del metadata, image
        action = {"type": "tap", "x_px": 10, "y_px": 20}
        return ProviderResult(action, json.dumps(action), "http-fixture")


def observation():
    image = (
        b"\x89PNG\r\n\x1a\n"
        + b"\0" * 8
        + struct.pack(">II", 100, 200)
        + b"x"
    )
    return Frame(
        "frame-http",
        "2026-08-26T00:00:00+00:00",
        1.0,
        1.0,
        100,
        200,
        0,
        420,
        "vivo-s20",
        "local-secret",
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


class HttpControllerIntegrationTests(unittest.TestCase):
    def test_real_http_multipart_auth_decision_and_ack(self):
        with tempfile.TemporaryDirectory() as root:
            controller = PolicyController(
                Provider(), ControllerStore(Path(root) / "controller.sqlite3")
            )
            server = serve_controller(
                controller, host="127.0.0.1", port=0, bearer_token="fixture-secret"
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_address[1]}"
                client = RemotePolicyClient(
                    url,
                    device=device(),
                    ledger=ActionLedger(Path(root) / "ledger.jsonl"),
                    bearer_token="fixture-secret",
                )
                frame = observation()
                prediction = client.predict("Open Settings", frame, ())
                action = TapAction(10, 20)
                client.before_action_dispatch(prediction, action, frame)
                client.finalize_action(
                    prediction,
                    status="SUCCESS",
                    action_dispatch_ms=1.0,
                    next_observation=frame,
                )
                self.assertIsNone(client.last_ack_error)

                unauthorized = RemotePolicyClient(
                    url,
                    device=device(),
                    ledger=ActionLedger(Path(root) / "unauthorized.jsonl"),
                )
                with self.assertRaisesRegex(PolicyTransportError, "401"):
                    unauthorized.predict("Open Settings", frame, ())
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
