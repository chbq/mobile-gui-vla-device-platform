#!/usr/bin/env bash
set -euo pipefail

: "${ANDROID_HOME:?set ANDROID_HOME to the Android SDK root}"
: "${ANDROID_AVD_HOME:?set ANDROID_AVD_HOME to local fast storage}"

avd_name="${GUI_VLA_AVD_NAME:-MobileGuiVlaApi33}"
emulator_port="${GUI_VLA_EMULATOR_PORT:-5554}"

exec "$ANDROID_HOME/emulator/emulator" "@$avd_name" \
  -no-window \
  -no-snapshot \
  -no-audio \
  -no-boot-anim \
  -gpu software \
  -accel on \
  -port "$emulator_port" \
  "$@"
