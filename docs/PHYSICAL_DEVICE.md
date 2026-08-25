# Physical devices and Wi-Fi ADB

Use a dedicated or sanitized device context. Clear private notifications and
avoid account, payment, messaging, security, and destructive actions.

## Wireless debugging

On Android 11 or newer, enable Developer options and Wireless debugging. Use
the pairing endpoint and pairing code shown by the phone only in the local
terminal:

```bash
adb pair PAIR_HOST:PAIR_PORT
adb connect PHONE_HOST:CONNECT_PORT
adb devices -l
```

Pairing codes, endpoint values, and exact serials are ephemeral secrets. Do not
place them in shell history intended for sharing, Git, issue reports, or public
artifacts.

The v0.1.0 physical-device evidence covers Wi-Fi ADB. USB physical-device
transport has not yet been verified and must not be inferred from the Wi-Fi
result.

## Closeout

After the experiment:

```bash
adb disconnect PHONE_HOST:CONNECT_PORT
adb devices -l
```

If the device will not be used again soon, turn off Wireless debugging, forget
the paired workstation, and disable any OEM-specific debug-input authorization
enabled only for the test. Bootloader or OEM unlocking is not required.
