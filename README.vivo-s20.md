# vivo S20 Cloud-to-Device Gateway Technical Plan

- **Status:** M1-M3 implementation foundation available; hardware validation pending
- **Branch:** `vivo-s20`
- **Last reviewed:** 2026-08-26
- **Target device:** vivo S20, model V2429A

This document specifies a testable architecture in which a laptop receives GUI
actions from a cloud-hosted model and safely forwards them to an Android phone.
It evaluates Windows 11 and Ubuntu as gateway hosts, defines capability-driven
compatibility for additional phones and host kernels, and plans a future
on-device relay application.

The repository now implements the M1-M3 foundation: read-only admission,
capability manifests, the versioned remote policy client/controller, durable
action-ID state, a local action firewall, acknowledgements, bounded execution,
and a human stop input. No live-device, cloud-model, latency, stability, or task
result is claimed. Facts that require the physical phone and real cloud endpoint
remain explicitly unverified. See [the runbook](docs/REMOTE_GATEWAY.md).

## 1. Decision summary

1. Use the laptop as an **outbound-only device gateway**. Connect the phone by
   USB ADB initially and call the cloud controller through an SSH tunnel. Never
   expose ADB to the public Internet.
2. Preserve the repository's strict pixel-coordinate action and trajectory
   contracts. Use the implemented remote `ModelClient` boundary without
   allowing arbitrary cloud shell commands.
3. Use **native Windows 11 for the first vivo S20 bring-up** because it is the
   current laptop environment. Use **native Ubuntu 24.04 LTS as the reference
   long-running and multi-device gateway** unless controlled tests disprove this
   engineering assessment.
4. Do not use WSL as the reference USB path. WSL USB requires `usbipd-win`,
   explicit attachment, and exclusive ownership while attached.
5. Build compatibility around measured capabilities, not marketing model names.
   Model-specific profiles are bounded quirks above a generic ADB implementation.
6. Treat a future Android relay app as another execution backend. A research APK
   can be evaluated with explicit user control, but autonomous GUI control using
   `AccessibilityService` is not eligible for normal Google Play distribution
   under the current automation policy.

## 2. Scope and non-goals

### In scope

- vivo S20 USB and Wi-Fi ADB onboarding.
- Laptop-to-cloud policy requests and cloud-to-laptop canonical actions.
- Validation, dispatch, acknowledgement, trajectory persistence, and safe stop.
- Windows 11 and native Ubuntu comparison.
- Host, kernel, Android, OEM, display, and transport capability probes.
- A future on-device relay app plan.
- Reproducibility, security, observability, and acceptance tests.

### Not yet implemented or validated

- Physical-device/cloud validation and the Android relay application.
- Downloading or fine-tuning a model.
- Claiming task success, latency, USB stability, or OEM compatibility before a
  controlled run.
- Rooting the phone, unlocking its bootloader, modifying OriginOS, bypassing user
  consent, or automating lock-screen, payment, authentication, or destructive
  workflows.

## 3. Evidence baseline

### 3.1 vivo S20 facts

