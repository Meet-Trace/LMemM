# Contributing to Trace

Read [current capabilities](docs/current-build.md) and the [memory bridge contract](docs/assistant-memory-bridge.md) before changing shared behavior.

## Ownership

- @DivSeth: retrieval, assistant experience and model integration.
- @adityakhuntia: Activity inference evaluation, persistent Activities and hierarchical memory.
- Both: bridge contract, authorization/deletion, source identity, shared persistence, packaging and docs.

Handles are confirmed. Both founders were shown as organization Owners in the supplied membership view. Server-side rules are separate: see [owner setup](docs/github-owner-setup.md).

## Branches, commits and reviews

Start `feat/<short-name>` or `fix/<short-name>` from current main for new independent work. Preserve the existing assistant branch and its incremental commits; do not silently merge unrelated experiment/factory branches into it. Keep PRs small enough to review by feature or fix, with their tests. Use descriptive feature/fix commit messages following the existing history. Commit validated slices as they finish; do not manufacture micro-commits or rewrite history for cosmetic reasons.

Each coherent development chunk gets its own PR. Keep independent changes on branches from current main; stack only real dependencies and link the previous/next PRs. Push validated feature and fix increments as they finish so reviewers can follow the actual development and test history. Preserve useful follow-up commits rather than squashing or manufacturing history for appearances.

Policy: main accepts PRs only, no direct pushes, CI green before merge, and at least one owner approval. Cross-cutting changes require the other domain owner's review. Bridge changes need both founders' eyes; when an owner authors the PR, the other owner's approval is required. For outside authors, request both. Do not merge your own PR without the required review. No force-push to shared branches.

CODEOWNERS requests owners but approval from any one matching owner can satisfy GitHub's code-owner setting. It cannot alone enforce both-person/domain expectations. Owners must configure protections and verify the required reviews. [GitHub's documented behavior](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners).

## Validation and CI

Python 3.11 on macOS is the development/CI target. Install `requirements.txt`; no external model credential or capture permission is needed for synthetic checks.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests python -m unittest test_codex_answer_provider test_answer_runtime test_assistant_memory_bridge test_assistant_live_controller test_assistant_editing
PYTHONDONTWRITEBYTECODE=1 python scripts/check_assistant_roundtrip.py
PYTHONDONTWRITEBYTECODE=1 python scripts/check_assistant_ranking.py
PYTHONDONTWRITEBYTECODE=1 python scripts/run_tests.py -v
```

The PR workflow uses macOS for PyObjC/native unit tests and the full isolated suite. It does not grant Screen Recording, activate live capture, run a signed-in model, or establish physical native acceptance. No personal data is loaded. CI execution remains unverified until this branch is published with authorization.

Known baseline failures are carried openly: ECE exact-zero floating comparison; setup-kit/palette accent mismatch; window smoke fake missing `warm`. The full-suite job intentionally reports failures and will be red while these persist: no continue-on-error, deleted tests or hidden expected-failure workaround. Resolve them in scoped follow-ups before claiming CI green or merge readiness. Report actual skips and environment failures, including on hosted macOS.

## Privacy and preservation

Stage named paths/hunks only. Never commit personal retained evidence, screenshots, credentials/tokens, private `context.md` restart files, `output/`, data directories, build artifacts or `.venv` (including symlinks). Do not use broad staging, reset/clean/stash or overwrite somebody else's untracked work.

Keep exclusion/pause/allowlist gates before OCR and queued-frame retention, fail-closed permission handling, owner/source/grant/revision fences and deletion invalidation. No broad memory grant reuse. Ask Trace uses external OpenAI inference through signed-in Codex, labelled Codex default model; connecting is not sending. Every request requires its exact context preview and explicit Send. Storage is local/plaintext. Memory grants no execution authority.

Test only in disposable synthetic directories; never start a tracker against normal data merely to test. Follow the guarded native harness, verify its PID and stop only that process. Record backend tests, renders and physical button acceptance separately.

## Builds and releases

This work targets an isolated test candidate only. Do not overwrite installed apps or invoke destructive build cleanup blindly. Document exact build command, bundle metadata, source commit and qualification evidence. No release, tag, public distribution, push, PR opening or merge is implied by local commit permission. The user performs the manual UI pass and supplies final framing; do not redesign unilaterally.
