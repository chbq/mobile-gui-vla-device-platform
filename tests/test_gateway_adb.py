import subprocess
import unittest

from mobile_gui_vla_platform.gateway_adb import GatewayADBDeviceAdapter


def android_16_runner(command, timeout, text):
    del timeout, text
    args = list(command)
    if args[-4:] == ["shell", "dumpsys", "window", "windows"]:
        return subprocess.CompletedProcess(args, 0, "WINDOW MANAGER WINDOWS\n", "")
    if args[-4:] == ["shell", "dumpsys", "activity", "activities"]:
        output = (
            "topResumedActivity=ActivityRecord{9175120 u0 "
            "com.android.settings/.homepage.SettingsHomepageActivity t25 d0}\n"
        )
        return subprocess.CompletedProcess(args, 0, output, "")
    return subprocess.CompletedProcess(args, 1, "", "unexpected command")


class GatewayADBTests(unittest.TestCase):
    def test_android_16_falls_back_to_top_resumed_activity(self):
        adapter = GatewayADBDeviceAdapter("vivo-serial", runner=android_16_runner)

        self.assertEqual(adapter.get_foreground_package(), "com.android.settings")


if __name__ == "__main__":
    unittest.main()
