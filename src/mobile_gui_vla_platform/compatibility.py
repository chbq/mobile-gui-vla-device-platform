"""Capability-first host and Android manifests with secret-safe hashes."""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from .adb import ADBDeviceAdapter, ADBError
from .contracts import Frame


CommandRunner = Callable[
    [Sequence[str], float], subprocess.CompletedProcess[str]
]


def _run(command: Sequence[str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command), capture_output=True, check=False, text=True, timeout=timeout
    )


def stable_hash(value: Any) -> str:
    rendered = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(rendered).hexdigest()


def secret_hash(value: str | None) -> str:
    return hashlib.sha256((value or "unknown").encode("utf-8")).hexdigest()


def collect_host_manifest(
    *, adb_path: str = "adb", runner: CommandRunner = _run
) -> dict[str, Any]:
    try:
        adb = runner([adb_path, "version"], 10.0)
        adb_version = (
            adb.stdout.strip().splitlines()[0]
            if adb.returncode == 0 and adb.stdout.strip()
            else None
        )
        adb_available = adb.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        adb_available = False
        adb_version = None
    system = platform.system()
    return {
        "schema_version": "mobile-gui-vla.host-capabilities.v1",
        "os_family": system.lower() or "unknown",
        "os_release": platform.release(),
        "os_version": platform.version(),
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "adb_available": adb_available,
        "adb_version": adb_version,
        "usb_backend": "windows-native" if system == "Windows" else "linux-native",
        "runtime": sys.implementation.name,
    }


@dataclass(frozen=True)
class DeviceCapabilityManifest:
    shareable: Mapping[str, Any]
    capabilities_hash: str
    build_fingerprint_hash: str

    def policy_device(self) -> dict[str, Any]:
        return {
            "device_alias": self.shareable["device_alias"],
            "manufacturer": self.shareable["manufacturer"],
            "model": self.shareable["model"],
            "android_api": self.shareable["android_api"],
            "build_fingerprint_hash": self.build_fingerprint_hash,
            "capabilities_hash": self.capabilities_hash,
        }


def probe_device_capabilities(
    adapter: ADBDeviceAdapter, observation: Frame | None = None
) -> DeviceCapabilityManifest:
    info = adapter.get_device_info()
    display = adapter.get_display_info()
    kernel_probe = getattr(adapter, "get_kernel_release", None)
    try:
        kernel_release = kernel_probe() if kernel_probe is not None else None
    except ADBError:
        kernel_release = None
    selinux_probe = getattr(adapter, "get_selinux_mode", None)
    try:
        selinux_mode = selinux_probe() if selinux_probe is not None else None
    except ADBError:
        selinux_mode = None
    api_raw = info.api_level
    try:
        api = int(api_raw) if api_raw is not None else 0
    except ValueError as exc:
        raise ADBError(f"invalid Android API level: {api_raw!r}") from exc
    if api <= 0:
        raise ADBError("Android API level is unavailable")
    shareable: dict[str, Any] = {
        "schema_version": "mobile-gui-vla.device-capabilities.v1",
        "device_alias": info.device_alias,
        "endpoint_type": info.endpoint_type,
        "transport": info.transport,
        "manufacturer": info.manufacturer or "unknown",
        "model": info.model or "unknown",
        "android_version": info.android_version,
        "android_api": api,
        "kernel_release": kernel_release,
        "selinux_mode": selinux_mode,
        "display": display.to_dict(),
        "capabilities": {
            "adb_screencap_png": observation is not None,
            "adb_input_tap": True,
            "adb_input_swipe": True,
            "adb_keyevent_back": True,
            "text_input": False,
            "screenrecord": False,
            "wireless_adb": info.transport == "NETWORK",
        },
    }
    if observation is not None:
        shareable["observed_frame"] = {
            "width_px": observation.width_px,
            "height_px": observation.height_px,
            "orientation": observation.orientation,
            "density_dpi": observation.density_dpi,
        }
    return DeviceCapabilityManifest(
        shareable=shareable,
        capabilities_hash=stable_hash(shareable),
        build_fingerprint_hash=secret_hash(info.build_fingerprint),
    )
