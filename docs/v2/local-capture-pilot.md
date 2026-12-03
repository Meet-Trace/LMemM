# A controlled local V2 capture session

This utility exercises the real V2 producer on another Mac, using new observations. It is a separate development app; it does not replace the installed Trace app or connect V2 to Ask Trace yet. Its PR is based on the actual producer branch, `claude/project-thread-2174cx-j-moment-goals`, at c612be79c3dd25294192bf867cba6e1918705875. Producer files under `trace_v2/` remain unchanged.

## Capture restrictions

The utility is named **Trace V2 Capture**, bundle identity `com.meettrace.v2.capture-pilot`, signed with the persistent local development signer. Launching it reports idle status and never starts capture. Each run needs an explicit fresh session name and 10–300-second duration. Data stays owner-private under `~/Library/Application Support/Trace/V2-Pilot/SESSION`, separate from both V1 and default V2 data. Existing sessions and symlinked destinations are refused.

The first pilot allows TextEdit only. Other apps fail closed before window metadata, screenshots, OCR or accessibility text are retained. Foreground changes and permission/pause state are checked again before content readers. Screenshot scope is fixed to upstream `front_app`, which can include **all TextEdit windows**; close personal TextEdit documents before the session. Upstream private-window, secure-input and secret-redaction gates remain. Browser automation, input-event recording and network/model inference are disabled. This does not qualify those paths or ordinary unrestricted daily use.

Legacy Trace must be paused or absent. The wrapper checks its PID/status files at start and before content reads. A resumed legacy capture or revoked permission blocks subsequent reads; it does not erase previously allowed evidence. Sessions stop automatically, and the underlying OCR worker is closed through the producer shutdown path. No login item or launch agent is installed.

## Build and local commands

Build into a new output path from the committed producer-based feature checkout:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/build_v2_capture_pilot.py \
  --runtime "$HOME/Applications/Trace.app" \
  --output /absolute/new/path/Trace-V2-Capture.app
```

The builder verifies the donor signature, exact producer tree, packaged source hashes and final signature. It refuses an existing output and ad-hoc signing. It does not install or launch the result. Local signed artifacts and all retained evidence stay out of Git. External distribution still needs proper Developer ID signing/notarization.

For a canonical local installation at `~/Applications/Trace V2 Capture.app`:

```sh
"$HOME/Applications/Trace V2 Capture.app/Contents/MacOS/Trace" status
# After human approval, request each OS permission once:
"$HOME/Applications/Trace V2 Capture.app/Contents/MacOS/Trace" request-access screen
"$HOME/Applications/Trace V2 Capture.app/Contents/MacOS/Trace" request-access accessibility
# Pause legacy Trace using its supported UI/CLI and verify the acknowledgement first.
"$HOME/Applications/Trace V2 Capture.app/Contents/MacOS/Trace" run \
  --session controlled-work-01 --duration 180
```

Start/stop and permissions must be physically verified. Do not treat a source test, checkmark or synthetic fixture as a live capture result. If the runner fails, preserve its private session for local diagnosis; do not silently reuse it. Resume the legacy app only after checking the pilot/OCR worker stopped, and restore its original pause state.

## Inspecting the result

`pilot-session.json` records producer/build identity, restrictions and initial permission facts. `pilot-outcome.json` and `runner_stats.json` give counts/statuses. The V2 SQLite store holds exact Observation IDs, raw/redacted extraction revisions, screenshot hashes, structure links and Moment membership/revision records. Inspect those locally for the subsequent adapter; reports do not print retained text. Real-purpose inference is a later explicit step; no fabricated purpose/group or current digest is attached to an older inference.

A short session can produce provisional Moments. Keep upstream timing/state semantics and report missing/failed readers honestly. New local data tests a second environment; multiple users and varied sessions are still needed for a reliability claim.
