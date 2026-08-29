"""Safety-aware trajectory loop for remote policy execution."""

from __future__ import annotations

import time
from typing import Any, Callable, Mapping

from .contracts import DoneAction, WaitAction
from .model_boundary import ModelBoundaryError, parse_action_prediction
from .remote_policy import RemotePolicyClient
from .trajectory import (
    TrajectoryRecorder,
    TrajectoryRunResult,
    _execute_action,
    _prediction_provenance,
    _result,
)


StopPredicate = Callable[[], bool]


def run_gateway_trajectory(
    adapter: Any,
    client: RemotePolicyClient,
    recorder: TrajectoryRecorder,
    *,
    instruction: str,
    max_steps: int,
    post_action_settle_seconds: float = 0.5,
    should_stop: StopPredicate | None = None,
) -> TrajectoryRunResult:
    """Run a bounded remote loop with durable dispatch and human-stop gates."""

    if not instruction.strip():
        raise ValueError("instruction must not be empty")
    if type(max_steps) is not int or max_steps <= 0:
        raise ValueError("max_steps must be a positive integer")
    if post_action_settle_seconds < 0:
        raise ValueError("post_action_settle_seconds must be non-negative")
    stop = should_stop or (lambda: False)
    if stop():
        recorder.finish(status="ABORTED", termination_reason="HUMAN_STOP")
        return _result(recorder)

    try:
        current_frame = adapter.screenshot()
    except Exception as exc:
        recorder.finish(status="ERROR", termination_reason="DEVICE_ERROR", error=str(exc))
        return _result(recorder)
    current_metadata = recorder.save_frame(current_frame)
    history: list[Mapping[str, Any]] = []

    for step_index in range(max_steps):
        if stop():
            recorder.finish(status="ABORTED", termination_reason="HUMAN_STOP")
            return _result(recorder)
        step_start = time.monotonic()
        predict_start = time.monotonic()
        try:
            prediction = client.predict(instruction, current_frame, tuple(history))
        except Exception as exc:
            recorder.finish(
                status="ERROR", termination_reason="MODEL_ERROR", error=str(exc)
            )
            return _result(recorder)
        model_predict_ms = (time.monotonic() - predict_start) * 1000.0

        parse_start = time.monotonic()
        try:
            action = parse_action_prediction(prediction, current_frame)
        except ModelBoundaryError as exc:
            client.finalize_action(prediction, status="FAILED", error=str(exc))
            recorder.finish(
                status="ERROR", termination_reason="ACTION_ERROR", error=str(exc)
            )
            return _result(recorder)
        parse_ms = (time.monotonic() - parse_start) * 1000.0
        if stop():
            client.finalize_action(
                prediction,
                status="FAILED",
                error="human stop requested before action dispatch",
            )
            recorder.finish(status="ABORTED", termination_reason="HUMAN_STOP")
            return _result(recorder)

        if isinstance(action, DoneAction):
            client.finalize_action(prediction, status="DONE")
            recorder.finish(status="COMPLETE", termination_reason="DONE")
            return _result(recorder)

        dispatch_started = False
        try:
            client.before_action_dispatch(prediction, action, current_frame)
            dispatch_started = True
            action_dispatch_ms, control_wait_ms = _execute_action(adapter, action)
            settle_start = time.monotonic()
            if not isinstance(action, WaitAction):
                time.sleep(post_action_settle_seconds)
            settle_ms = (time.monotonic() - settle_start) * 1000.0
            next_frame = adapter.screenshot()
        except PermissionError as exc:
            client.finalize_action(prediction, status="FAILED", error=str(exc))
            recorder.finish(
                status="ERROR", termination_reason="ACTION_ERROR", error=str(exc)
            )
            return _result(recorder)
        except Exception as exc:
            if dispatch_started:
                client.finalize_action(prediction, status="FAILED", error=str(exc))
            recorder.finish(
                status="ERROR", termination_reason="DEVICE_ERROR", error=str(exc)
            )
            return _result(recorder)

        next_metadata = recorder.save_frame(next_frame)
        client.finalize_action(
            prediction,
            status="SUCCESS",
            action_dispatch_ms=action_dispatch_ms,
            next_observation=next_frame,
        )
        transition = {
            "step_index": step_index,
            "frame_t": current_metadata,
            "prediction": _prediction_provenance(prediction, current_metadata),
            "canonical_action": action.to_dict(),
            "execution": {
                "status": "SUCCESS",
                "error": None,
                "controller_ack_error": client.last_ack_error,
            },
            "timing_ms": {
                "capture_frame_t_ms": current_frame.capture_ms,
                "model_predict_ms": model_predict_ms,
                "action_parse_validate_ms": parse_ms,
                "action_dispatch_ms": action_dispatch_ms,
                "control_wait_ms": control_wait_ms,
                "post_action_settle_ms": settle_ms,
                "capture_frame_t_plus_1_ms": next_frame.capture_ms,
                "total_transition_ms": (time.monotonic() - step_start) * 1000.0,
            },
            "frame_t_plus_1": next_metadata,
            "human_intervention": None,
            "progress_label": None,
            "failure_label": None,
            "notes": None,
        }
        recorder.append_transition(transition)
        history.append(
            {
                "step_index": step_index,
                "frame_t_id": current_frame.frame_id,
                "frame_t_plus_1_id": next_frame.frame_id,
                "canonical_action": action.to_dict(),
            }
        )
        current_frame = next_frame
        current_metadata = next_metadata

    recorder.finish(status="COMPLETE", termination_reason="MAX_STEPS")
    return _result(recorder)
