# User manual UI pass — not completed

The user performs this pass and states the final framing. Codex fixes clear bugs with suitable tests, then implements only the user's chosen framing. Do not freelance a redesign. C/D packaging is an isolated technical test candidate; the final UI-framed app is bundled again after this pass.

Use only the candidate's guarded synthetic-data entry for destructive controls and capture-off checks. Live permissions/capture require the user's deliberate setup; passing a synthetic assistant check does not qualify real capture privacy.

For each row record Pass / Bug / Framing change / Not tested, build SHA, theme, reproduction and expected behavior. Do not publish personal screenshots or retained text.

- [ ] Main window: empty state, recent work, Project list, Project detail, Overview resume/recent-work strip, navigation/back/search.
- [ ] Project Memory: enable/disable, notes/excerpts, search/time filters, no matches/loading, source inspection/back, authorized original, task/decision action, delete/revoke in disposable data.
- [ ] Ask Trace: question/pasted context → Find context → inspect sources → Review & ask → complete outbound preview/destination → Connect (no send) → explicit Send → generating/cancel → supported/interpretation/suggestion blocks and citations → inspect/back → copy → edit/save into an enabled Project → retrieve saved text.
- [ ] Ask Trace edge cases: empty question, no history, unavailable/signed-out/old Codex, provider error/retry, edit/close during generation, source deletion clearing preview/answer, no enabled save Project, uncertain save retry/restart.
- [ ] Notes: Ctrl+Option+N, typed note, voice note only with explicit microphone/speech permission, edit/cancel/save, return-to-item pending note, complete/reopen where supported.
- [ ] Menu/pill: open app/Ask Trace, pause/resume, status, permitted apps, permission off/restart guidance, reopen setup, delete controls only in disposable data.
- [ ] Keyboard: editing/copy/paste, focus traversal, Escape/close; physically verify Ctrl+Option+Space reopening (still unverified).
- [ ] Light and dark: every screen above, long source titles/text, scroll, window size, clipping, readable disabled/error states.
- [ ] Recovery: reopen candidate, restart its owned service, permission recovery, no duplicate tracker against one data directory.
- [ ] Record the user's final framing in their own words before implementing layout/visual changes.

Known gaps carried into the pass: main-window smoke fake lacks `warm`; physical assistant hotkey is unverified; real-query relevance/entailment unmeasured; Activity grouping/hierarchy and real memory export not fully integrated. The other two suite baselines are ECE float residue and accent mismatch. Rerun focused + full suite and native M4 after implementing the approved framing.
