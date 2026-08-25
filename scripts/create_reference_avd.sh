#!/usr/bin/env bash
set -euo pipefail

: "${ANDROID_HOME:?set ANDROID_HOME to the Android SDK root}"
: "${ANDROID_AVD_HOME:?set ANDROID_AVD_HOME to local fast storage}"

avd_name="${GUI_VLA_AVD_NAME:-MobileGuiVlaApi33}"
emulator="$ANDROID_HOME/emulator/emulator"
avdmanager="$ANDROID_HOME/cmdline-tools/latest/bin/avdmanager"

if "$emulator" -list-avds | grep -Fxq "$avd_name"; then
  echo "AVD already exists: $avd_name"
  exit 0
fi

printf 'no\n' | "$avdmanager" create avd \
  --name "$avd_name" \
  --package 'system-images;android-33;google_apis;x86_64' \
  --device pixel_6

echo "Created AVD: $avd_name"
