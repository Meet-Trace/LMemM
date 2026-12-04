# Local V2 Capture Implementation Plan

> **For agentic workers:** execute inline with superpowers:executing-plans. The user has authorized implementation; preserve the no-agent preference unless a skill explicitly requires a bounded review.

**Goal:** Produce a signed, opt-in, isolated V2 capture utility and verify fresh producer data from a controlled local session.
**Architecture:** Thin restricted entry around unchanged producer modules; separate local bundle/dataset; no normal-app replacement. Add a deterministic count-only inspector and a reproducible local builder.
**Tech Stack:** Python 3.11, existing PyObjC/py2app runtime, upstream SQLite/Vision/ScreenCaptureKit.
**Spec:** docs/superpowers/specs/2026-12-03-v2-local-capture-design.md

## Global Constraints
- Producer revision c612be79c3dd25294192bf867cba6e1918705875; trace_v2 files unchanged.
- TextEdit-only, front_app scope, no input events/browser automation/network inference.
- Explicit 10–300-second run; fresh private session; legacy capture paused or absent; preflight fail closed.
- Separate signer-bound com.meettrace.v2.capture-pilot; status-only default launch.
- Keep data/screenshots/credentials/local artifacts out of Git; normal tracker/data and original branches preserved.

## Review Focus
- Permission revoked or legacy capture resumed during a run: block subsequent content reads.
- App switch between metadata reads: withhold content, never widen screenshot scope.
- Reused/symlinked/overlapping data paths: refuse before store creation.
- Frozen OCR worker dispatch: only the fixed OCR module is allowed, never recursively start capture.
- Unsupported runtime or partial build: reject; never replace a pre-existing app.

### Task 1: Restricted capture entry and contract
Files: scripts/v2_capture_pilot.py; tests/test_v2_capture_pilot.py; docs/v2/local-capture-pilot.md; design/plan docs.
- [ ] Write failing tests for duration/path/preflight/legacy fences and allowed/denied/racing app reads against the real upstream pipeline.
- [ ] Implement status-only default entry, restricted sources, bounded run and count-only inspection.
- [ ] Run capture-free producer and new regression suites; inspect results.
- [ ] Commit/push the coherent runner increment.

### Task 2: Signed reproducible utility
Files: scripts/build_v2_capture_pilot.py; tests/test_v2_capture_pilot_build.py.
- [ ] Test output preservation, source provenance and frozen worker dispatch; implement minimal builder.
- [ ] Build from verified donor runtime; verify signatures/resources and status-only launch.
- [ ] Commit/push the builder increment; open a focused PR stacked on the actual producer branch.

### Task 3: Controlled fresh session
- [ ] Request human Screen Recording/Accessibility approval at the exact bundle path and safe TextEdit preparation.
- [ ] Pause verified legacy capture; run bounded pilot; inspect observation/reader/Moment counts and exact revision links locally.
- [ ] Verify clean stop/OCR-child exit and restore prior legacy state.
- [ ] Record results/limitations, self-review and bounded fresh review; update PR/context without personal evidence.
