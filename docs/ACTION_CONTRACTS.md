# Action contracts

## Model-facing canonical v0.2 union

The strict model prediction parser accepts exactly:

- `Tap(x_px, y_px)`
- `Swipe(x0_px, y0_px, x1_px, y1_px, duration_ms)`
- `BACK`
- `Wait(duration_ms)`
- `Done`

Tap and Swipe use integer coordinates in the original captured screenshot.
Unknown or extra fields, unsupported keys, booleans used as integers, and
out-of-frame coordinates are rejected without repair or clipping. Wait and Done
are runner controls rather than device-adapter methods.

## Human/device-control actions

`TypeAction` and `HomeAction` are a separate, exported control surface for
host-side human collection or other explicitly controlled device operation.
They are deliberately absent from `CanonicalAction`, rejected by
`parse_action_prediction()`, and not executed by the bounded trajectory runner.

`TypeAction(text)` accepts 1 through 1,024 printable ASCII characters. The ADB
adapter validates before dispatch, converts spaces for Android `input text`,
shell-quotes the single argument, and invokes `adb shell input text`. Empty,
non-string, control-character, non-ASCII, and over-length payloads are rejected
before ADB is called. This is not a general IME or Unicode text API.

`HomeAction()` has no payload. `ADBDeviceAdapter.home()` invokes `adb shell
input keyevent HOME`.

These contracts do not imply that a GUI-VLA model emits Type or HOME, and they
do not add a planner, generic action registry, or agent framework.
