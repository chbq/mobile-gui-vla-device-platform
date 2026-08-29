import struct
import unittest
from typing import get_args

from mobile_gui_vla_platform.adb import ADBDeviceAdapter
from mobile_gui_vla_platform.contracts import (
    BackAction,
    CanonicalAction,
    DoneAction,
    Frame,
    HomeAction,
    HumanDeviceControlAction,
    SwipeAction,
    TapAction,
    TypeAction,
    WaitAction,
)
from mobile_gui_vla_platform.model_boundary import (
    ModelBoundaryError,
    ModelPrediction,
    parse_action_prediction,
)


def frame() -> Frame:
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + struct.pack(">II", 1080, 2400)
    return Frame(
        "action-frame",
        "2026-08-25T00:00:00+00:00",
        1.0,
        1.0,
        1080,
        2400,
        0,
        420,
        "fixture",
        "fixture-endpoint",
        png,
    )


class CanonicalActionV02Tests(unittest.TestCase):
    def parse(self, value):
        return parse_action_prediction(ModelPrediction(value), frame())

    def test_all_five_canonical_actions_parse_strictly(self):
        cases = (
            ({"type": "tap", "x_px": 0, "y_px": 2399}, TapAction(0, 2399)),
            (
                {
                    "type": "swipe",
                    "x0_px": 1079,
                    "y0_px": 2399,
                    "x1_px": 0,
                    "y1_px": 0,
                    "duration_ms": 300,
                },
                SwipeAction(1079, 2399, 0, 0, 300),
            ),
            ({"type": "key", "key": "BACK"}, BackAction()),
            ({"type": "wait", "duration_ms": 0}, WaitAction(0)),
            ({"type": "done"}, DoneAction()),
        )
        for structured, expected in cases:
            with self.subTest(structured=structured):
                self.assertEqual(self.parse(structured), expected)

    def test_missing_extra_unknown_and_non_back_key_are_rejected(self):
        malformed = (
            {"type": "tap", "x_px": 1},
            {"type": "done", "reason": "invented"},
            {"type": "wait", "duration_ms": 1, "extra": True},
            {"type": "key", "key": "HOME"},
            {"type": "text", "text": "not authorized"},
        )
        for structured in malformed:
            with self.subTest(structured=structured), self.assertRaises(
                ModelBoundaryError
            ):
                self.parse(structured)

    def test_boolean_non_integer_and_duration_bounds_are_rejected(self):
        malformed = (
            {"type": "tap", "x_px": True, "y_px": 1},
            {"type": "wait", "duration_ms": 60_001},
            {
                "type": "swipe",
                "x0_px": 0,
                "y0_px": 0,
                "x1_px": 1,
                "y1_px": 1,
                "duration_ms": 0,
            },
        )
        for structured in malformed:
            with self.subTest(structured=structured), self.assertRaises(
                ModelBoundaryError
            ):
                self.parse(structured)

    def test_swipe_coordinates_reject_out_of_bounds_without_clipping(self):
        structured = {
            "type": "swipe",
            "x0_px": 1080,
            "y0_px": 0,
            "x1_px": 1,
            "y1_px": 1,
            "duration_ms": 1,
        }
        with self.assertRaisesRegex(ModelBoundaryError, "outside"):
            self.parse(structured)

    def test_wait_and_done_are_not_device_adapter_methods(self):
        self.assertFalse(hasattr(ADBDeviceAdapter, "wait"))
        self.assertFalse(hasattr(ADBDeviceAdapter, "done"))

    def test_human_collection_primitives_validate_without_expanding_model_parser(self):
        self.assertEqual(
            TypeAction("synthetic value").to_dict(),
            {"type": "type", "text": "synthetic value"},
        )
        TypeAction("synthetic value").validate()
        self.assertEqual(HomeAction().to_dict(), {"type": "key", "key": "HOME"})
        self.assertEqual(
            set(get_args(HumanDeviceControlAction)), {TypeAction, HomeAction}
        )
        self.assertNotIn(TypeAction, get_args(CanonicalAction))
        self.assertNotIn(HomeAction, get_args(CanonicalAction))
        TypeAction("x" * 1_024).validate()
        for invalid in ("", "line\nbreak", "非ASCII", "x" * 1_025, 123):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                TypeAction(invalid).validate()
        for structured in (
            {"type": "type", "text": "not model-authorized"},
            {"type": "key", "key": "HOME"},
        ):
            with self.subTest(structured=structured), self.assertRaises(
                ModelBoundaryError
            ):
                self.parse(structured)


if __name__ == "__main__":
    unittest.main()
