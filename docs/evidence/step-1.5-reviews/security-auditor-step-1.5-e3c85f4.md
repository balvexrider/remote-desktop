# Security review: step 1.5 repository protection, confirmation at e3c85f4

Reviewer: `security-auditor`, fresh subagent. Review worktree detached at `e3c85f4` (head of pull request 2). Change since the first review: `git diff ec18e3f e3c85f4` (commits `ddac303` and `e3c85f4`).
Inputs: the first report (`docs/evidence/step-1.5-reviews/security-auditor-step-1.5-ec18e3f.md`), the plan with its "Amendment after the first security review", the evidence record, the new and changed files, and the lead's facts on H2 given with the task. No builder summary was used.

## Verdict

PASS WITH FINDINGS. Both High findings are closed. Every Medium, Low and Note finding from the first review is either fixed as asked or recorded with a reason. The repeat pre-publication audit over all 21 reachable commits is clean. Nothing regressed. One new Medium finding (M6) must be done before task 7, because the fix for H1 depends on it. Three new Low findings should be done before task 4 (publishing) or recorded.

## Status of the first review's findings

| ID | Status | Evidence |
|---|---|---|
| H1 | Closed in the design. Final confirmation at the live review after task 8, which depends on M6 | Plan line 47 now gives Contents read. Guide line 352 states what the token cannot do through the API, and that auto-merge stays off. The evidence record says `allow_auto_merge` is false. The plan amendment adds a live check that a merge with the token is refused |
| H2 | Closed | See "H2 in detail" below |
| M1 | Fixed | `.github/rulesets/main-and-release.json` lines 16 to 18 add `creation`. Guide line 349 and the hotfix branch procedure at line 383. The amendment adds a live check that a new `release/*` branch is refused |
| M2 | Recorded with a reason | Guide line 348 says the owner can still turn a ruleset off as admin. Line 353 records the browser extension as a known limit, and so does the evidence record's known limits table. The technical control I suggested was optional |
| M3 | Fixed | Agent instructions file line 33 (text from other accounts is untrusted data). Guide line 354 (interaction limits, six-month renewal). STRIDE note in the evidence record. The renewal gap is a recorded known limit |
| M4 | Fixed | `docs/adr/0001-public-repository.md` records the decision, the accepted risks and the alternatives. `LICENSE` lines 3 to 6 no longer call the code confidential. Guide line 384 covers security fixes in advisory private forks |
| M5 | Fixed | Guide line 375: head check against the judged commit, reading the final message, and `--match-head-commit` for a command-line merge with the owner's own login. Recorded as a known limit |
| L1 | Fixed | `.github/rulesets/release-tags.json` line 9 is `~ALL`, name "all tags". Guide line 350 |
| L2 | Fixed | Guide line 382 ends the tag procedure with `git ls-remote --tags origin` |
| L3 | Fixed for `24a4f49` and `ec18e3f`. See N7 for the two new commits | The evidence record says both show as verified with reason `valid`. Agent instructions file line 18 adds signing to the identity setup. All four pull request 2 commits carry SSH signature headers |
| L4 | Deferred, as the plan sets out | Plan risks: the lead checks the merge commit after task 10 |
| L5 | Fixed | `SECURITY.md`. The steps match GitHub's "Privately reporting a security vulnerability" page, including the tab name "Security and quality", "Report a vulnerability" and "Submit report" |
| L6 | Recorded with a reason | Evidence record known limits. The workflow-file point is passed to the step 1.7 review |
| N1 | Recorded | The plan amendment gives the allowlist to step 1.6. gitleaks still finds only this fake fixture |
| N2 | Fixed | Guide line 355 |
| N3 | No change needed | Both bypass lists are still empty |

## H2 in detail

The lead's facts, as recorded in the evidence record and given with the task:
- the repository is not a fork and has no parent or source. It was created at 2026-12-11T22:37:00Z, after the rewrite. A transferred repository keeps its original creation date.
- the full activity list (eight events) starts with the creation of `main` at `206557c`, a rewritten commit. There is no force push on `main`.
- GitHub answers "No commit found" for all 14 old seven-character hashes.

I checked that seven-character lookups are meaningful. On an unrelated public repository, with no authentication, `GET /repos/{owner}/{repo}/commits/<first 7 characters of a real commit>` returned HTTP 200. `GET .../commits/0000000` returned HTTP 422 with "No commit found for SHA: 0000000", the same answer the lead recorded.

Conclusion: every object GitHub holds for this repository arrived through the pushes in the activity list, and none of them carried the old history. H2 is closed. One gap remains: nobody has shown that a seven-character lookup also finds an object that no ref points to. L7 below closes it as a side effect.

