# Remote policy gateway runbook

This is the implemented M1-M3 foundation from `README.vivo-s20.md`. It provides
a read-only vivo S20 admission probe, a loopback controller for an
OpenAI-compatible multimodal vLLM endpoint, a versioned multipart policy client,
a foreground-package action firewall, a durable action-ID ledger, controller
idempotency, acknowledgements, bounded trajectories, and a stop-file input.

It does **not** claim that a physical vivo S20, a specific OriginOS build, or a
particular VLA checkpoint has passed admission or completed a task. Run outputs
under `runtime/` are local evidence and remain ignored by Git.

## Security invariants

- ADB remains local and is never exposed over the Internet.
- The laptop connects only to a loopback controller URL. Use an SSH local
  forward when the controller is on a cloud instance.
- The controller binds to loopback only.
- Tokens are read from environment variables and are never accepted as CLI
  arguments.
- Device actions require both `--execute` and at least one exact foreground
  package in `--allow-package`.
- A policy response is bound to session, request, step, source-frame SHA-256,
  expiration time, and a durable action ID before dispatch.
- A persisted action ID cannot be dispatched again after restart. An uncertain
  `DISPATCHING` record requires operator review; it is never replayed.
- Create the trajectory's `STOP` file to stop before the next policy step.

Use a dedicated test profile. Do not allow payment, login, permission,
messaging, security, deletion, or other sensitive packages.

## 1. Install and verify

Python 3.10 or newer and current Android SDK Platform-Tools are required.

```powershell
python -m pip install -e .
python -m unittest discover -s tests -v
adb version
adb devices -l
```

On the vivo S20, enable Developer options and USB debugging, connect with a
data-capable cable, unlock the phone, and approve the workstation RSA prompt.
Do not enable OEM unlocking.

## 2. Run read-only vivo S20 admission

Replace `<local-adb-serial>` only in your local shell. It is not written to the
shareable admission report.

```powershell
python scripts/remote_gateway.py `
  --serial "<local-adb-serial>" `
  --admission-only
```

The default identity gate requires manufacturer `vivo` and model `V2429A`.
Admission verifies ADB state and two valid, geometry-consistent PNG captures,
then records hashed build identity, Android API, kernel, display, transport, and
measured capability metadata. Tap, swipe, and BACK remain manual gates until an
explicit safe test screen is chosen.

## 3. Start vLLM and the controller

The vLLM server must expose an OpenAI-compatible multimodal
`/v1/chat/completions` endpoint. The actual launch flags depend on the selected
checkpoint and GPU, so they are intentionally not guessed here. In the cloud,
keep both services on loopback:

```bash
# Example topology, not a model-specific launch command:
# vLLM:      127.0.0.1:4243
# controller 127.0.0.1:8080
export GUI_VLA_CONTROLLER_TOKEN='<random-secret>'
python scripts/policy_controller.py \
  --model '<served-model-name>' \
  --vllm-url http://127.0.0.1:4243
```

If vLLM itself requires a token, provide it through `GUI_VLA_VLLM_TOKEN`.

The controller stores decisions and acknowledgements in
`runtime/controller/controller.sqlite3`. Repeating the same request ID with the
same bytes returns the stored decision; reusing it with different bytes is
rejected.

## 4. Create the SSH local forward

From the laptop, forward a local port to the cloud controller through the
existing SSH endpoint. Keep this shell running:

```powershell
ssh -N -L 8080:127.0.0.1:8080 -p <ssh-port> root@<ssh-host>
```

Do not put the host, port, private-key path, or token in committed configuration.
Test the tunnel locally:

```powershell
Invoke-RestMethod http://127.0.0.1:8080/health
```

## 5. Run a bounded trajectory

First put the phone on a disposable screen and determine its foreground package:

```powershell
adb -s "<local-adb-serial>" shell dumpsys window windows
```

Set the controller token in the laptop process environment, then explicitly
allow only that safe package. This example allows Android Settings:

```powershell
$env:GUI_VLA_CONTROLLER_TOKEN = '<same-random-secret>'
python scripts/remote_gateway.py `
  --serial "<local-adb-serial>" `
  --execute `
  --allow-package com.android.settings `
  --instruction "Open Wi-Fi settings and stop" `
  --max-steps 8
```

Each trajectory retains:

```text
admission.json
steps.jsonl
trajectory.json
frames/
visual/
```

The durable action ledger defaults to
`runtime/gateway/device-<alias-hash>-action-ledger.jsonl`, outside the individual
trajectory directory, so a new process does not forget previously observed
action IDs. Override it only with an equally persistent `--ledger` path.

To request a human stop before the next step, create the path printed as
`stop_file`, normally `<trajectory-directory>/STOP`.

## 6. Prove that the model actually received the phone image

An HTTP 200, a healthy vLLM process, or a plausible action does not prove visual
grounding. Use a challenge whose answer changes randomly and is absent from the
text prompt:

1. On the phone, open a disposable test page containing four large colored
   tiles. Randomize the position of one uniquely marked tile after every trial.
   Record the target rectangle locally, but do not include its location in the
   instruction.
2. Run admission and retain `admission.json`. This proves only that the laptop
   captured two valid phone PNGs.
3. Run the gateway with an instruction such as `Tap the tile containing the
   black triangle`, first against a non-executing fixture/controller or with a
   reviewed safe package.
4. In the trajectory, verify that `frame_t.sha256` equals the SHA-256 of the
   saved source PNG and that the returned tap coordinate lies inside the target
   rectangle. The protocol and controller reject a different image hash or
   geometry.
5. Repeat at least 20 randomized layouts. Report exact correct/total grounding
   trials. Repeating a fixed layout is weak evidence because the answer can be
   memorized or guessed.
6. Only after coordinate-only trials pass, enable `--execute` for the exact test
   package. Verify that the next frame shows the tile's success state and that
   `steps.jsonl`, the durable ledger, and the controller ACK carry the same
   action/source identifiers.

For an initial manual check, display a freshly generated six-character code at
a random screen location and ask the model to tap it. Do not ask the current
action-only protocol to transcribe the code; its evidence is the returned pixel
location. A later evaluation endpoint may return structured observations, but
it must remain separate from the device-action endpoint.

Reject the vision claim if the model is text-only, vLLM does not accept the
`image_url` content part, the source hash cannot be reconciled, coordinates are
systematically transformed or clipped, only fixed layouts were tested, or the
next-frame state does not match the intended action.

## 7. Failure interpretation

- `MODEL_ERROR`: controller transport, protocol, expiry, confirmation, or model
  response failed before action parsing.
- `ACTION_ERROR`: canonical action or local package policy rejected dispatch.
- `DEVICE_ERROR`: ADB capture/dispatch or device connectivity failed.
- `HUMAN_STOP`: the stop file was observed before capture or a new policy step.
- `DISPATCHING` as the final ledger state: dispatch outcome is uncertain. Do not
  replay the action; inspect the phone and trajectory manually.
- `controller_ack_error` in a successful transition: the action completed and
  the local ledger is authoritative, but the controller did not receive its ACK.

## 8. Remaining hardware and model gates

Before calling M1-M3 complete on real hardware, retain evidence for:

1. user-approved tap, swipe, and BACK on a disposable vivo S20 screen;
2. disconnect before/after dispatch without action replay;
3. source-hash, stale response, malformed response, and package-denial tests;
4. one complete step through the real SSH tunnel and selected vLLM checkpoint;
5. repeated USB replug, network-loss, rotation, suspend, and soak procedures
   from `README.vivo-s20.md`.

The Android relay app, Ubuntu service packaging, multi-device workers, and
long-run OS comparison remain later milestones.
