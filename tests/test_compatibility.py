import json
import struct
import unittest

from mobile_gui_vla_platform.compatibility import probe_device_capabilities
from mobile_gui_vla_platform.contracts import DeviceInfo, DisplayInfo, Frame
from mobile_gui_vla_platform.gateway import admit_device


class ProbeAdapter:
    adb_path = "fixture-adb-that-does-not-exist"

    def __init__(self):
        self.capture_index = 0

    def is_alive(self):
        return True

    def screenshot(self):
        self.capture_index += 1
        image = (
            b"\x89PNG\r\n\x1a\n"
            + b"\0" * 8
            + struct.pack(">II", 1260, 2800)
            + bytes([self.capture_index])
        )
        return Frame(
            f"frame-{self.capture_index}",
            "2026-08-26T00:00:00+00:00",
            float(self.capture_index),
            1.0,
            1260,
            2800,
            0,
            460,
            "vivo-s20",
            "raw-secret-serial",
            image,
        )

    def get_device_info(self):
        return DeviceInfo(
            "vivo-s20",
            "raw-secret-serial",
            "physical",
            "device",
            "vivo",
            "V2429A",
            "15",
            "35",
            "raw-secret-build-fingerprint",
            "USB",
        )

    def get_display_info(self):
        return DisplayInfo(1260, 2800, 460, 0, 1260, 2800)

    def get_kernel_release(self):
        return "6.1.0-fixture"

    def get_selinux_mode(self):
        return "Enforcing"


class CompatibilityTests(unittest.TestCase):
    def test_manifest_is_capability_first_and_secret_safe(self):
        adapter = ProbeAdapter()
        manifest = probe_device_capabilities(adapter, adapter.screenshot())
        rendered = json.dumps(manifest.policy_device())
        self.assertEqual(manifest.shareable["android_api"], 35)
        self.assertEqual(manifest.shareable["kernel_release"], "6.1.0-fixture")
        self.assertEqual(manifest.shareable["selinux_mode"], "Enforcing")
        self.assertNotIn("raw-secret-serial", rendered)
        self.assertNotIn("raw-secret-build-fingerprint", rendered)
        self.assertEqual(len(manifest.capabilities_hash), 64)

    def test_read_only_admission_checks_identity_and_redacts_report(self):
        result = admit_device(
            ProbeAdapter(), expected_manufacturer="vivo", expected_model="V2429A"
        )
        report = json.dumps(result.to_dict())
        self.assertEqual(result.status, "READ_ONLY_READY")
        self.assertNotIn("raw-secret-serial", report)
        self.assertNotIn("raw-secret-build-fingerprint", report)
        self.assertIn("host", result.to_dict())


if __name__ == "__main__":
    unittest.main()