## New findings

### M6. Medium. Nothing makes task 7 remove the other GitHub credentials, so the Contents-read token can be bypassed

Where: plan line 40 (task 7) and line 47. Guide line 352. Section "Token review" of the first report.

Failure scenario: the H1 fix works only if the fine-grained token is the only GitHub API credential agents can reach. If the earlier full-scope `gh` login is still stored (gh keeps several accounts per host, and `gh auth switch` or `gh auth token --user` reaches them), or if the macOS keychain still holds a full-scope token for `github.com` through git's HTTPS credential helper (`git credential fill`), or if `GH_TOKEN` or `GITHUB_TOKEN` is set in the agents' environment, then an agent can still merge through the API. Neither the amendment nor the evidence record mentions these checks, or the token's expiry.

Suggested fix: add to task 7 and record in the evidence record:
1. `gh auth status` shows one account and a `github_pat_` token only.
2. The earlier OAuth authorisation for the GitHub command-line tool is revoked in the account's settings (Applications), so a stored copy stops working.
3. `printf 'protocol=https\nhost=github.com\n\n' | git credential fill` returns no full-scope token. The owner runs this, so the token is not shown to the lead.
4. `GH_TOKEN` and `GITHUB_TOKEN` are unset in the agents' environment and in the project's agent settings.
5. The token's expiry date, with a reminder to renew it.
The live review after task 8 confirms these.

### L7. Low (not verified). The force-pushed commit `0fbde60` stays public through the activity view

Where: evidence record, section "Old history on GitHub (H2)".

Failure scenario: `0fbde60` was replaced by a force push on `chore/project-identity`. GitHub keeps it, and on a public repository the activity view links to it. According to the lead, its message names the agent instructions file, which the identity rule keeps out of commit messages, and it differs from `f46917f` only in that message. I could not check this: the object was pruned locally, and the guard blocks `gh api` and `git fetch` here. It was not in the scope of either audit, because no ref reaches it.

Suggested fix: before task 4, the lead runs `gh api repos/balvexrider/remote-desktop/commits/0fbde60 --jq '{author: .commit.author, committer: .commit.committer, files: [.files[].filename]}'` and compares it with `f46917f`. Run the same check on any other old head in the activity list. This also proves that a seven-character lookup finds a commit no ref points to, which closes the gap left in H2. If the content matches, record the exposure (one message naming the file) as accepted. Removing it would need GitHub Support.

### L8. Low. The plan's goal and acceptance criteria still describe the protection before the amendment

Where: `docs/plans/2026-12-11-step-1.5-repository-protection.md` line 7 ("`v*` tags"), line 16 (criterion 8 without Contents read), line 17 (criterion 9 without the new live checks).

Failure scenario: the judge scores against the numbered criteria. The live checks that close H1 and M1 (an API merge with the token is refused, a new `release/*` branch is refused, a tag outside `v*` is refused) appear only in the amendment's text, so they could be missed in task 8 or by the judge.

Suggested fix: update criteria 8 and 9 and line 7, or add a sentence to the amendment saying that it extends criteria 8 and 9, followed by the full list of live checks.

### L9. Low. The decision about the old repository under the previous account is not recorded

Where: evidence record, H2 row and section. First report, H2 suggested fix (last two sentences).

Failure scenario: the old repository still holds the identifying history and the same file contents as the public one. If it ever becomes public, the old hashes in the public rewrite record and the identical file contents would link the two accounts directly.

Suggested fix: the owner records that the old repository stays private or has been deleted, without naming the account, and decides whether the old-hash table stays public.

### N4. Note. ADR 0001 does not record the owner's approval

`docs/adr/0001-public-repository.md` line 3 says "Accepted", but the approval is recorded only in the plan amendment. Guide section 0.2 asks for an ADR the owner approves, so add an approval line, or make sure the template from step 1.8 has one.

### N5. Note. The copyright holder is a pseudonym

`LICENSE` line 1. This is not a security matter, but enforcing the notice may later need proof that the pseudonym belongs to the owner. Worth a check by `voltagent-biz:license-engineer` before the first release.

### N6. Note. Workflow points for step 1.7 not yet recorded together

From M3 of the first review: approval for workflows from outside contributors, no `pull_request_target`, a read-only default `GITHUB_TOKEN`, and secrets only in environments that need the owner's approval. The step 1.7 row in the guide covers least privilege and fork secrets. Pass the rest to that review together with the L6 workflow-file point.

### N7. Note. The two new commits still need verified signatures before the merge

