"""Laptop-side admission and local action firewall."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit

from .adb import ADBDeviceAdapter, ADBError
from .compatibility import (
    DeviceCapabilityManifest,
    collect_host_manifest,
    probe_device_capabilities,
)
from .contracts import Frame


class ActionPolicyError(PermissionError):
    """Raised before ADB dispatch when local policy does not authorize an action."""


@dataclass(frozen=True)
class AdmissionResult:
    status: str
    reason: str
    host: Mapping[str, Any]
    manifest: DeviceCapabilityManifest
    first_frame: Frame
    second_frame: Frame

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "host": dict(self.host),
            "device": dict(self.manifest.shareable),
            "build_fingerprint_hash": self.manifest.build_fingerprint_hash,
            "capabilities_hash": self.manifest.capabilities_hash,
            "capture": {
                "first_sha256": hashlib.sha256(
                    self.first_frame.png_bytes
                ).hexdigest(),
                "second_sha256": hashlib.sha256(
                    self.second_frame.png_bytes
                ).hexdigest(),
                "geometry": [self.first_frame.width_px, self.first_frame.height_px],
            },
        }


def admit_device(
    adapter: ADBDeviceAdapter,
    *,
    expected_manufacturer: str | None = None,
    expected_model: str | None = None,
) -> AdmissionResult:
    """Run read-only gates; action-based admission remains a separate manual test."""

    if not adapter.is_alive():
        raise ADBError("selected ADB endpoint is not in device state")
    first = adapter.screenshot()
    second = adapter.screenshot()
    if (first.width_px, first.height_px) != (second.width_px, second.height_px):
        raise ADBError("two admission screenshots have inconsistent geometry")
    host = collect_host_manifest(adb_path=adapter.adb_path)
    manifest = probe_device_capabilities(adapter, second)
    manufacturer = str(manifest.shareable["manufacturer"])
    model = str(manifest.shareable["model"])
    if expected_manufacturer and manufacturer.casefold() != expected_manufacturer.casefold():
        raise ADBError(
            f"expected manufacturer {expected_manufacturer!r}, observed {manufacturer!r}"
        )
    if expected_model and model.casefold() != expected_model.casefold():
        raise ADBError(f"expected model {expected_model!r}, observed {model!r}")
    return AdmissionResult(
        status="READ_ONLY_READY",
        reason=(
            "ADB state and two PNG captures passed; safe tap/swipe/BACK gates "
            "still require user-approved execution"
        ),
        host=host,
        manifest=manifest,
        first_frame=first,
        second_frame=second,
    )


class ActionGuardedADBAdapter:
    """Delegate capture but require explicit execution and foreground allowlist."""

    def __init__(
        self,
        adapter: ADBDeviceAdapter,
        *,
        execute_enabled: bool,
        allowed_packages: Iterable[str],
    ) -> None:
        self.adapter = adapter
        self.execute_enabled = execute_enabled
        self.allowed_packages = frozenset(
            package.strip() for package in allowed_packages if package.strip()
        )
        if execute_enabled and not self.allowed_packages:
            raise ValueError("execution requires at least one allowed foreground package")

    def screenshot(self) -> Frame:
        return self.adapter.screenshot()

    def _authorize(self, action_name: str) -> None:
        if not self.execute_enabled:
            raise ActionPolicyError("device action execution is disabled")
        foreground = self.adapter.get_foreground_package()
        if foreground is None:
            raise ActionPolicyError("foreground package could not be determined")
        if foreground not in self.allowed_packages:
            raise ActionPolicyError(
                f"foreground package {foreground!r} is not in the local allowlist"
            )
        if not self.adapter.is_alive():
            raise ActionPolicyError(f"ADB disconnected before {action_name} dispatch")

    def tap(self, x_px: int, y_px: int) -> float:
        self._authorize("tap")
        return self.adapter.tap(x_px, y_px)

    def swipe(
        self,
        x0_px: int,
        y0_px: int,
        x1_px: int,
        y1_px: int,
        duration_ms: int,
    ) -> float:
        self._authorize("swipe")
        return self.adapter.swipe(x0_px, y0_px, x1_px, y1_px, duration_ms)

    def back(self) -> float:
        self._authorize("BACK")
        return self.adapter.back()


def stop_file_requested(path: Path) -> bool:
    return Path(path).is_file()


def require_loopback_controller(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("controller URL must use http or https")
    if parsed.hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError(
            "controller must be loopback; use an SSH local forward or explicitly "
            "review and change this guard in a secured deployment"
        )
