#!/usr/bin/env bash
set -euo pipefail

: "${ANDROID_HOME:?set ANDROID_HOME to the Android SDK root}"
: "${JAVA_HOME:?set JAVA_HOME to a JRE 17 or newer}"

android_cli="${ANDROID_CLI:-$ANDROID_HOME/cmdline-tools/latest/bin/android}"
if [[ ! -x "$android_cli" ]]; then
  echo "Android CLI not found at $android_cli" >&2
  exit 2
fi

java_version="$($JAVA_HOME/bin/java -version 2>&1 | head -n 1)"
if [[ ! "$java_version" =~ \"(17|18|19|2[0-9])\. ]]; then
  echo "JRE 17 or newer is required; detected: $java_version" >&2
  exit 2
fi

"$android_cli" --no-metrics --sdk="$ANDROID_HOME" sdk install \
  platform-tools@37.0.1 \
  emulator@37.1.11 \
  platforms/android-33@3.0.0 \
  system-images/android-33/google_apis/x86_64@17.0.0