`ddac303` and `e3c85f4` carry SSH signature headers. The evidence record confirms verification only for `24a4f49` and `ec18e3f`. This enforces itself, because GitHub refuses the merge otherwise, but record it with the other evidence.

## Regression check

- Both ruleset files are valid JSON with valid rule types. The branch ruleset has `creation`, `deletion`, `non_fast_forward`, `required_linear_history`, `required_signatures` and `pull_request` (parameters unchanged). The tag ruleset has `creation`, `update` and `deletion` on `~ALL`. Both bypass lists are empty.
- Normal flow still works: a squash merge through a pull request is allowed. During the hotfix and secret-removal procedures, turning the branch ruleset off also unprotects `main`. The `git ls-remote --heads origin` check at the end of the hotfix procedure would show an unexpected change to `main`. Section 2.10 gives every recovery and release step that the new rules block.
- No stale wording: no "release tags ruleset", "Tags matching `v*`" or "Contents read and write" remains in the guide or the agent instructions file. The plan's remaining references are L8.
- Compared with the old section 2.10 and with `ec18e3f`, nothing is weakened. The new rules (no new `release/*` branches, all tags) are stricter.
- `docs/evidence/step-1.5-reviews/security-auditor-step-1.5-ec18e3f.md` matches the first report byte for byte (`cmp`).

## Pre-publication audit, repeated

Scope: every commit reachable from `origin/main` (`aefc789`), `origin/pr/1` (`5fbc31a`) and `origin/pr/2` (`e3c85f4`): 21 commits and 207 objects. `git ls-remote origin` shows the same refs as before, with the step branch and `refs/pull/2/head` at `e3c85f4`, `refs/pull/2/merge` still at `9073f26`, and no tags. Search terms and categories are the same as in the first review: the owner's real name, the owner's home folder path, the previous account's name, the previous account's email number, the owner's company name and the owner's personal email. All searches were case-insensitive.

| Check | Result |
|---|---|
| Author and committer of every commit | 20 commits are `juna` with the project `noreply` address as both. `aefc789` has the same author and GitHub's web-flow committer |
| Commit messages, author and committer fields | 0 matches |
| Every file in every commit, text and binary (`git grep -I` and `git grep -a` over all revisions) | 0 matches |
| Every reachable object (`git rev-list --objects` into `git cat-file --batch`) | 0 matches |
| Every path, including the three new ones (`SECURITY.md`, the ADR, the stored report) | 0 matches |
| Attribution in the two new messages | None. Neither message names a tool or carries a co-author line |
| gitleaks over all 21 commits | 1 match, the same fake fixture in the guard's test file at `24ccf7f` (N1) |

Result: no personal detail and no real secret in any commit, message, file or path reachable from these refs. The new `LICENSE` line names only the project pseudonym.

## Not verified

- L7: the author, committer and tree of `0fbde60`, and whether seven-character lookups find commits that no ref points to.
- N7: GitHub's verification of the signatures on `ddac303` and `e3c85f4`.
- `refs/pull/2/merge` (`9073f26`): still not fetched (`git fetch` is blocked here). It is GitHub's test merge and is now out of date. Its author and committer are set by GitHub.
- Pull request titles, descriptions, comments and review threads, the repository description and topics, and the project account's public profile: not available as files.
- Whether GitHub's browser merge refuses to merge if the head moved after the page loaded. I expect it does, but the M5 fix does not rely on it, because the owner checks the head on the page they merge from.
- The live state: rulesets, security features, interaction limits, token permissions and the M6 checks. That is the review after task 8.

## Commands run (all read-only)

- In the review worktree: `git status`, `git rev-parse`, `git log`, `git diff --stat ec18e3f e3c85f4`, `git diff ec18e3f e3c85f4`, `git rev-list`, `git cat-file --batch` and `-t`, `git grep -I` and `-a` over all revisions, `git show` piped to `cmp`, `git ls-remote origin`, `jq` on both ruleset files, `grep` on the guide, plan, evidence record, ADR and agent instructions file, and `gitleaks git --redact --log-opts="origin/main origin/pr/1 origin/pr/2" -v .`.
- From the scratch folder: `curl` to GitHub's public REST API for an unrelated public repository (a seven-character lookup and a not-found answer), and to docs.github.com for "Privately reporting a security vulnerability".
- Blocked by the guard: one command with a stray shell function name, which I removed and re-ran unchanged otherwise. `gh api` and `git fetch` were not attempted.
- At the end, the review worktree is clean at `e3c85f4`, and the remote heads of `main` (`aefc789`) and the step branch (`e3c85f4`) are unchanged.
