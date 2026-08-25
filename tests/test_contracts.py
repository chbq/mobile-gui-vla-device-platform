import unittest

from mobile_gui_vla_platform.adb import ADBDeviceAdapter
from mobile_gui_vla_platform.contracts import DisplayInfo, TapAction


class ContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.display = DisplayInfo(1080, 2400, 420, 0, 1080, 2400)

    def test_pixel_coordinates_accept_edges(self) -> None:
        TapAction(0, 0).validate(self.display)
        TapAction(1079, 2399).validate(self.display)

    def test_pixel_coordinates_reject_out_of_bounds(self) -> None:
        for action in (
            TapAction(-1, 0),
            TapAction(0, -1),
            TapAction(1080, 0),
            TapAction(0, 2400),
        ):
            with self.subTest(action=action), self.assertRaises(ValueError):
                action.validate(self.display)

    def test_display_size_prefers_override(self) -> None:
        parsed = ADBDeviceAdapter._parse_size(
            "Physical size: 1080x2400\nOverride size: 720x1600"
        )
        self.assertEqual(parsed, (720, 1600, 1080, 2400))

    def test_display_size_rejects_unparseable_output(self) -> None:
        with self.assertRaises(Exception):
            ADBDeviceAdapter._parse_size("unknown")

    def test_display_orientation_parses_active_android_13_viewport(self) -> None:
        output = (
            "Viewport INTERNAL: displayId=0, uniqueId=local:1, orientation=1, "
            "logicalFrame=[0, 0, 2400, 1080], isActive=[1]"
        )
        self.assertEqual(ADBDeviceAdapter._parse_orientation(output), 1)


if __name__ == "__main__":
    unittest.main()
