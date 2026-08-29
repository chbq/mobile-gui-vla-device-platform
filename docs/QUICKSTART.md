# Quick start

## 1. Verify Python

```bash
python --version
python -m unittest discover -s tests -v
```

Python 3.10 or newer is supported. The runtime package has no third-party
dependencies.

## 2. Discover endpoints

Ensure `adb` is installed or configure the `ADB` environment variable, then:

```bash
python scripts/discover_android.py --shareable
```

Shareable discovery suppresses exact endpoint serials. Use `adb devices -l`
locally when the exact serial is needed for a command.

## 3. Exercise one action

Place the endpoint on a safe screen where the tap should visibly change the UI.
Use coordinates from the original screenshot:

```bash
python scripts/adb_smoke.py \
  --serial "$ANDROID_SERIAL" \
  --alias test-device \
  --x 540 \
  --y 1200
```

## 4. Record a bounded trajectory

Edit a copy of `samples/trajectory_actions.sample.json`, then:

```bash
python scripts/trajectory_pilot.py \
  --serial "$ANDROID_SERIAL" \
  --alias test-device \
  --instruction "Run a safe local fixture" \
  --actions-json samples/trajectory_actions.sample.json \
  --max-steps 5
```

Keep the output directory outside Git. Inspect screenshots and video before
sharing them.

## 5. Optional human/device controls

Host-side collection tools can call `ADBDeviceAdapter.type_text()` and
`ADBDeviceAdapter.home()` after their own safety and focus checks. These APIs
are not accepted as model predictions and are not trajectory-runner actions.
See [Action contracts](ACTION_CONTRACTS.md) for validation and dispatch details.
