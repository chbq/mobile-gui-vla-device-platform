import json
import struct
import tempfile
import unittest
from pathlib import Path

from mobile_gui_vla_platform.contracts import Frame
from mobile_gui_vla_platform.model_boundary import ModelPrediction
from mobile_gui_vla_platform.trajectory import (
    FixtureSequenceModelClient,
    TrajectoryRecorder,
    run_trajectory,
)


def make_frame(marker: int, frame_id: str | None = None) -> Frame:
    png = (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00" * 8
        + struct.pack(">II", 1080, 2400)
        + bytes([marker])
    )
    return Frame(
        frame_id or f"frame-{marker}",
        f"2026-08-25T00:00:0{marker}+00:00",
        float(marker),
        10.0 + marker,
        1080,
        2400,
        0,
        420,
        "fixture-device",
        "fixture-endpoint",
        png,
    )


class FakeAdapter:
    def __init__(self, fail_capture_at=None):
        self.capture_index = 0
        self.calls = []
        self.fail_capture_at = fail_capture_at

    def screenshot(self):
        self.capture_index += 1
        if self.capture_index == self.fail_capture_at:
            raise RuntimeError("scripted device capture failure")
        return make_frame(self.capture_index)

    def tap(self, x, y):
        self.calls.append(("tap", x, y))
        return 1.0

    def swipe(self, x0, y0, x1, y1, duration):
        self.calls.append(("swipe", x0, y0, x1, y1, duration))
        return 2.0

    def back(self):
        self.calls.append(("back",))
        return 3.0


class NativeProvenanceClient:
    def __init__(self):
        self.index = 0

    def predict(self, instruction, observation, history):
        del instruction, observation, history
        if self.index == 0:
            self.index += 1
            return ModelPrediction(
                {"type": "tap", "x_px": 5, "y_px": 6},
                raw_prediction="native payload",
                model_native_action={"point": [50, 60]},
                model_native_coordinate_space={"width": 1000, "height": 1000},
                coordinate_transform={"kind": "scale_to_original_pixels"},
                model_id="fixture-native-provenance",
                request_id="request-1",
            )
        return ModelPrediction({"type": "done"}, raw_prediction="done")


def recorder(root: str) -> TrajectoryRecorder:
    return TrajectoryRecorder(
        Path(root) / "trajectory",
        instruction="fixture instruction",
        device={"device_alias": "fixture-device"},
        model={"model_id": "scripted-fixture-not-a-model"},
    )


