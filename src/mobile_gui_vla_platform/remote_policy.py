"""Outbound policy client and durable local action-id ledger."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence

from .contracts import CanonicalAction, Frame
from .model_boundary import ModelPrediction
from .policy_protocol import (
    PROTOCOL_VERSION,
    PolicyProtocolError,
    encode_multipart,
    sha256_hex,
    validate_step_response,
)


class PolicyTransportError(RuntimeError):
    """Raised when the controller cannot return a valid HTTP response."""


class HttpTransport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        body: bytes,
        headers: Mapping[str, str],
        timeout: float,
    ) -> tuple[int, Mapping[str, str], bytes]: ...


class UrllibTransport:
    def request(
        self,
        method: str,
        url: str,
        body: bytes,
        headers: Mapping[str, str],
        timeout: float,
    ) -> tuple[int, Mapping[str, str], bytes]:
        request = urllib.request.Request(
            url, data=body, headers=dict(headers), method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as exc:
            code = exc.code
            headers = dict(exc.headers)
            try:
                payload = exc.read(64 * 1024)
            finally:
                exc.close()
            return code, headers, payload
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise PolicyTransportError(f"controller request failed: {exc}") from exc


class ActionLedger:
    """Append/fsync every action transition before device dispatch."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(exist_ok=True)
        self._lock = threading.Lock()
        self._states: dict[str, str] = {}
        for line_number, line in enumerate(
            self.path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                action_id = event["action_id"]
                state = event["state"]
            except (json.JSONDecodeError, KeyError, TypeError) as exc:
                raise PolicyProtocolError(
                    f"invalid action ledger line {line_number}"
                ) from exc
            if not isinstance(action_id, str) or not isinstance(state, str):
                raise PolicyProtocolError(
                    f"invalid action ledger line {line_number}"
                )
            self._states[action_id] = state

    def state(self, action_id: str) -> str | None:
        return self._states.get(action_id)

    def reserve(self, action_id: str, details: Mapping[str, Any]) -> None:
        with self._lock:
            if action_id in self._states:
                raise PolicyProtocolError(
                    f"action_id {action_id!r} already exists in local ledger"
                )
            self._append(action_id, "RESERVED", details)

    def mark_dispatching(self, action_id: str) -> None:
        with self._lock:
            if self._states.get(action_id) != "RESERVED":
                raise PolicyProtocolError(
                    f"action_id {action_id!r} is not in RESERVED state"
                )
            self._append(action_id, "DISPATCHING", {})

    def mark_terminal(
        self, action_id: str, state: str, details: Mapping[str, Any]
    ) -> None:
        if state not in {"EXECUTED", "FAILED", "DONE"}:
            raise ValueError(f"unsupported terminal ledger state: {state}")
        with self._lock:
            current = self._states.get(action_id)
            if current not in {"RESERVED", "DISPATCHING"}:
                raise PolicyProtocolError(
                    f"action_id {action_id!r} cannot become {state} from {current}"
                )
            self._append(action_id, state, details)

    def _append(
        self, action_id: str, state: str, details: Mapping[str, Any]
    ) -> None:
        event = {
            "action_id": action_id,
            "state": state,
            "recorded_unix_ns": time.time_ns(),
            "details": dict(details),
        }
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(
                json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n"
            )
            stream.flush()
            os.fsync(stream.fileno())
        self._states[action_id] = state


@dataclass(frozen=True)
class PendingDecision:
    action_id: str
    request_id: str
    step_id: int
    observation_sha256: str
    action: Mapping[str, Any]
    not_after: str


class RemotePolicyClient:
    """ModelClient implementation for the versioned outbound controller API."""

    def __init__(
        self,
        controller_url: str,
        *,
        device: Mapping[str, Any],
        ledger: ActionLedger,
        bearer_token: str | None = None,
        session_id: str | None = None,
        request_timeout_seconds: float = 35.0,
        deadline_ms: int = 30_000,
        history_limit: int = 8,
        transport: HttpTransport | None = None,
    ) -> None:
        if not controller_url.startswith(("http://", "https://")):
            raise ValueError("controller_url must use http or https")
        if deadline_ms <= 0:
            raise ValueError("deadline_ms must be positive")
        if not 0 <= history_limit <= 32:
            raise ValueError("history_limit must be in [0, 32]")
        self.controller_url = controller_url.rstrip("/")
        self.device = dict(device)
        self.ledger = ledger
        self.bearer_token = bearer_token
        self.session_id = session_id or str(uuid.uuid4())
        self.request_timeout_seconds = request_timeout_seconds
        self.deadline_ms = deadline_ms
        self.history_limit = history_limit
        self.transport = transport or UrllibTransport()
        self._next_step_id = 0
        self._pending: PendingDecision | None = None
        self.last_ack_error: str | None = None

    def _headers(self, content_type: str) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Content-Type": content_type,
            "User-Agent": "mobile-gui-vla-device-platform/0.2",
        }
        if self.bearer_token:
            headers["Authorization"] = f"Bearer {self.bearer_token}"
        return headers

    def predict(
        self,
        instruction: str,
        observation: Frame,
        history: Sequence[Mapping[str, Any]],
    ) -> ModelPrediction:
        if self._pending is not None:
            raise PolicyProtocolError("previous policy decision has not been finalized")
        request_id = str(uuid.uuid4())
        step_id = self._next_step_id
        digest = sha256_hex(observation.png_bytes)
        metadata = {
            "protocol_version": PROTOCOL_VERSION,
            "session_id": self.session_id,
            "request_id": request_id,
            "step_id": step_id,
            "instruction": instruction,
            "observation": {
                "frame_id": observation.frame_id,
                "sha256": digest,
                "width_px": observation.width_px,
                "height_px": observation.height_px,
                "orientation": observation.orientation,
                "mime_type": "image/png",
                "captured_at": observation.capture_wall_time,
            },
            "device": dict(self.device),
            "history_tail": (
                [dict(item) for item in history[-self.history_limit :]]
                if self.history_limit
                else []
            ),
            "deadline_ms": self.deadline_ms,
        }
        content_type, body = encode_multipart(metadata, observation.png_bytes)
        status, _, response_body = self.transport.request(
            "POST",
            f"{self.controller_url}/v1/policy/step",
            body,
            self._headers(content_type),
            self.request_timeout_seconds,
        )
        if status != 200:
            detail = response_body.decode("utf-8", "replace")[:1000]
            raise PolicyTransportError(f"controller returned HTTP {status}: {detail}")
        try:
            payload = json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PolicyProtocolError("controller response is not UTF-8 JSON") from exc
        decision = validate_step_response(
            payload,
            session_id=self.session_id,
            request_id=request_id,
            step_id=step_id,
            observation_sha256=digest,
        )
        if decision.requires_confirmation:
            raise PolicyProtocolError(
                "controller requested local confirmation; unattended dispatch denied"
            )
        self.ledger.reserve(
            decision.action_id,
            {
                "session_id": self.session_id,
                "request_id": request_id,
                "step_id": step_id,
                "observation_sha256": digest,
                "action_sha256": hashlib.sha256(
                    json.dumps(
                        decision.action, sort_keys=True, separators=(",", ":")
                    ).encode("utf-8")
                ).hexdigest(),
            },
        )
        self._pending = PendingDecision(
            action_id=decision.action_id,
            request_id=request_id,
            step_id=step_id,
            observation_sha256=digest,
            action=decision.action,
            not_after=decision.not_after,
        )
        return ModelPrediction(
            structured_action=decision.action,
            raw_prediction=json.dumps(payload, sort_keys=True),
            model_native_action=decision.action,
            model_native_coordinate_space="original_screenshot_pixels",
            coordinate_transform={"kind": "identity"},
            model_id="remote-policy-controller",
            request_id=request_id,
        )

    def before_action_dispatch(
        self,
        prediction: ModelPrediction,
        action: CanonicalAction,
        observation: Frame,
    ) -> None:
        pending = self._require_pending(prediction, observation)
        if action.to_dict() != dict(pending.action):
            raise PolicyProtocolError("parsed action differs from reserved action")
        self.ledger.mark_dispatching(pending.action_id)

    def finalize_action(
        self,
        prediction: ModelPrediction,
        *,
        status: str,
        action_dispatch_ms: float | None = None,
        next_observation: Frame | None = None,
        error: str | None = None,
    ) -> None:
        pending = self._pending
        if pending is None or prediction.request_id != pending.request_id:
            raise PolicyProtocolError("no matching pending action to finalize")
        terminal = "DONE" if status == "DONE" else (
            "EXECUTED" if status == "SUCCESS" else "FAILED"
        )
        next_hash = (
            sha256_hex(next_observation.png_bytes)
            if next_observation is not None
            else None
        )
        details = {
            "status": status,
            "action_dispatch_ms": action_dispatch_ms,
            "next_observation_sha256": next_hash,
            "error": error,
        }
        self.ledger.mark_terminal(pending.action_id, terminal, details)
        ack = {
            "protocol_version": PROTOCOL_VERSION,
            "session_id": self.session_id,
            "request_id": pending.request_id,
            "step_id": pending.step_id,
            "action_id": pending.action_id,
            "observation_sha256": pending.observation_sha256,
            **details,
        }
        self._pending = None
        self._next_step_id += 1
        rendered = json.dumps(ack, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        try:
            code, _, payload = self.transport.request(
                "POST",
                f"{self.controller_url}/v1/policy/ack",
                rendered,
                self._headers("application/json"),
                self.request_timeout_seconds,
            )
            if code not in {200, 204}:
                raise PolicyTransportError(
                    f"ACK returned HTTP {code}: "
                    f"{payload.decode('utf-8', 'replace')[:1000]}"
                )
            self.last_ack_error = None
        except Exception as exc:
            self.last_ack_error = str(exc)

    def _require_pending(
        self, prediction: ModelPrediction, observation: Frame
    ) -> PendingDecision:
        pending = self._pending
        if pending is None:
            raise PolicyProtocolError("no pending policy decision")
        if prediction.request_id != pending.request_id:
            raise PolicyProtocolError("prediction request_id does not match pending action")
        if sha256_hex(observation.png_bytes) != pending.observation_sha256:
            raise PolicyProtocolError("dispatch observation differs from policy source")
        return pending
