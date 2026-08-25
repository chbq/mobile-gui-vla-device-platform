import struct
import unittest

from mobile_gui_vla_platform.contracts import Frame, TapAction
from mobile_gui_vla_platform.model_boundary import (
    FixtureTapModelClient,
    ModelBoundaryError,
    ModelPrediction,
    parse_tap_prediction,
    run_one_step,
)


def frame(marker: int = 1) -> Frame:
    png = (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00" * 8
        + struct.pack(">II", 1080, 2400)
        + bytes([marker])
    )
    return Frame(
        frame_id=f"frame-{marker}",
        capture_wall_time="2026-08-24T00:00:00+00:00",
        capture_monotonic_time=float(marker),
        capture_ms=10.0 + marker,
        width_px=1080,
        height_px=2400,
        orientation=0,
        density_dpi=420,
        device_alias="fixture-device",
        adb_endpoint="fixture-endpoint",
        png_bytes=png,
    )


class RecordingClient:
    def __init__(self) -> None:
        self.observation = None
        self.history = None

    def predict(self, instruction, observation, history):
        self.observation = observation
        self.history = history
        return ModelPrediction(
            structured_action={"type": "tap", "x_px": 540, "y_px": 880},
            raw_prediction="raw fixture payload",
        )


class RecordingAdapter:
    def __init__(self) -> None:
        self.frames = [frame(1), frame(2)]
        self.taps = []

    def screenshot(self):
        return self.frames.pop(0)

    def tap(self, x_px, y_px):
        TapAction(x_px, y_px).validate(
            type("Display", (), {"width_px": 1080, "height_px": 2400})()
        )
        self.taps.append((x_px, y_px))
        return 3.5


class ModelBoundaryTests(unittest.TestCase):
    def test_valid_tap_parses_in_original_frame_pixels(self) -> None:
        prediction = ModelPrediction(
            {"type": "tap", "x_px": 1079, "y_px": 2399}, "raw"
        )
        self.assertEqual(parse_tap_prediction(prediction, frame()), TapAction(1079, 2399))

    def test_unknown_action_is_rejected(self) -> None:
        prediction = ModelPrediction({"type": "swipe", "x_px": 1, "y_px": 2})
        with self.assertRaisesRegex(ModelBoundaryError, "unsupported"):
            parse_tap_prediction(prediction, frame())

    def test_missing_or_extra_fields_are_rejected(self) -> None:
        malformed = (
            {"type": "tap", "x_px": 1},
            {"type": "tap", "x_px": 1, "y_px": 2, "x_norm": 0.5},
            {"type": "tap", "x_px": 1, "y_px": 2, "coordinate_scale": 1000},
            {"type": "tap", "x_px": 1, "y_px": 2, 3: "invalid JSON key"},
        )
        for action in malformed:
            with self.subTest(action=action), self.assertRaises(ModelBoundaryError):
                parse_tap_prediction(ModelPrediction(action), frame())

    def test_non_integer_and_boolean_coordinates_are_rejected(self) -> None:
        for value in (0.5, "540", True):
            with self.subTest(value=value), self.assertRaises(ModelBoundaryError):
                parse_tap_prediction(
                    ModelPrediction({"type": "tap", "x_px": value, "y_px": 880}),
                    frame(),
                )

    def test_out_of_bounds_is_rejected_without_clipping(self) -> None:
        prediction = ModelPrediction({"type": "tap", "x_px": 1080, "y_px": 880})
        with self.assertRaisesRegex(ModelBoundaryError, "outside"):
            parse_tap_prediction(prediction, frame())

    def test_fixture_client_is_explicit_and_retains_structured_output(self) -> None:
        prediction = FixtureTapModelClient(540, 880).predict("tap", frame(), ())
        self.assertEqual(prediction.structured_action["x_px"], 540)
        self.assertIn("fixture_static_tap", prediction.raw_prediction)

    def test_one_step_preserves_observation_provenance_and_dispatches_once(self) -> None:
        adapter = RecordingAdapter()
        client = RecordingClient()
        result = run_one_step(
            adapter,
            client,
            instruction="Open Network & internet",
            settle_seconds=0,
        )
        self.assertIs(client.observation, result.observation)
        self.assertEqual(client.history, ())
        self.assertEqual(adapter.taps, [(540, 880)])
        self.assertEqual(result.action, TapAction(540, 880))
        manifest = result.to_manifest()
        self.assertEqual(manifest["coordinate_contract"], "original_screenshot_pixels")
        self.assertEqual(manifest["prediction"]["raw_prediction"], "raw fixture payload")
        self.assertTrue(manifest["observable_ui_change"])
        self.assertEqual(
            set(manifest["timing_ms"]),
            {
                "capture_before_ms",
                "model_predict_ms",
                "action_parse_validate_ms",
                "action_dispatch_ms",
                "settle_ms",
                "total_step_ms",
                "capture_after_ms",
            },
        )

    def test_one_step_rejects_invalid_prediction_before_device_tap(self) -> None:
        adapter = RecordingAdapter()
        client = FixtureTapModelClient(1080, 880)
        with self.assertRaises(ModelBoundaryError):
            run_one_step(adapter, client, instruction="tap", settle_seconds=0)
        self.assertEqual(adapter.taps, [])


if __name__ == "__main__":
    unittest.main()
