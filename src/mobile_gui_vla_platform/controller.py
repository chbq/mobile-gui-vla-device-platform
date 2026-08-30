"""Local controller API with idempotency and an OpenAI-compatible vLLM adapter."""

from __future__ import annotations

import base64
import hmac
import json
import sqlite3
import threading
import urllib.error
import urllib.request
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence

from .contracts import Frame, MAX_SWIPE_DURATION_MS, MAX_WAIT_DURATION_MS
from .model_boundary import ModelPrediction, parse_action_prediction
from .policy_protocol import (
    MAX_IMAGE_BYTES,
    MAX_METADATA_BYTES,
    PROTOCOL_VERSION,
    PolicyProtocolError,
    decode_multipart,
    png_geometry,
    sha256_hex,
    utc_now,
    validate_step_request,
)


@dataclass(frozen=True)
class ProviderResult:
    action: Mapping[str, Any]
    raw_output: str
    model_id: str
    reason_code: str = "MODEL_ACTION"
    requires_confirmation: bool = False


class PolicyProvider(Protocol):
    def predict(
        self, metadata: Mapping[str, Any], image: bytes
    ) -> ProviderResult: ...


def _action_json_schema(width_px: int, height_px: int) -> dict[str, Any]:
    """Schema used by vLLM to constrain generation to the canonical action union."""

    x = {"type": "integer", "minimum": 0, "maximum": width_px - 1}
    y = {"type": "integer", "minimum": 0, "maximum": height_px - 1}
    return {
        "oneOf": [
            {
                "type": "object",
                "properties": {"type": {"const": "tap"}, "x_px": x, "y_px": y},
                "required": ["type", "x_px", "y_px"],
                "additionalProperties": False,
            },
            {
                "type": "object",
                "properties": {
                    "type": {"const": "swipe"},
                    "x0_px": x,
                    "y0_px": y,
                    "x1_px": x,
                    "y1_px": y,
                    "duration_ms": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_SWIPE_DURATION_MS,
                    },
                },
                "required": [
                    "type",
                    "x0_px",
                    "y0_px",
                    "x1_px",
                    "y1_px",
                    "duration_ms",
                ],
                "additionalProperties": False,
            },
            {
                "type": "object",
                "properties": {"type": {"const": "key"}, "key": {"const": "BACK"}},
                "required": ["type", "key"],
                "additionalProperties": False,
            },
            {
                "type": "object",
                "properties": {
                    "type": {"const": "wait"},
                    "duration_ms": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": MAX_WAIT_DURATION_MS,
                    },
                },
                "required": ["type", "duration_ms"],
                "additionalProperties": False,
            },
            {
                "type": "object",
                "properties": {"type": {"const": "done"}},
                "required": ["type"],
                "additionalProperties": False,
            },
        ]
    }


