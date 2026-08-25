import json
import struct
import tempfile
import unittest
from pathlib import Path

from mobile_gui_vla_platform.contracts import DeviceInfo, DisplayInfo, Frame, TapAction
from mobile_gui_vla_platform.smoke import run_smoke


def png(width, height, marker):
    return b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + struct.pack(">II", width, height) + marker


class FakeAdapter:
    def __init__(self):
        self.captures = 0

    def screenshot(self):
        self.captures += 1
        return Frame(
            frame_id=f"frame-{self.captures}",
            capture_wall_time="2026-08-23T00:00:00+00:00",
            capture_monotonic_time=float(self.captures),
            capture_ms=10.0 + self.captures,
            width_px=1080,
            height_px=2400,
            orientation=0,
            density_dpi=420,
            device_alias="test-device",
            adb_endpoint="test-serial",
            png_bytes=png(1080, 2400, bytes([self.captures])),
        )

    def tap(self, x, y):
        TapAction(x, y).validate(self.get_display_info())
        return 3.5

    def get_display_info(self):
        return DisplayInfo(1080, 2400, 420, 0, 1080, 2400)

    def get_device_info(self):
        return DeviceInfo(
            "test-device",
            "test-serial",
            "emulator",
            "device",
            "Google",
            "Pixel 6",
            "13",
            "33",
            "sample/fingerprint",
            "EMULATOR",
        )


class SmokeTests(unittest.TestCase):
    def test_smoke_retains_frames_manifest_and_stage_timings(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "run"
            manifest = run_smoke(
                FakeAdapter(),
                output_dir=output,
                action=TapAction(540, 1200),
                settle_seconds=0,
            )
            self.assertTrue(manifest["observable_ui_change"])
            self.assertTrue((output / "screen_0.png").is_file())
            self.assertTrue((output / "screen_1.png").is_file())
            persisted = json.loads((output / "manifest.json").read_text())
            self.assertEqual(persisted["action"]["type"], "tap")
            self.assertEqual(
                set(persisted["timing_ms"]),
                {
                    "capture_before_ms",
                    "action_dispatch_ms",
                    "settle_ms",
                    "capture_after_ms",
                    "total_smoke_ms",
                },
            )


if __name__ == "__main__":
    unittest.main()