The official vivo specification identifies the Chinese-market S20 as model
`V2429A`. It launched with OriginOS 5 based on Android 15, uses a 1260 x 2800
display, has USB Type-C with USB 2.0, supports Wi-Fi 6, and uses a third-
generation Snapdragon 7 SoC. These specifications do not prove that ADB input
or background automation is stable on a particular firmware build. See the
[official vivo S20 specification](https://www.vivo.com.cn/vivo/param/s20).

vivo documents the normal developer-mode path as Settings, System management,
About phone, Version information, then seven taps on the software version,
followed by enabling USB debugging and approving the computer. vivo also
documents `*#*#7777#*#*` as an alternative developer-options entry; use the
Settings path first. See [vivo USB debugging instructions](https://www.vivo.com.cn/service/questions/all?categoryId=156&questionId=1359)
and [vivo USB troubleshooting](https://www.vivo.com.cn/service/questions/all?categoryId=155&questionId=873).

### 3.2 Android and ADB facts

Android supports USB ADB and, from Android 11, paired wireless debugging on the
same network. Windows may require an OEM USB driver. Ubuntu normally requires
the `plugdev` group and suitable `udev` rules. See
[Run apps on a hardware device](https://developer.android.com/studio/run/device.html).

Android defines `adb exec-out screencap -p` as a raw PNG screenshot path. Keep
the repository's PNG geometry validation instead of assuming the nominal product
resolution. See the [ADB documentation](https://developer.android.com/tools/adb).

Use the latest stable Platform-Tools for discovery, then record the exact tested
version in each run. Android intends new Platform-Tools to remain backward
compatible, while its release notes document USB regressions and fixes on both
Linux and Windows. See [Platform-Tools release notes](https://developer.android.com/tools/releases/platform-tools).

### 3.3 Existing repository boundary

The repository already provides endpoint discovery, redacted inventory, raw
screenshots, strict `Tap`, `Swipe`, `BACK`, `Wait`, and `Done` actions, a
`ModelClient` protocol, append-safe trajectories, frame hashes, bounded runs,
and optional diagnostic recording. Coordinates are exact original-frame pixels
with no clipping or implicit repair.

It does not provide a real model, remote policy client, controller API, text
input action, task evaluator, training stack, or cloud orchestration. This plan
preserves that boundary.

## 4. Target architecture

```text
┌───────────────────┐  USB ADB (baseline)   ┌──────────────────────────┐
│ vivo S20 / Android│◀─────────────────────▶│ Laptop Device Gateway    │
│ OriginOS          │  Wi-Fi ADB (fallback) │ capture / validate / act │
└───────────────────┘                       │ record / stop / recover  │
                                            └────────────┬─────────────┘
                                                         │ outbound only
                                                         │ HTTP over SSH
                                                         ▼
                                            ┌──────────────────────────┐
                                            │ Cloud Controller API     │
                                            │ sessions / auth / policy │
                                            └────────────┬─────────────┘
                                                         │ localhost
                                                         ▼
                                            ┌──────────────────────────┐
                                            │ vLLM model endpoint      │
                                            └──────────────────────────┘
```

### 4.1 Trust boundaries

- The phone trusts only a locally authorized ADB host during the laptop phase.
- The laptop owns device access, validation, policy enforcement, execution, and
  the final stop decision.
- The cloud may propose canonical actions but cannot run shell commands or
  bypass local policy.
- vLLM is model infrastructure, not the public device-control API.
- The laptop initiates all cloud connections. No laptop listener or ADB port
  5555 is exposed publicly.

### 4.2 Laptop gateway components

1. **Host supervisor:** one service, restart policy, health, and one ADB-server
   owner per host.
2. **Host probe:** OS, architecture, kernel/build, service manager, Python, ADB,
   USB backend, clock, and storage.
3. **Device registry:** stable non-secret aliases and exclusive worker ownership.
4. **Device probe:** measured properties and supported operations before admission.
5. **Capture pipeline:** raw-frame geometry, SHA-256, orientation, and optional
   derived model image.
6. **Remote policy client:** versioned outbound request and retained provenance.
7. **Action firewall:** schema, source hash, step order, bounds, deadline,
   allowlist, and confirmation policy.
8. **Executor:** exactly one approved action with a measured result.
9. **Trajectory recorder:** source frame, model output, action, result, next
   frame, timings, and termination.
10. **Safety controller:** pause/stop and fail-safe behavior on disconnect, stale
    output, device lock, or unexpected package.

### 4.3 Cloud components

- **Controller API:** lifecycle, authentication, idempotency, model invocation,
  canonical responses, and audit.
- **vLLM adapter:** multimodal prompt conversion and raw-output retention.
- **Session store:** last accepted step, source hash, action ID, deadline, and
  terminal state without plaintext secrets.
- **Artifact sink:** only explicitly permitted, retention-bounded data;
  screenshots are sensitive by default.

During development, bind controller and vLLM to `127.0.0.1` and use an SSH local
forward. DAMODEL documents no independent instance public IP, a limited number
of current HTTP custom-service ports, and SSH local/reverse forwarding. See
[DAMODEL custom services](https://doc.damodel.com/gpu/custom-service.html) and
[DAMODEL SSH tunnels](https://doc.damodel.com/gpu/ssh-tunnel.html).

## 5. Versioned policy protocol

### 5.1 Transport

```text
Gateway -> http://127.0.0.1:8080 -> SSH local forward -> Controller :8080
Controller -> http://127.0.0.1:4243 -> vLLM
```

Request/response HTTP fits the documented DAMODEL constraints. A future public
deployment needs authenticated HTTPS or a private network; do not assume an
exposed HTTP port supplies end-to-end TLS. WebSocket support is optional and
must not be a correctness dependency.

### 5.2 Step request

Use `multipart/form-data`: one JSON metadata part and one binary image part.
Avoid base64 because it increases payload size and weakens content-type checks.

```json
{
  "protocol_version": "mobile-gui-vla.policy.v1",
  "session_id": "uuid",
  "request_id": "uuid",
  "step_id": 12,
  "instruction": "Open Settings and stop on the Wi-Fi screen",
  "observation": {
    "frame_id": "uuid",
    "sha256": "hex",
    "width_px": 1260,
    "height_px": 2800,
    "orientation": 0,
    "mime_type": "image/png",
    "captured_at": "RFC3339"
  },
  "device": {
    "device_alias": "device-hash",
    "manufacturer": "vivo",
    "model": "V2429A",
    "android_api": 35,
    "build_fingerprint_hash": "hex",
    "capabilities_hash": "hex"
  },
  "history_tail": [],
  "deadline_ms": 30000
}
```

These values illustrate the schema. Runtime geometry, API, and model come from
the connected device and captured frame.

### 5.3 Step response and acknowledgement

```json
{
  "protocol_version": "mobile-gui-vla.policy.v1",
  "session_id": "uuid",
  "request_id": "uuid",
  "step_id": 12,
  "observation_sha256": "hex",
  "action_id": "uuid",
  "action": {"type": "tap", "x_px": 630, "y_px": 1400},
  "not_after": "RFC3339",
  "requires_confirmation": false,
  "reason_code": "TARGET_VISIBLE"
}
```

Version 1 accepts only the repository's five actions. Text input is deferred
because `adb shell input text` is not a robust multilingual contract. The ACK
contains session, step, action ID, source hash, validation/dispatch status,
duration, next-frame hash, and terminal reason. The gateway never dispatches an
`action_id` twice and rejects mismatched session, step, request, hash, deadline,
capability hash, or schema.

## 6. vivo S20 onboarding and capability gate

### 6.1 Manual onboarding

1. Use a data-capable USB-C cable and a direct laptop USB port.
2. Open Settings > System management > About phone > Version information and tap
   Software version seven times.
3. Return to Developer options, enable USB debugging, connect the cable, and
   approve the laptop's RSA fingerprint on the unlocked phone.
4. Do not enable bootloader unlocking or OEM unlocking.
5. Use a dedicated test profile with private notifications, payment apps, and
   personal accounts removed or protected.
6. Keep Wi-Fi debugging disabled until USB tests pass. Pair Wi-Fi ADB only on a
   trusted local network and forget the workstation afterward.

### 6.2 Read-only discovery record

```text
Host: OS, OS build, kernel, architecture, ADB version, USB backend, time sync
Device: manufacturer, model, product/device names, Android release/API,
        build fingerprint hash, ABI list, kernel release, SELinux mode
Display: physical/override size, screenshot size, density, rotation
Transport: USB or network, authorization state, reconnect behavior
```

Exact serials, pairing values, RSA material, tokens, and raw build fingerprints
remain local secrets. Shareable reports use hashes.

### 6.3 Admission tests

A device is `READY` only if all mandatory gates pass:

- exactly one intended endpoint is in ADB state `device`;
- two screenshots are valid PNGs with consistent geometry;
- rotation can be identified or safely treated as unknown;
- a user-approved tap changes the expected safe test screen;
- swipe and BACK pass on a disposable screen;
- out-of-bounds actions are rejected before ADB dispatch;
- provenance survives a forced later failure;
- disconnect stops execution without retrying the last action.

Text input, recording, Wi-Fi ADB, and UI hierarchy access are optional and do
not block the first USB milestone.

## 7. Windows 11 versus Ubuntu

The following scores are a design assessment, not benchmark results. Weights
represent a long-running, extensible gateway. Section 11 defines how to replace
this assessment with measurements.

| Criterion | Weight | Windows 11 | Ubuntu 24.04 LTS | Rationale |
| --- | ---: | ---: | ---: | --- |
| Native USB ADB bring-up | 25% | 3.0/5 | 4.0/5 | Windows can require an OEM driver; Ubuntu requires permissions and udev rules but no OEM kernel driver. |
| Headless supervision | 20% | 4.0/5 | 5.0/5 | Both have service managers; systemd fits the existing Linux deployment. |
| Hotplug and multi-device | 15% | 3.5/5 | 5.0/5 | Linux exposes udev events directly; current ADB notes describe netlink/udev hotplug work. |
| Fit with this repository | 15% | 2.5/5 | 5.0/5 | Android setup and inventory currently assume Linux/KVM; inventory imports Linux-only APIs. |
| Current-laptop convenience | 10% | 5.0/5 | 2.5/5 | The user already works on Windows; native Ubuntu needs dual boot or another host. |
| Emulator/reference host | 10% | 2.0/5 | 5.0/5 | Supplied AVD scripts target Linux/KVM. |
| Maintenance horizon | 5% | 4.0/5 | 4.5/5 | Ubuntu 24.04 LTS has standard security maintenance through May 2029. |
| **Weighted assessment** | **100%** | **3.35/5** | **4.48/5** | **Ubuntu is the provisional reference gateway.** |

Android documents Windows OEM-driver requirements and Ubuntu `plugdev`/udev
setup. The [Ubuntu release lifecycle](https://ubuntu.com/about/release-cycle)
supports the 24.04 LTS choice.

### 7.1 Windows 11 role

- Use current Android SDK Platform-Tools.
- Let Windows Update or official vivo software supply the ADB driver if Device
  Manager lacks an Android Composite ADB Interface.
- Run ADB and Python natively, not through WSL.
- Later package the gateway as a Windows Service with recovery policy.
- Disable automatic sleep only during a bounded test, then restore normal policy.

See [Install OEM USB drivers](https://developer.android.com/studio/run/oem-usb).

### 7.2 Ubuntu role

- Use pinned Platform-Tools and `android-sdk-platform-tools-common`.
- Put the gateway user in `plugdev` and use reviewed udev rules.
- Supervise with systemd; identify devices by ADB serial plus local alias, never
  only by volatile USB bus address.
- Keep AVD disks and active trajectories on local fast storage.
- Use a dedicated least-privilege user, not root.

### 7.3 Why WSL is not the reference path

Microsoft documents that WSL USB uses `usbipd-win`; a device must be bound and
attached, has extra kernel/tooling conditions, and cannot simultaneously be used
by Windows while attached. See [Connect USB devices to WSL](https://learn.microsoft.com/en-us/windows/wsl/connect-usb).

## 8. Compatibility and extensibility

### 8.1 Capability-first, quirk-second

Do not scatter `if model == "vivo S20"` logic. Use:

1. **Generic Android baseline:** public ADB commands and strict contracts.
2. **Runtime probe:** test the operation and cache the result for the current
   build-fingerprint hash.
3. **Versioned quirk:** only for reproducible OEM/build deviations.
4. **Safe fallback:** disable a capability or stop; never emulate success.

A quirk key includes manufacturer, product/model, Android API range, and build
pattern/hash. Every quirk needs a reproducer, owner, observed firmware,
expiry/retest condition, and regression test.

### 8.2 Planned adapter boundaries

```text
host/       base, windows, linux
transport/  adb_usb, adb_wifi
capture/    adb_screencap, accessibility, media_projection
policy/     protocol, remote_client
compat/     probe, registry, quirks/
supervisor/ state_machine, health, recovery
```

This is a proposed boundary, not code to create on this documentation branch.

### 8.3 Kernel handling

- Record host kernel/build and USB backend in every run.
- Gate on observed USB/ADB behavior, not an arbitrary minimum kernel number.
- Pin one tested host image and Platform-Tools version for reference runs.
- Re-run hotplug, suspend, reconnect, and durability tests after kernel, OS, ADB,
  or OriginOS updates.
- Record Android kernel for diagnosis, but branch primarily on public Android API
  level and measured capabilities. Avoid root and non-SDK interfaces.
- Support a new phone only after a complete manifest, admission, and soak tests.

## 9. Safety, security, and privacy

### 9.1 Action policy

The local gateway is final authority and rejects arbitrary shell commands,
unsupported actions, stale/replayed output, source-hash mismatch, out-of-bounds
coordinates, expired actions, and actions after disconnect or unexpected state.
Sensitive packages and permission, login, payment, security, deletion, and
messaging workflows require explicit local policy and normally remain denied.

Provide a visible stop control. `HUMAN_STOP` must become a runner input, not only
a trajectory label.

### 9.2 Credentials and transport

- Development: localhost controller through SSH forwarding with a dedicated key.
- Later: per-gateway identity, short-lived credentials, TLS, nonces, timestamps,
  rate limits, and revocation.
- Use an OS-protected Windows credential store, restrictive Linux service files,
  and Android Keystore in the future app.
- Never put keys, tokens, serials, pairing codes, or raw endpoints in Git or
  shareable artifacts.

Android Network Security Configuration supports cleartext opt-out and custom
trust. Pinning needs an operational backup and is not the first control to add.
See [Network Security Configuration](https://developer.android.com/privacy-and-security/security-config).

### 9.3 Data privacy

Treat screenshots and UI trees as sensitive. Use a sanitized test profile,
deny sensitive packages, apply explicit retention/access rules, separate hashed
metadata from local identity, and record initiator, purpose, model, and stop
reason.

## 10. Reliability state machine

```text
DISCONNECTED -> DISCOVERING -> PROBING -> READY
READY -> CAPTURING -> WAITING_POLICY -> VALIDATING -> EXECUTING -> VERIFYING
VERIFYING -> READY | PAUSED | TERMINAL | ERROR
any active state -> PAUSED on human stop
any active state -> DISCONNECTED on transport loss
any active state -> ERROR on contract, device, storage, or controller failure
```

- One session owns one device; one step owns one source frame.
- Steps are monotonic and an `action_id` is exactly-once locally.
- Network retries may repeat requests or ACKs, never device actions.
- Use bounded consecutive-frame UI stability, not only fixed sleep.
- On uncertainty, stop and retain the last known-good transition.
- Reconnect starts from a fresh frame and never replays the last action.

## 11. Validation and OS comparison

All values below are proposed acceptance targets, not current results. Compare
native Windows 11 and native Ubuntu 24.04 on the same laptop when possible, with
the same phone, cable, port, phone build, power state, Platform-Tools, Python,
fixtures, and cloud endpoint. Alternate run order. Do not call Windows versus
WSL an OS comparison.

| Test | Procedure | Proposed gate |
| --- | --- | --- |
| Basic admission | Discover, capture, safe tap/swipe/BACK, reject OOB | All mandatory gates pass |
| USB replug | 100 controlled cycles | No duplicate action; at least 99 rediscoveries without manual ADB restart |
| Eight-hour soak | Bounded safe loop with idle periods | Zero duplicate/stale actions; full trajectory retained |
| Suspend/resume | 20 cycles between steps | No action before a fresh frame |
| Network loss | 50 controller reconnect cycles | Zero repeated device actions |
| Rotation | 100 portrait/landscape changes | Zero out-of-bounds dispatches |
| Forced failures | Kill gateway, ADB, controller, recorder at defined points | Prior transitions survive |
| Multi-device | 1, 2, then 4 devices | No cross-device frame/action association |
| Upgrade regression | Repeat after OS/kernel/ADB/OriginOS update | Withdraw support if a mandatory gate regresses |

The rediscovery threshold is an acceptance target, not an estimate. Report exact
numerators, denominators, and failure causes. Measure discovery success,
disconnects/device-hour, ADB restarts, stage latency, stale/duplicate/rejected
actions, provenance completeness, resources, phone temperature/battery, and
recovery time. Ubuntu remains a provisional recommendation until this evidence
exists.

## 12. Future on-device relay app

### 12.1 Goal and APIs

Replace the laptop capture/action backend with an Android app that makes an
outbound authenticated connection, captures an authorized observation, validates
one canonical action, executes through public APIs, and records a local audit.
Keep the cloud protocol mostly unchanged.

- `AccessibilityService.takeScreenshot()` is available from API 30 with declared
  screenshot capability.
- `AccessibilityService.dispatchGesture()` supports bounded gestures with the
  declared capability.
- `AccessibilityNodeInfo.ACTION_SET_TEXT` can set compatible editable nodes and
  is preferable to multilingual key emulation.
- `MediaProjection` is a capture fallback, but Android 14+ requires consent for
  every capture session and one-time use of each projection.
- A foreground service may maintain a visible active session, subject to current
  service-type/start restrictions.
- Android Keystore holds the device key; local durable state tracks action IDs,
  ACKs, and bounded audit data.

See [gesture dispatch](https://developer.android.com/guide/topics/ui/accessibility/service),
[accessibility screenshots](https://developer.android.com/reference/kotlin/android/accessibilityservice/AccessibilityService.html),
[text actions](https://developer.android.com/reference/android/view/accessibility/AccessibilityNodeInfo.AccessibilityAction),
and [Android 14 MediaProjection rules](https://developer.android.com/about/versions/14/behavior-changes-14).

### 12.2 Distribution constraint

Google Play states that AccessibilityService automation must be narrow and
clearly understood, and prohibits using it to autonomously initiate, plan, and
execute actions or decisions. Therefore the first app is an internal research
APK on a dedicated, consented test device, not a normal Play release. Sessions
need explicit start/stop UI, persistent notification, visible status, and local
confirmation gates. Play eligibility requires separate review. A managed-device
route may use a Device Policy Controller after enrollment and possible reset.

See [Google Play AccessibilityService policy](https://support.google.com/googleplay/android-developer/answer/10964491)
and [Android dedicated devices](https://developer.android.com/work/dpc/dedicated-devices).

### 12.3 App migration phases

1. Protocol-only client; no capture or action.
2. User-started capture and proposed-action review.
3. One locally confirmed action in a safe test app.
4. Bounded research loop with package allowlist, step cap, stop, and audit.
5. Compare accessibility with managed DPC/lock-task on lab-owned phones.
6. Laptop-optional operation only after equivalent safety and durability tests.

## 13. Delivery milestones

| Milestone | Deliverable | Exit criterion |
| --- | --- | --- |
| M0 | This plan and local Chinese counterpart | Sources checked; no implementation claim |
| M1 | Windows vivo S20 manifest and smoke trajectory | Mandatory USB gates pass |
| M2 | Versioned remote client/controller and ACK | One step through SSH tunnel |
| M3 | Bounded closed loop with stop/recovery | No stale/duplicate action in failure tests |
| M4 | Native Ubuntu gateway and comparison | Section 11 evidence complete |
| M5 | Registry and multi-device workers | 1/2/4-device isolation passes |
| M6 | Sideloaded on-device research relay | Confirmed safe-app action with local audit |
| M7 | DPC feasibility and policy review | Deployment route approved or rejected |

## 14. Known unknowns requiring the physical phone

- Current OriginOS build, security patch, Android API, and kernel.
- Actual USB vendor/product IDs and Windows driver state.
- Wireless-debugging UI on the current firmware.
- Secure/OEM window screenshot behavior and ADB input prompts.
- Display override, cutout, navigation mode, rotation, and frame geometry.
- Cable/port reliability, thermals, and long-run reconnect behavior.
- Future-app background restrictions and target-app accessibility behavior.

These are not gaps to fill by guessing. They become versioned evidence after
read-only discovery and safe, user-approved tests.

## 15. Primary references

- [vivo S20 official specification](https://www.vivo.com.cn/vivo/param/s20)
- [vivo USB debugging and PC connection](https://www.vivo.com.cn/service/questions/all?categoryId=156&questionId=1359)
- [Android hardware-device setup](https://developer.android.com/studio/run/device.html)
- [Android Debug Bridge](https://developer.android.com/tools/adb)
- [SDK Platform-Tools release notes](https://developer.android.com/tools/releases/platform-tools)
- [Android OEM USB drivers](https://developer.android.com/studio/run/oem-usb)
- [DAMODEL custom services](https://doc.damodel.com/gpu/custom-service.html)
- [DAMODEL SSH tunnels](https://doc.damodel.com/gpu/ssh-tunnel.html)
- [Ubuntu release cycle](https://ubuntu.com/about/release-cycle)
- [Microsoft WSL USB](https://learn.microsoft.com/en-us/windows/wsl/connect-usb)
- [Android AccessibilityService](https://developer.android.com/guide/topics/ui/accessibility/service)
- [Android 14 MediaProjection behavior](https://developer.android.com/about/versions/14/behavior-changes-14)
- [Google Play AccessibilityService policy](https://support.google.com/googleplay/android-developer/answer/10964491)
- [Android dedicated devices](https://developer.android.com/work/dpc/dedicated-devices)
- [Android Network Security Configuration](https://developer.android.com/privacy-and-security/security-config)
