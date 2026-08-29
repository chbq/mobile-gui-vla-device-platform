# Trajectory format

A trajectory directory contains:

```text
trajectory.json
steps.jsonl
frames/
visual/        # optional
```

`steps.jsonl` is append-oriented. Each completed transition is flushed before
the next prediction or action begins, so a later model or device failure does
not erase prior successful transitions. `trajectory.json` records terminal
status, termination reason, device metadata, and optional visual artifacts.

Each transition binds:

- the source frame ID and SHA-256;
- the prediction's source-frame provenance;
- the strict canonical action;
- execution status or error;
- the next frame ID and SHA-256;
- stage timings that are diagnostic unless a separate clean benchmark is run.

Frame paths are unique and content-addressed by recorded SHA-256. A frame ID may
not silently refer to different bytes.

## Canonical actions

- `Tap(x_px, y_px)`
- `Swipe(x1_px, y1_px, x2_px, y2_px, duration_ms)`
- `BACK`
- `Wait(duration_ms)`
- `Done`

All coordinates refer to the original captured frame. Unknown or extra fields,
booleans masquerading as integers, unsupported keys, and out-of-bounds values
are rejected.

`TypeAction` and `HomeAction` are separate human/device-control contracts. The
model parser and canonical v0.2 trajectory runner intentionally reject them.
