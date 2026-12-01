# GitHub owner setup — pending server-side actions

Confirmed handles: @DivSeth and @adityakhuntia. The supplied membership view showed both as organization Owners. The connector could not verify roles through API (403); CLI auth initially returned an invalid-token error. Repository files do not change GitHub settings, and none of the actions below is claimed complete.

1. On Meet-Trace/Trace, configure a main ruleset/protection: PRs required, at least one approval, code-owner review, resolve conversations, dismiss stale approvals, no force push/deletion/direct bypass (including admins as appropriate), and required Trace PR checks once their names exist on the server. Decide any emergency bypass explicitly.
2. Record the two-person review rule: cross-domain PRs require the other owner. Bridge PRs require both founders to read them, with the non-author owner approving; outside authors need both owners. CODEOWNERS alone accepts any matching owner's approval, so verify the domain rule manually.
3. Create a GitHub Project with Backlog / In progress / In review / Done. Add milestones A discovery, B governance, C isolated candidate, D packaged qualification, E real memory + M5, F user UI pass/framing, G Aditya handoff. M5/UI pass are user-led; no final handoff before them.
4. Re-confirm both org roles and repository write/admin access. Refresh CLI authentication locally (`gh auth login -h github.com`); never share or commit a token. No auth refresh changes protections by itself.
5. Create/sync the seven labels from `.github/labels.json`. With authenticated, authorized CLI: `gh label create NAME --repo Meet-Trace/Trace --color HEX --description TEXT --force` for each entry. Label definitions on disk are not remote labels.
6. Inspect repository CODEOWNERS errors and workflow results after authorized publication. Existing baseline failures will make the full-suite check red; resolve them without concealing failures before enabling a merge-ready claim.

No board, milestone, remote label, protection or member-role change has been made by preparing these files. Existing factory workflows are outside this change and were not edited.
