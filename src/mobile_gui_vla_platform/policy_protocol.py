"""Versioned wire contracts for the cloud policy boundary."""

from __future__ import annotations

import hashlib
import json
import re
import struct
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from typing import Any, Mapping


PROTOCOL_VERSION = "mobile-gui-vla.policy.v1"
PNG_MIME_TYPE = "image/png"
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_METADATA_BYTES = 512 * 1024
_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,255}$")


class PolicyProtocolError(ValueError):
    """Raised when a policy request or response violates the wire contract."""


@dataclass(frozen=True)
class ValidatedStepRequest:
    metadata: Mapping[str, Any]
    image: bytes
    request_hash: str


@dataclass(frozen=True)
class ValidatedStepResponse:
    protocol_version: str
    session_id: str
    request_id: str
    step_id: int
    observation_sha256: str
    action_id: str
    action: Mapping[str, Any]
    not_after: str
    requires_confirmation: bool
    reason_code: str


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_rfc3339(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise PolicyProtocolError(f"{field} must be a non-empty RFC3339 string")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise PolicyProtocolError(f"{field} is not valid RFC3339") from exc
    if parsed.tzinfo is None:
        raise PolicyProtocolError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def png_geometry(payload: bytes) -> tuple[int, int]:
    if len(payload) < 24 or payload[:8] != b"\x89PNG\r\n\x1a\n":
        raise PolicyProtocolError("image is not a valid PNG stream")
    width, height = struct.unpack(">II", payload[16:24])
    if width <= 0 or height <= 0:
        raise PolicyProtocolError("PNG geometry must be positive")
    return width, height


def sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def canonical_json(value: Mapping[str, Any]) -> bytes:
    return json.dumps(
        dict(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _require_token(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _TOKEN.fullmatch(value):
        raise PolicyProtocolError(f"{field} has an invalid token value")
    return value


def _require_sha256(value: Any, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise PolicyProtocolError(f"{field} must be a lowercase SHA-256 hex digest")
    return value


def _require_int(value: Any, field: str, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise PolicyProtocolError(f"{field} must be an integer >= {minimum}")
    return value


def validate_step_request(
    metadata: Mapping[str, Any], image: bytes
) -> ValidatedStepRequest:
    if not isinstance(metadata, Mapping):
        raise PolicyProtocolError("metadata must be a JSON object")
    if metadata.get("protocol_version") != PROTOCOL_VERSION:
        raise PolicyProtocolError("unsupported protocol_version")
    _require_token(metadata.get("session_id"), "session_id")
    _require_token(metadata.get("request_id"), "request_id")
    _require_int(metadata.get("step_id"), "step_id")
    instruction = metadata.get("instruction")
    if not isinstance(instruction, str) or not instruction.strip():
        raise PolicyProtocolError("instruction must be a non-empty string")
    if len(instruction) > 16_384:
        raise PolicyProtocolError("instruction exceeds 16384 characters")
    _require_int(metadata.get("deadline_ms"), "deadline_ms", 1)

    observation = metadata.get("observation")
    if not isinstance(observation, Mapping):
        raise PolicyProtocolError("observation must be an object")
    _require_token(observation.get("frame_id"), "observation.frame_id")
    expected_digest = _require_sha256(
        observation.get("sha256"), "observation.sha256"
    )
    if expected_digest != sha256_hex(image):
        raise PolicyProtocolError("observation.sha256 does not match image bytes")
    width, height = png_geometry(image)
    if _require_int(observation.get("width_px"), "observation.width_px", 1) != width:
        raise PolicyProtocolError("observation.width_px does not match PNG")
    if _require_int(observation.get("height_px"), "observation.height_px", 1) != height:
        raise PolicyProtocolError("observation.height_px does not match PNG")
    if observation.get("mime_type") != PNG_MIME_TYPE:
        raise PolicyProtocolError("observation.mime_type must be image/png")
    parse_rfc3339(observation.get("captured_at"), "observation.captured_at")

    orientation = observation.get("orientation")
    if orientation is not None and (
        type(orientation) is not int or orientation not in {0, 1, 2, 3}
    ):
        raise PolicyProtocolError("observation.orientation must be null or 0..3")

    device = metadata.get("device")
    if not isinstance(device, Mapping):
        raise PolicyProtocolError("device must be an object")
    _require_token(device.get("device_alias"), "device.device_alias")
    _require_sha256(
        device.get("build_fingerprint_hash"), "device.build_fingerprint_hash"
    )
    _require_sha256(device.get("capabilities_hash"), "device.capabilities_hash")
    _require_int(device.get("android_api"), "device.android_api", 1)

    history = metadata.get("history_tail")
    if not isinstance(history, list) or len(history) > 32:
        raise PolicyProtocolError("history_tail must be a list with at most 32 items")

    request_hash = sha256_hex(canonical_json(metadata) + b"\0" + image)
    return ValidatedStepRequest(dict(metadata), image, request_hash)


def validate_step_response(
    payload: Mapping[str, Any],
    *,
    session_id: str,
    request_id: str,
    step_id: int,
    observation_sha256: str,
    now: datetime | None = None,
) -> ValidatedStepResponse:
    if not isinstance(payload, Mapping):
        raise PolicyProtocolError("policy response must be a JSON object")
    expected_fields = {
        "protocol_version",
        "session_id",
        "request_id",
        "step_id",
        "observation_sha256",
        "action_id",
        "action",
        "not_after",
        "requires_confirmation",
        "reason_code",
    }
    actual_fields = set(payload)
    if actual_fields != expected_fields:
        raise PolicyProtocolError(
            "policy response fields are not exact; "
            f"missing={sorted(expected_fields - actual_fields)}, "
            f"extra={sorted(actual_fields - expected_fields)}"
        )
    checks = (
        ("protocol_version", PROTOCOL_VERSION),
        ("session_id", session_id),
        ("request_id", request_id),
        ("step_id", step_id),
        ("observation_sha256", observation_sha256),
    )
    for field, expected in checks:
        if payload.get(field) != expected:
            raise PolicyProtocolError(f"response {field} does not match request")
    _require_sha256(payload["observation_sha256"], "observation_sha256")
    _require_token(payload["action_id"], "action_id")
    action = payload["action"]
    if not isinstance(action, Mapping):
        raise PolicyProtocolError("action must be an object")
    if type(payload["requires_confirmation"]) is not bool:
        raise PolicyProtocolError("requires_confirmation must be boolean")
    reason_code = _require_token(payload["reason_code"], "reason_code")
    expires = parse_rfc3339(payload["not_after"], "not_after")
    if expires <= (now or utc_now()):
        raise PolicyProtocolError("policy response has expired")
    return ValidatedStepResponse(
        protocol_version=PROTOCOL_VERSION,
        session_id=session_id,
        request_id=request_id,
        step_id=step_id,
        observation_sha256=observation_sha256,
        action_id=payload["action_id"],
        action=dict(action),
        not_after=payload["not_after"],
        requires_confirmation=payload["requires_confirmation"],
        reason_code=reason_code,
    )


def encode_multipart(
    metadata: Mapping[str, Any], image: bytes, *, boundary: str | None = None
) -> tuple[str, bytes]:
    boundary = boundary or f"gui-vla-{uuid.uuid4().hex}"
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,70}", boundary):
        raise PolicyProtocolError("invalid multipart boundary")
    metadata_bytes = canonical_json(metadata)
    if len(metadata_bytes) > MAX_METADATA_BYTES:
        raise PolicyProtocolError("metadata exceeds size limit")
    if len(image) > MAX_IMAGE_BYTES:
        raise PolicyProtocolError("image exceeds size limit")
    marker = boundary.encode("ascii")
    body = b"".join(
        (
            b"--" + marker + b"\r\n",
            b'Content-Disposition: form-data; name="metadata"\r\n',
            b"Content-Type: application/json; charset=utf-8\r\n\r\n",
            metadata_bytes,
            b"\r\n--" + marker + b"\r\n",
            b'Content-Disposition: form-data; name="image"; filename="frame.png"\r\n',
            b"Content-Type: image/png\r\n\r\n",
            image,
            b"\r\n--" + marker + b"--\r\n",
        )
    )
    return f"multipart/form-data; boundary={boundary}", body


def decode_multipart(content_type: str, body: bytes) -> tuple[dict[str, Any], bytes]:
    if len(body) > MAX_IMAGE_BYTES + MAX_METADATA_BYTES + 64 * 1024:
        raise PolicyProtocolError("multipart request exceeds size limit")
    header = (
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n"
    ).encode("ascii", "strict")
    message = BytesParser(policy=policy.default).parsebytes(header + body)
    if not message.is_multipart():
        raise PolicyProtocolError("request is not multipart/form-data")
    parts: dict[str, bytes] = {}
    types: dict[str, str] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name not in {"metadata", "image"} or name in parts:
            raise PolicyProtocolError("multipart fields must be metadata and image once")
        parts[name] = part.get_payload(decode=True) or b""
        types[name] = part.get_content_type()
    if set(parts) != {"metadata", "image"}:
        raise PolicyProtocolError("multipart request requires metadata and image")
    if types["metadata"] != "application/json" or types["image"] != PNG_MIME_TYPE:
        raise PolicyProtocolError("multipart part content types are invalid")
    if len(parts["metadata"]) > MAX_METADATA_BYTES or len(parts["image"]) > MAX_IMAGE_BYTES:
        raise PolicyProtocolError("multipart part exceeds size limit")
    try:
        metadata = json.loads(parts["metadata"].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PolicyProtocolError("metadata is not valid UTF-8 JSON") from exc
    if not isinstance(metadata, dict):
        raise PolicyProtocolError("metadata must be a JSON object")
    return metadata, parts["image"]