class TrajectoryTests(unittest.TestCase):
    def test_runner_executes_swipe_back_wait_then_done(self):
        actions = [
            {
                "type": "swipe",
                "x0_px": 500,
                "y0_px": 1800,
                "x1_px": 500,
                "y1_px": 700,
                "duration_ms": 300,
            },
            {"type": "key", "key": "BACK"},
            {"type": "wait", "duration_ms": 0},
            {"type": "done"},
        ]
        with tempfile.TemporaryDirectory() as root:
            adapter = FakeAdapter()
            target = recorder(root)
            result = run_trajectory(
                adapter,
                FixtureSequenceModelClient(actions),
                target,
                instruction="fixture instruction",
                max_steps=5,
                post_action_settle_seconds=0,
            )
            self.assertEqual(result.termination_reason, "DONE")
            self.assertEqual(result.step_count, 3)
            self.assertEqual(adapter.calls[0][0], "swipe")
            self.assertEqual(adapter.calls[1], ("back",))
            self.assertEqual(len(target.steps_path.read_text().splitlines()), 3)
            self.assertEqual(len(list(target.frames_dir.glob("*.png"))), 4)

    def test_prediction_and_frame_provenance_are_explicit(self):
        actions = [{"type": "tap", "x_px": 5, "y_px": 6}, {"type": "done"}]
        with tempfile.TemporaryDirectory() as root:
            target = recorder(root)
            run_trajectory(
                FakeAdapter(),
                FixtureSequenceModelClient(actions),
                target,
                instruction="fixture instruction",
                max_steps=2,
                post_action_settle_seconds=0,
            )
            step = json.loads(target.steps_path.read_text().splitlines()[0])
            prediction = step["prediction"]
            self.assertEqual(
                prediction["prediction_source_frame_id"], step["frame_t"]["frame_id"]
            )
            self.assertEqual(
                prediction["prediction_source_frame_sha256"],
                step["frame_t"]["sha256"],
            )
            self.assertEqual(prediction["model_id"], "scripted-fixture-not-a-model")
            self.assertIsNone(prediction["model_native_action"])
            self.assertEqual(step["canonical_action"]["type"], "tap")

    def test_model_supplied_native_provenance_is_retained_without_invention(self):
        with tempfile.TemporaryDirectory() as root:
            target = recorder(root)
            run_trajectory(
                FakeAdapter(),
                NativeProvenanceClient(),
                target,
                instruction="fixture instruction",
                max_steps=2,
                post_action_settle_seconds=0,
            )
            step = json.loads(target.steps_path.read_text().splitlines()[0])
            prediction = step["prediction"]
            self.assertEqual(prediction["model_native_action"], {"point": [50, 60]})
            self.assertEqual(
                prediction["model_native_coordinate_space"],
                {"width": 1000, "height": 1000},
            )
            self.assertEqual(
                prediction["coordinate_transform"],
                {"kind": "scale_to_original_pixels"},
            )
            self.assertEqual(prediction["request_id"], "request-1")

    def test_later_action_failure_retains_flushed_prior_transition(self):
        actions = [
            {"type": "tap", "x_px": 5, "y_px": 6},
            {"type": "tap", "x_px": 1080, "y_px": 6},
        ]
        with tempfile.TemporaryDirectory() as root:
            target = recorder(root)
            result = run_trajectory(
                FakeAdapter(),
                FixtureSequenceModelClient(actions),
                target,
                instruction="fixture instruction",
                max_steps=3,
                post_action_settle_seconds=0,
            )
            self.assertEqual(result.status, "ERROR")
            self.assertEqual(result.termination_reason, "ACTION_ERROR")
            self.assertEqual(result.step_count, 1)
            lines = target.steps_path.read_text().splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["step_index"], 0)
            summary = json.loads(target.summary_path.read_text())
            self.assertEqual(summary["step_count"], 1)
            self.assertEqual(summary["status"], "ERROR")

    def test_max_steps_is_explicit_terminal_reason(self):
        actions = [
            {"type": "wait", "duration_ms": 0},
            {"type": "wait", "duration_ms": 0},
            {"type": "done"},
        ]
        with tempfile.TemporaryDirectory() as root:
            target = recorder(root)
            result = run_trajectory(
                FakeAdapter(),
                FixtureSequenceModelClient(actions),
                target,
                instruction="fixture instruction",
                max_steps=2,
                post_action_settle_seconds=0,
            )
            self.assertEqual(result.status, "COMPLETE")
            self.assertEqual(result.termination_reason, "MAX_STEPS")
            self.assertEqual(result.step_count, 2)

    def test_model_failure_is_explicit(self):
        with tempfile.TemporaryDirectory() as root:
            target = recorder(root)
            result = run_trajectory(
                FakeAdapter(),
                FixtureSequenceModelClient([]),
                target,
                instruction="fixture instruction",
                max_steps=2,
                post_action_settle_seconds=0,
            )
            self.assertEqual(result.status, "ERROR")
            self.assertEqual(result.termination_reason, "MODEL_ERROR")
            self.assertEqual(result.step_count, 0)

    def test_device_failure_after_success_retains_prior_transition(self):
        actions = [
            {"type": "tap", "x_px": 5, "y_px": 6},
            {"type": "key", "key": "BACK"},
        ]
        with tempfile.TemporaryDirectory() as root:
            target = recorder(root)
            result = run_trajectory(
                FakeAdapter(fail_capture_at=3),
                FixtureSequenceModelClient(actions),
                target,
                instruction="fixture instruction",
                max_steps=2,
                post_action_settle_seconds=0,
            )
            self.assertEqual(result.status, "ERROR")
            self.assertEqual(result.termination_reason, "DEVICE_ERROR")
            self.assertEqual(result.step_count, 1)
            self.assertEqual(len(target.steps_path.read_text().splitlines()), 1)

    def test_human_stop_is_supported_by_trajectory_schema(self):
        with tempfile.TemporaryDirectory() as root:
            target = recorder(root)
            target.finish(status="ABORTED", termination_reason="HUMAN_STOP")
            summary = json.loads(target.summary_path.read_text())
            self.assertEqual(summary["status"], "ABORTED")
            self.assertEqual(summary["termination_reason"], "HUMAN_STOP")

    def test_frame_id_cannot_silently_alias_different_bytes(self):
        with tempfile.TemporaryDirectory() as root:
            target = recorder(root)
            target.save_frame(make_frame(1, "same-frame"))
            with self.assertRaisesRegex(ValueError, "different bytes"):
                target.save_frame(make_frame(2, "same-frame"))


if __name__ == "__main__":
    unittest.main()
