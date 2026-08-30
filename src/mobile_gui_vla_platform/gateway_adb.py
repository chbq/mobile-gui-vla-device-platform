"""Bounded ADB probes used by the cloud gateway."""

from __future__ import annotations

import re

from .adb import ADBDeviceAdapter


class GatewayADBDeviceAdapter(ADBDeviceAdapter):
    """Extend the public adapter without exposing arbitrary remote shell commands."""

    def get_property(self, name: str) -> str | None:
        if not re.fullmatch(r"[a-zA-Z0-9._-]+", name):
            raise ValueError("Android property name contains unsupported characters")
        return self._property(name)

    def get_kernel_release(self) -> str | None:
        value = self._shell_text("uname", "-r")
        return value or None

    def get_selinux_mode(self) -> str | None:
        value = self._shell_text("getenforce")
        return value or None

    def get_foreground_package(self) -> str | None:
        probes = (
            (
                ("dumpsys", "window", "windows"),
                (
                    r"mCurrentFocus=Window\{[^}]*\s([A-Za-z0-9._]+)/",
                    r"mFocusedApp=.*?\s([A-Za-z0-9._]+)/",
                ),
            ),
            (
                ("dumpsys", "activity", "activities"),
                (
                    r"topResumedActivity=.*?\s([A-Za-z0-9._]+)/",
                    r"mResumedActivity=.*?\s([A-Za-z0-9._]+)/",
                    r"ResumedActivity:.*?\s([A-Za-z0-9._]+)/",
                ),
            ),
        )
        for command, patterns in probes:
            output = self._shell_text(*command)
            for pattern in patterns:
                match = re.search(pattern, output)
                if match:
                    return match.group(1)
        return None
