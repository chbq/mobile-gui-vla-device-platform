# Compatibility

The table records bounded engineering compatibility available to the v0.1.1
candidate. It is not a model-quality, task-success, domain-shift, or latency
benchmark.

| Environment or contract | Status |
| --- | --- |
| Linux headless host with KVM | Tested |
| Pixel 6 profile / Android 13 API 33 AVD | Tested |
| Physical Android 16 / API 36 | Tested |
| ADB emulator transport | Tested |
| Wi-Fi ADB physical-device transport | Tested |
| USB physical-device transport | Not yet verified |
| Screenshot and display metadata | Tested |
| Tap | Tested |
| Swipe | Tested |
| BACK | Tested |
| Wait and Done runner controls | Tested |
| Type and HOME human/device controls | Mocked ADB dispatch and validation tested |
| Bounded trajectory recorder | Tested |
| Raw Android screen recording | Tested |
| Bundled GUI-VLA model | Intentionally not included |

Coordinates are integers in the original captured screenshot. Tap and Swipe
are rejected when any coordinate is outside the current frame. Wait and Done
are runner controls rather than device-adapter methods.

Type and HOME are validated human/device-control actions, not model outputs or
canonical runner actions. The v0.1.1 candidate does not add new live-device
evidence for them; its claim is limited to unit/contract validation with mocked
ADB dispatch.

The physical-device run used the same adapter, action contracts, runner,
recorder, and screenrecord helper as the API 33 AVD. No OEM-specific code path
or compatibility patch was required.
