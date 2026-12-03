# What Trace currently does

Trace is a work journal and project memory for macOS, with a working Ask Trace assistant in development. The installed older app is not the latest qualified candidate.

## Available in the code

With permissions and supported-source setup, the app remembers local work context, lets users browse Projects/recent work, attach typed or voice notes, return to pending notes, save project notes/excerpts and search retained sources. Users can inspect snapshots, open permitted originals, record tasks/decisions, pause remembering, manage permissions and delete memory. This is not a claim that every app/capture path was freshly accepted.

Ask Trace takes a question plus optional pasted context, searches already-enabled Projects without requiring a Project choice, and lets users inspect sources. Review & ask shows the full outbound context. Explicit Send invokes external OpenAI inference through signed-in Codex (Codex default model), followed by cited answers, copy, edited save to an enabled Project and later retrieval. Connecting alone sends nothing. The native development flow passed with invented data, including cancellation/revocation; synthetic success is not real-query accuracy.

## Still open

Real Aditya-memory export/source-revision integration and representative query evaluation; durable Activity lifecycle/hierarchy; packaged app qualification; physical assistant hotkey reopening; supported-app live capture/privacy acceptance. No whole-day memory or accuracy percentage is claimed. The assistant does not autonomously act in other apps. The user defines final UI framing after a manual pass.

The three known suite failures are documented in CONTRIBUTING. Local storage is plaintext. Normal tracking/recall is local; Ask Trace's approved model request is external.

## Build and test

Install Python 3.11 and `requirements.txt` on macOS. Test commands and review rules: [CONTRIBUTING](../CONTRIBUTING.md). Bridge identity, membership, source and deletion contract: [assistant-memory-bridge.md](assistant-memory-bridge.md).

For a separate test candidate, use py2app's isolated directories rather than `build_app.sh` (which removes build/dist). From an isolated tracked-source copy, first build the voice helper, then run the environment's Python with `setup.py py2app --dist-dir <new-dist> --bdist-base <new-build>`, and sign/verify only that candidate. Record actual command/output metadata; this is not a release. Standalone data lives in Application Support, not in the signed bundle. Qualification must use disposable synthetic data rather than launching normal capture.

Codex discovery supports `LMEMM_CODEX_PATH` as an explicit absolute executable path; it never silently falls back from an explicit unsupported version. Otherwise it searches installed supported CLIs, including NVM native packages without requiring node on Finder's PATH. The minimum version and ChatGPT sign-in checks still apply. These dependencies are not bundled user credentials or an on-device answer model.
