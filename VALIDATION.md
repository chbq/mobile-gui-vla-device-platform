# v0.1.1 candidate validation

The public release candidate is expected to pass the following checks from a
fresh clone with Python 3.10 or newer:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
python -m compileall -q src scripts tests
git diff --check
sha256sum -c SHA256SUMS
```

Release validation covers 40 focused unit and contract tests for device
discovery, display geometry, strict actions, model-boundary parsing, trajectory
durability, failure retention, screenrecord container validation, and validated
Type/HOME human-device dispatch. Type and HOME remain rejected by the model
parser.

Live Android compatibility evidence is summarized in
[COMPATIBILITY.md](COMPATIBILITY.md). Live tests are not required for the unit
suite and are not run automatically against a user's device.

The public tree excludes private workflow records, host inventories, raw
frames, trajectories, videos, logs, local configuration, exact ADB endpoints,
pairing values, and Data Lab code or records.

`SHA256SUMS` covers every tracked release payload except the checksum manifest
itself.
