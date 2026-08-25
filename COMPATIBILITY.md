# Compatibility

The table records engineering compatibility demonstrated before v0.1.0. It is
not a model-quality, task-success, domain-shift, or latency benchmark.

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
| Bounded trajectory recorder | Tested |
| Raw Android screen recording | Tested |
| Bundled GUI-VLA model | Intentionally not included |

Coordinates are integers in the original captured screenshot. Tap and Swipe
are rejected when any coordinate is outside the current frame. Wait and Done
are runner controls rather than device-adapter methods.

The physical-device run used the same adapter, action contracts, runner,
recorder, and screenrecord helper as the API 33 AVD. No OEM-specific code path
or compatibility patch was required.