class OpenAICompatibleVLLMProvider:
    """Call a local OpenAI-compatible multimodal chat-completions endpoint."""

    def __init__(
        self,
        base_url: str,
        *,
        model: str,
        api_key: str | None = None,
        timeout_seconds: float = 60.0,
        max_tokens: int = 256,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_tokens = max_tokens

    def predict(
        self, metadata: Mapping[str, Any], image: bytes
    ) -> ProviderResult:
        observation = metadata["observation"]
        prompt = (
            "Choose exactly one next action and return only its JSON object. "
            "Use the action name tap, never click. Allowed forms: "
            '{"type":"tap","x_px":int,"y_px":int}; '
            '{"type":"swipe","x0_px":int,"y0_px":int,"x1_px":int,'
            '"y1_px":int,"duration_ms":int}; '
            '{"type":"key","key":"BACK"}; '
            '{"type":"wait","duration_ms":int}; {"type":"done"}. '
            "Coordinates are original screenshot pixels. "
            f"Frame is {observation['width_px']}x{observation['height_px']}. "
            f"Instruction: {metadata['instruction']}\n"
            f"Recent history: {json.dumps(metadata['history_tail'], ensure_ascii=False)}"
        )
        request_body = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": self.max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "mobile_action",
                    "strict": True,
                    "schema": _action_json_schema(
                        observation["width_px"], observation["height_px"]
                    ),
                },
            },
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": "data:image/png;base64,"
                                + base64.b64encode(image).decode("ascii")
                            },
                        },
                    ],
                }
            ],
        }
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions",
            data=json.dumps(request_body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout_seconds
            ) as response:
                response_body = response.read()
        except urllib.error.HTTPError as exc:
            code = exc.code
            try:
                detail = exc.read(64 * 1024).decode("utf-8", "replace")
            finally:
                exc.close()
            raise RuntimeError(f"vLLM returned HTTP {code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"vLLM request failed: {exc}") from exc
        try:
            payload = json.loads(response_body.decode("utf-8"))
            content = payload["choices"][0]["message"]["content"]
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("vLLM response has no chat message content") from exc
        if isinstance(content, list):
            text_parts = [
                part.get("text", "")
                for part in content
                if isinstance(part, Mapping) and part.get("type") == "text"
            ]
            content = "".join(text_parts)
        if not isinstance(content, str):
            raise RuntimeError("vLLM message content must be a string")
        try:
            action = json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError("vLLM content is not an exact JSON action") from exc
        if not isinstance(action, dict):
            raise RuntimeError("vLLM action must be a JSON object")
        return ProviderResult(action, content, self.model)


class ControllerStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with closing(self._connect()) as connection, connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS decisions (
                    request_id TEXT PRIMARY KEY,
                    request_hash TEXT NOT NULL,
                    action_id TEXT NOT NULL UNIQUE,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS acknowledgements (
                    action_id TEXT PRIMARY KEY,
                    ack_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(action_id) REFERENCES decisions(action_id)
                );
                CREATE TABLE IF NOT EXISTS provider_outputs (
                    request_id TEXT PRIMARY KEY,
                    provider_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(request_id) REFERENCES decisions(request_id)
                );
                """
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def get_decision(self, request_id: str) -> tuple[str, dict[str, Any]] | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT request_hash, response_json FROM decisions WHERE request_id=?",
                (request_id,),
            ).fetchone()
        if row is None:
            return None
        return row[0], json.loads(row[1])

    def put_decision(
        self,
        request_id: str,
        request_hash: str,
        action_id: str,
        response: Mapping[str, Any],
        provider_output: Mapping[str, Any],
    ) -> dict[str, Any]:
        rendered = json.dumps(dict(response), sort_keys=True, separators=(",", ":"))
        rendered_provider = json.dumps(
            dict(provider_output), sort_keys=True, separators=(",", ":")
        )
        with self._lock, closing(self._connect()) as connection, connection:
            existing = connection.execute(
                "SELECT request_hash, response_json FROM decisions WHERE request_id=?",
                (request_id,),
            ).fetchone()
            if existing is not None:
                if existing[0] != request_hash:
                    raise PolicyProtocolError(
                        "request_id was reused with different request bytes"
                    )
                return json.loads(existing[1])
            connection.execute(
                "INSERT INTO decisions VALUES (?, ?, ?, ?, ?)",
                (request_id, request_hash, action_id, rendered, utc_now().isoformat()),
            )
            connection.execute(
                "INSERT INTO provider_outputs VALUES (?, ?, ?)",
                (request_id, rendered_provider, utc_now().isoformat()),
            )
        return dict(response)

    def get_provider_output(self, request_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT provider_json FROM provider_outputs WHERE request_id=?",
                (request_id,),
            ).fetchone()
        return json.loads(row[0]) if row is not None else None

    def put_ack(self, action_id: str, ack: Mapping[str, Any]) -> None:
        rendered = json.dumps(dict(ack), sort_keys=True, separators=(",", ":"))
        with self._lock, closing(self._connect()) as connection, connection:
            decision = connection.execute(
                "SELECT response_json FROM decisions WHERE action_id=?", (action_id,)
            ).fetchone()
            if decision is None:
                raise PolicyProtocolError("ACK action_id is unknown")
            expected = json.loads(decision[0])
            for field in (
                "protocol_version",
                "session_id",
                "request_id",
                "step_id",
                "action_id",
                "observation_sha256",
            ):
                if ack.get(field) != expected.get(field):
                    raise PolicyProtocolError(f"ACK {field} does not match decision")
            existing = connection.execute(
                "SELECT ack_json FROM acknowledgements WHERE action_id=?", (action_id,)
            ).fetchone()
            if existing is not None:
                if existing[0] != rendered:
                    raise PolicyProtocolError("action_id received conflicting ACKs")
                return
            connection.execute(
                "INSERT INTO acknowledgements VALUES (?, ?, ?)",
                (action_id, rendered, utc_now().isoformat()),
            )


class PolicyController:
    def __init__(
        self,
        provider: PolicyProvider,
        store: ControllerStore,
        *,
        maximum_decision_ttl_ms: int = 30_000,
    ) -> None:
        self.provider = provider
        self.store = store
        self.maximum_decision_ttl_ms = maximum_decision_ttl_ms
        self._decision_lock = threading.Lock()

    def decide(
        self, metadata: Mapping[str, Any], image: bytes
    ) -> dict[str, Any]:
        with self._decision_lock:
            return self._decide_locked(metadata, image)

    def _decide_locked(
        self, metadata: Mapping[str, Any], image: bytes
    ) -> dict[str, Any]:
        validated = validate_step_request(metadata, image)
        request_id = metadata["request_id"]
        existing = self.store.get_decision(request_id)
        if existing is not None:
            if existing[0] != validated.request_hash:
                raise PolicyProtocolError(
                    "request_id was reused with different request bytes"
                )
            return existing[1]

        result = self.provider.predict(metadata, image)
        width, height = png_geometry(image)
        frame = Frame(
            frame_id=metadata["observation"]["frame_id"],
            capture_wall_time=metadata["observation"]["captured_at"],
            capture_monotonic_time=0.0,
            capture_ms=0.0,
            width_px=width,
            height_px=height,
            orientation=metadata["observation"]["orientation"],
            density_dpi=None,
            device_alias=metadata["device"]["device_alias"],
            adb_endpoint="redacted-controller-boundary",
            png_bytes=image,
        )
        action = parse_action_prediction(
            ModelPrediction(result.action, raw_prediction=result.raw_output), frame
        ).to_dict()
        ttl_ms = min(metadata["deadline_ms"], self.maximum_decision_ttl_ms)
        response = {
            "protocol_version": PROTOCOL_VERSION,
            "session_id": metadata["session_id"],
            "request_id": request_id,
            "step_id": metadata["step_id"],
            "observation_sha256": sha256_hex(image),
            "action_id": str(uuid.uuid4()),
            "action": action,
            "not_after": (utc_now() + timedelta(milliseconds=ttl_ms)).isoformat(),
            "requires_confirmation": result.requires_confirmation,
            "reason_code": result.reason_code,
        }
        return self.store.put_decision(
            request_id,
            validated.request_hash,
            response["action_id"],
            response,
            {
                "model_id": result.model_id,
                "raw_output": result.raw_output,
                "model_action": dict(result.action),
                "reason_code": result.reason_code,
                "requires_confirmation": result.requires_confirmation,
            },
        )

    def acknowledge(self, payload: Mapping[str, Any]) -> None:
        required = {
            "protocol_version",
            "session_id",
            "request_id",
            "step_id",
            "action_id",
            "observation_sha256",
            "status",
            "action_dispatch_ms",
            "next_observation_sha256",
            "error",
        }
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise PolicyProtocolError("ACK fields are not exact")
        if payload.get("protocol_version") != PROTOCOL_VERSION:
            raise PolicyProtocolError("ACK protocol_version is unsupported")
        if payload.get("status") not in {"SUCCESS", "FAILED", "DONE"}:
            raise PolicyProtocolError("ACK status is unsupported")
        self.store.put_ack(str(payload.get("action_id")), payload)


def _handler_class(
    controller: PolicyController, bearer_token: str | None
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "MobileGUIVLAController/0.2"

        def _authorized(self) -> bool:
            if bearer_token is None:
                return True
            expected = f"Bearer {bearer_token}"
            return hmac.compare_digest(self.headers.get("Authorization", ""), expected)

        def _json(self, status: int, payload: Mapping[str, Any]) -> None:
            rendered = json.dumps(dict(payload), sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(rendered)))
            self.end_headers()
            self.wfile.write(rendered)

        def _read_body(self) -> bytes:
            raw_length = self.headers.get("Content-Length")
            if raw_length is None:
                raise PolicyProtocolError("Content-Length is required")
            try:
                length = int(raw_length)
            except ValueError as exc:
                raise PolicyProtocolError("Content-Length is invalid") from exc
            maximum = MAX_IMAGE_BYTES + MAX_METADATA_BYTES + 64 * 1024
            if not 0 <= length <= maximum:
                raise PolicyProtocolError("request body exceeds size limit")
            body = self.rfile.read(length)
            if len(body) != length:
                raise PolicyProtocolError("request body ended early")
            return body

        def do_GET(self) -> None:
            if self.path == "/health":
                self._json(200, {"status": "ok", "protocol_version": PROTOCOL_VERSION})
            else:
                self._json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            if not self._authorized():
                self._json(401, {"error": "unauthorized"})
                return
            try:
                body = self._read_body()
                if self.path == "/v1/policy/step":
                    metadata, image = decode_multipart(
                        self.headers.get("Content-Type", ""), body
                    )
                    self._json(200, controller.decide(metadata, image))
                    return
                if self.path == "/v1/policy/ack":
                    if self.headers.get_content_type() != "application/json":
                        raise PolicyProtocolError("ACK must be application/json")
                    payload = json.loads(body.decode("utf-8"))
                    controller.acknowledge(payload)
                    self._json(200, {"status": "recorded"})
                    return
                self._json(404, {"error": "not_found"})
            except (PolicyProtocolError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                self._json(400, {"error": "invalid_request", "detail": str(exc)})
            except Exception as exc:
                self._json(502, {"error": "provider_failure", "detail": str(exc)})

        def log_message(self, format: str, *args: object) -> None:
            return

    return Handler


def serve_controller(
    controller: PolicyController,
    *,
    host: str = "127.0.0.1",
    port: int = 8080,
    bearer_token: str | None = None,
) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(
        (host, port), _handler_class(controller, bearer_token)
    )
