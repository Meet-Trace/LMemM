# Inputs needed from the memory producer

Real V2 data and its purpose export are on Aditya's Mac, not this Mac (confirmed November 30). Synthetic fixtures support packaging and UI work meanwhile. Real integration and M5 remain open. This document is a request to share with Aditya, not a message already sent.

Please provide the producer branch/commit, a small consented or invented V2 database/export pair, and the exact retained source references used by inference. Prefer a minimal fixture first. Do not commit personal databases, screenshots, exports or credentials.

For each Moment we need its stable ID and revision, exact retained evidence and source identity (file/artifact, app, capture interval, text), plus the existing authorized Trace Project/source binding. Include any extraction revisions or neighboring observations that influenced its purpose. A title, Moment ID, or group array index alone cannot prove that a purpose belongs to the retained source currently shown.

For the current interim JSONL bridge, `moments[].record_digest` must be SHA-256 of the exact retained JSONL record as canonical JSON: `sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False`, UTF-8. Bind it when preparing the inference input. If the purpose was inferred from a different revision or different observation context, regenerate or provide a verifiable revision mapping; do not add today's digest to an old purpose just to satisfy the checker.

The inspected V2 experiment uses SQLite Moment revisions and observation/extraction packets. It does not expose the legacy JSONL source join. A V2-to-authorized-source adapter still needs those inputs and agreement on the mapping; this checker does not implement that adapter or a durable Activity registry. Persistent Activities/hierarchy remain Aditya's ownership.

Read-only local check for an already adapted interim export:

```sh
.venv/bin/python scripts/check_moment_export.py --moments /path/to/private/moments --export /path/to/private/assistant-moment-goals.json
```

It uses the bridge's owner/private-file checks, reports counts only, returns nonzero for missing/stale/unavailable sources, and changes no inputs. Success checks exact record digests only. Runtime authorization, group membership, source resolution and retention fences still decide whether any purpose can appear. It does not send context externally.

Until inputs arrive, use the synthetic native harness and saved notes/excerpts for technical acceptance. Do not present their success as real-day integration, Activity accuracy, or answer precision. M5 remains a separate user-led session with exact preview and explicit Send per personal request.
