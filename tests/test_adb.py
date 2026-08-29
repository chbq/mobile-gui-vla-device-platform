import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

from mobile_gui_vla_platform.adb import (
    ADBDeviceAdapter,
    ADBError,
    discover_endpoints,
    discovery_main,
)


def fake_runner(command, timeout, text):
    args = list(command)
    if args[-2:] == ["devices", "-l"]:
        return subprocess.CompletedProcess(
            args,
            0,
            "List of devices attached\nemulator-5554 device product:sdk model:Pixel_6\n",
            "",
        )
    if args[-1:] == ["get-state"]:
        return subprocess.CompletedProcess(args, 0, "device\n", "")
    if args[-3:-1] == ["shell", "getprop"]:
        values = {
            "ro.kernel.qemu": "1",
            "ro.product.manufacturer": "Google",
            "ro.product.model": "Pixel 6",
            "ro.build.version.release": "13",
            "ro.build.version.sdk": "33",
            "ro.build.fingerprint": "sample/fingerprint",
        }
        return subprocess.CompletedProcess(args, 0, values.get(args[-1], "") + "\n", "")
    if args[-3:] == ["shell", "wm", "size"]:
        return subprocess.CompletedProcess(args, 0, "Physical size: 1080x2400\n", "")
    if args[-3:] == ["shell", "wm", "density"]:
        return subprocess.CompletedProcess(args, 0, "Physical density: 420\n", "")
    if args[-3:] == ["shell", "dumpsys", "input"]:
        return subprocess.CompletedProcess(args, 0, "SurfaceOrientation: 0\n", "")
    if len(args) >= 5 and args[-3:-1] == ["input", "keyevent"]:
        return subprocess.CompletedProcess(args, 0, "", "")
    if len(args) >= 6 and args[-3:-1] == ["input", "text"]:
        return subprocess.CompletedProcess(args, 0, "", "")
    if "input" in args and ("tap" in args or "swipe" in args):
        return subprocess.CompletedProcess(args, 0, "", "")
    return subprocess.CompletedProcess(args, 1, "", "unexpected command")


class ADBTests(unittest.TestCase):
    def test_discovery_queries_real_shape_without_exposing_shareable_serial(self) -> None:
        endpoints = discover_endpoints(shareable=True, runner=fake_runner)
        self.assertEqual(len(endpoints), 1)
        endpoint = endpoints[0]
        self.assertEqual(endpoint["endpoint_type"], "emulator")
        self.assertEqual(endpoint["android_version"], "13")
        self.assertEqual(endpoint["api_level"], "33")
        self.assertNotEqual(endpoint["adb_endpoint"], "emulator-5554")
        self.assertEqual(endpoint["display"]["width_px"], 1080)

    def test_device_adapter_alive(self) -> None:
        adapter = ADBDeviceAdapter("emulator-5554", runner=fake_runner)
        self.assertTrue(adapter.is_alive())

    def test_swipe_and_back_dispatch_only_frozen_device_actions(self) -> None:
        adapter = ADBDeviceAdapter("emulator-5554", runner=fake_runner)
        self.assertGreaterEqual(adapter.swipe(0, 0, 1079, 2399, 300), 0)
        self.assertGreaterEqual(adapter.back(), 0)

    def test_human_collection_type_and_home_dispatch(self) -> None:
        calls = []

        def recording_runner(command, timeout, text):
            calls.append(list(command))
            return fake_runner(command, timeout, text)

        adapter = ADBDeviceAdapter("emulator-5554", runner=recording_runner)
        self.assertGreaterEqual(adapter.type_text("synthetic value"), 0)
        self.assertGreaterEqual(adapter.home(), 0)
        self.assertIn(
            [
                "adb",
                "-s",
                "emulator-5554",
                "shell",
                "input",
                "text",
                "synthetic%svalue",
            ],
            calls,
        )
        self.assertIn(
            ["adb", "-s", "emulator-5554", "shell", "input", "keyevent", "HOME"],
            calls,
        )

        self.assertGreaterEqual(adapter.type_text("quote ' and $dollar"), 0)
        self.assertIn(
            [
                "adb",
                "-s",
                "emulator-5554",
                "shell",
                "input",
                "text",
                "'quote%s'\"'\"'%sand%s$dollar'",
            ],
            calls,
        )

    def test_type_validation_precedes_adb_dispatch(self) -> None:
        calls = []

        def recording_runner(command, timeout, text):
            calls.append(list(command))
            return fake_runner(command, timeout, text)

        adapter = ADBDeviceAdapter("emulator-5554", runner=recording_runner)
        with self.assertRaisesRegex(ValueError, "must not be empty"):
            adapter.type_text("")
        self.assertEqual(calls, [])

    def test_swipe_rejects_out_of_bounds_before_dispatch(self) -> None:
        adapter = ADBDeviceAdapter("emulator-5554", runner=fake_runner)
        with self.assertRaisesRegex(ValueError, "outside"):
            adapter.swipe(1080, 0, 1, 1, 300)

    def test_failed_discovery_retains_blocked_machine_record(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "devices.json"
            with mock.patch(
                "mobile_gui_vla_platform.adb.discover_endpoints",
                side_effect=ADBError("adb unavailable"),
            ):
                with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    exit_code = discovery_main(["--output", str(output)])
            self.assertEqual(exit_code, 2)
            self.assertIn('"status": "BLOCKED"', output.read_text())
            self.assertIn('"endpoints": []', output.read_text())


if __name__ == "__main__":
    unittest.main()
