# Android and AVD setup

The reference emulator target is a Pixel 6 hardware profile running Android 13,
API 33, Google APIs, and the x86_64 ABI. The first reference run is headless,
cold, and uses no snapshot.

## Requirements

- Linux host with working KVM access.
- JRE 17 or newer.
- Sufficient local storage for the Android SDK, system image, and AVD.
- Network access to the official component URLs in
  `configs/android_components.lock.toml`.

## Configure paths

```bash
cp configs/paths.env.example configs/local.env
```

Edit only the local file. It is ignored by Git. The principal variables are
`ANDROID_HOME`, `ANDROID_USER_HOME`, `ANDROID_AVD_HOME`,
`GUI_VLA_RUNTIME_ROOT`, `GUI_VLA_CACHE_ROOT`, and `GUI_VLA_DATA_ROOT`.

## Install and run

```bash
source configs/local.env
scripts/install_android_packages.sh
scripts/create_reference_avd.sh
scripts/run_reference_avd.sh
```

The scripts install official Android components into the configured local SDK
root. Android SDK binaries, emulator binaries, system images, and writable AVD
state are not part of this repository and should not be redistributed with a
project release.
