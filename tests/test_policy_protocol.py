import hashlib
import struct
import unittest
from datetime import datetime, timedelta, timezone

from mobile_gui_vla_platform.policy_protocol import (
    PROTOCOL_VERSION,
    PolicyProtocolError,
    decode_multipart,
    encode_multipart,
    validate_step_request,
    validate_step_response,
)


def png(width=1080, height=2400, marker=b"x"):
    return b"\x89PNG\r\n\x1a\n" + b"\0" * 8 + struct.pack(">II", width, height) + marker


def metadata(image):
    return {
        "protocol_version": PROTOCOL_VERSION,
        "session_id": "session-1",
        "request_id": "request-1",
        "step_id": 0,
        "instruction": "Open Settings",
        "observation": {
            "frame_id": "frame-1",
            "sha256": hashlib.sha256(image).hexdigest(),
            "width_px": 1080,
            "height_px": 2400,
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


class PolicyProtocolTests(unittest.TestCase):
    def test_multipart_round_trip_and_request_validation(self):
        image = png()
        original = metadata(image)
        content_type, body = encode_multipart(original, image, boundary="fixture")
        decoded, decoded_image = decode_multipart(content_type, body)
        validated = validate_step_request(decoded, decoded_image)
        self.assertEqual(decoded, original)
        self.assertEqual(decoded_image, image)
        self.assertEqual(len(validated.request_hash), 64)

    def test_request_rejects_image_hash_and_geometry_mismatch(self):
        image = png()
        for field, value in (("sha256", "0" * 64), ("width_px", 1079)):
            with self.subTest(field=field):
                value_metadata = metadata(image)
                value_metadata["observation"][field] = value
                with self.assertRaises(PolicyProtocolError):
                    validate_step_request(value_metadata, image)

    def test_response_is_exact_bound_and_fresh(self):
        now = datetime(2026, 8, 26, tzinfo=timezone.utc)
        response = {
            "protocol_version": PROTOCOL_VERSION,
            "session_id": "session-1",
            "request_id": "request-1",
            "step_id": 0,
            "observation_sha256": "a" * 64,
            "action_id": "action-1",
            "action": {"type": "tap", "x_px": 1, "y_px": 2},
            "not_after": (now + timedelta(seconds=30)).isoformat(),
            "requires_confirmation": False,
            "reason_code": "TARGET_VISIBLE",
        }
        parsed = validate_step_response(
            response,
            session_id="session-1",
            request_id="request-1",
            step_id=0,
            observation_sha256="a" * 64,
            now=now,
        )
        self.assertEqual(parsed.action_id, "action-1")
        response["extra"] = True
        with self.assertRaisesRegex(PolicyProtocolError, "fields are not exact"):
            validate_step_response(
                response,
                session_id="session-1",
                request_id="request-1",
                step_id=0,
                observation_sha256="a" * 64,
                now=now,
            )

    def test_response_rejects_stale_or_mismatched_source(self):
        now = datetime(2026, 8, 26, tzinfo=timezone.utc)
        response = {
            "protocol_version": PROTOCOL_VERSION,
            "session_id": "session-1",
            "request_id": "request-1",
            "step_id": 0,
            "observation_sha256": "b" * 64,
            "action_id": "action-1",
            "action": {"type": "done"},
            "not_after": (now - timedelta(seconds=1)).isoformat(),
            "requires_confirmation": False,
            "reason_code": "DONE",
        }
        with self.assertRaises(PolicyProtocolError):
            validate_step_response(
                response,
                session_id="session-1",
                request_id="request-1",
                step_id=0,
                observation_sha256="a" * 64,
                now=now,
            )


if __name__ == "__main__":
    unittest.main()
