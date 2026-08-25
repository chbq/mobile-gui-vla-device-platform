# Troubleshooting

## ADB sees the device, but actions fail with `INJECT_EVENTS`

Some OEM Android builds require an additional developer option before ADB shell
input injection is permitted. If discovery and screenshots work but Tap, Swipe,
or BACK fails with `SecurityException: INJECT_EVENTS`, inspect the device's
developer/debugging authorization settings and grant only the normal permission
required for simulated input during debugging.

Do not enable bootloader or OEM unlocking for this platform. The issue is a
debug-input authorization boundary, not a reason to add an OEM-specific adapter.

## No endpoints are listed

- Verify `adb devices -l` locally.
- Confirm the emulator has booted or the phone's Wireless debugging is enabled.
- For Wi-Fi ADB, remember that pairing and connection may use different ports.
- Re-pair only through the phone's current Wireless debugging screen.

## A headless emulator does not start

- Check `/dev/kvm` access and virtualization support.
- Confirm JRE 17 or newer.
- Confirm `ANDROID_HOME`, `ANDROID_USER_HOME`, and `ANDROID_AVD_HOME` point to
  writable local storage.
- Run without stale snapshots when reproducing the reference cold-start path.

## A screenshot is black or unchanged

Wait for the target activity to finish rendering and capture again. Treat a
black or unchanged frame as diagnostic evidence, not a successful action. The
smoke command requires the before/after PNG hashes to differ.

## Raw screen recording has timestamp warnings

Some Android `screenrecord` outputs contain repeated or non-monotonic timestamps
while remaining complete and decodable. Preserve and hash the raw MP4. For
convenient qualitative review, create a separate constant-frame-rate derivative
and label it as non-authoritative. Do not use a recording-enabled run for a
clean latency claim.
