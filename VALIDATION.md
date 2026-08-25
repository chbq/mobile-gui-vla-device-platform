# v0.1.0 validation

The public release candidate is expected to pass the following checks from a
fresh clone with Python 3.10 or newer:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
python -m compileall -q src scripts tests
git diff --check
sha256sum -c SHA256SUMS
```

Release validation covers 37 focused unit and contract tests for device
discovery, display geometry, strict actions, model-boundary parsing, trajectory
durability, failure retention, and screenrecord container validation.

Live Android compatibility evidence is summarized in
[COMPATIBILITY.md](COMPATIBILITY.md). Live tests are not required for the unit
suite and are not run automatically against a user's device.

The release tree is built as a new repository with one root commit. It excludes
private workflow records, host inventories, raw frames, trajectories, videos,
logs, local configuration, exact ADB endpoints, and pairing values.

`SHA256SUMS` covers every tracked release payload except the checksum manifest
itself.
