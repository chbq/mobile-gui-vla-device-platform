# v0.1.1 candidate provenance

The candidate starts from public commit
`ee2508e524b6dfb1752d14b45f92058dce805730` and synchronizes the reviewed
Platform implementation at
`d0abcbea603be151dbbe1f978b652d3051707c22` without importing upstream Git
history.

The following files are byte-identical to that reviewed implementation:

- `src/mobile_gui_vla_platform/adb.py`
- `src/mobile_gui_vla_platform/contracts.py`
- `src/mobile_gui_vla_platform/model_boundary.py`
- `tests/test_actions_v02.py`
- `tests/test_adb.py`

`src/mobile_gui_vla_platform/__init__.py` differs only in the public package
version (`0.1.1` instead of the upstream Platform version). Public README, API,
compatibility, validation, package metadata, and checksum-manifest changes are
release-facing adaptations. All other source and test payloads remain unchanged
from the public base.

No private workflow/capsule records, Data Lab code, raw trajectories, frames,
videos, device/runtime identifiers, credentials, or secrets are included. The
candidate is local-only pending separate publication authorization; this record
does not claim a tag or GitHub Release exists.
