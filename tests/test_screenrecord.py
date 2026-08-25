import hashlib
import tempfile
import unittest
from pathlib import Path

from mobile_gui_vla_platform.screenrecord import (
    ADBScreenRecorder,
    build_visual_artifact_metadata,
    validate_mp4_container,
)


def box(box_type: bytes, payload: bytes = b"") -> bytes:
    return (8 + len(payload)).to_bytes(4, "big") + box_type + payload


class ScreenRecordTests(unittest.TestCase):
    def test_metadata_hashes_raw_mp4_without_live_adb(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "device_screen.mp4"
            payload = box(b"ftyp", b"mp42") + box(b"mdat", b"frame") + box(
                b"moov", b"index"
            )
            path.write_bytes(payload)
            artifact = build_visual_artifact_metadata(
                path,
                started_at="2026-08-25T00:00:00+00:00",
                stopped_at="2026-08-25T00:00:01+00:00",
                remote_path="/sdcard/fixture.mp4",
                requested_size="1080x2400",
                requested_bitrate=4_000_000,
                requested_time_limit_seconds=60,
            )
            self.assertEqual(artifact["bytes"], len(payload))
            self.assertEqual(artifact["sha256"], hashlib.sha256(payload).hexdigest())
            self.assertEqual(
                artifact["evidence_role"], "diagnostic_demo_not_clean_latency"
            )
            self.assertEqual(
                artifact["container_validation"],
                "iso_bmff_required_boxes_present",
            )
            self.assertEqual(artifact["top_level_boxes"], ["ftyp", "mdat", "moov"])

    def test_missing_moov_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "truncated.mp4"
            path.write_bytes(box(b"ftyp", b"mp42") + box(b"mdat", b"frame"))
            with self.assertRaisesRegex(ValueError, "moov"):
                validate_mp4_container(path)

    def test_truncated_box_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "truncated.mp4"
            path.write_bytes((100).to_bytes(4, "big") + b"ftyp" + b"short")
            with self.assertRaisesRegex(ValueError, "invalid MP4 box"):
                validate_mp4_container(path)

    def test_recording_configuration_is_bounded(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "video.mp4"
            with self.assertRaises(ValueError):
                ADBScreenRecorder(serial="fixture", host_path=path, size="bad")
            with self.assertRaises(ValueError):
                ADBScreenRecorder(
                    serial="fixture", host_path=path, time_limit_seconds=181
                )


if __name__ == "__main__":
    unittest.main()
