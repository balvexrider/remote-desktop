# Security review: step 1.5 repository protection, live state at ffb68a6 (task 9)

Reviewer: `security-auditor`, fresh subagent. Review worktree detached at `ffb68a6` (head of pull request 2). Change since the second review: `git diff e3c85f4 ffb68a6` (commits `6a5a7d1`, `ea72ab9`, `a8a8a93` and `ffb68a6`), which changes only the evidence record, the plan, ADR 0001 and the stored second report.
Inputs: the plan, the evidence record sections "Second security review", "Publishing and protection (tasks 4 to 6)", "Agent token (task 7)" and "Live checks (task 8)", my two earlier reports, and GitHub's public API, read without authentication. No builder summary was used.

## Verdict

PASS WITH FINDINGS. The live rulesets are active on `main` and `release/*`, and on every tag. Their rules match the stored files, apart from two parameters GitHub adds by default. Every earlier finding that was waiting for the live state is confirmed. The repeat audit of everything GitHub now shows publicly is clean. No Critical or High finding is open.

One new Medium finding (M7) concerns the credential clean-up behind M6. It needs a check by the owner in the account settings, which I recommend before `development-judge` scores the step. Three Low findings and some notes remain.

## What I verified myself and what rests on the record

Verified myself, without authentication, from the public API and the review worktree:
- Visibility public, not a fork, created 2026-12-11T22:37:00Z, default branch `main`.
- Rulesets 29357263 ("main and release branches", branch, active) and 29357264 ("all tags", tag, active), with conditions and rules as below.
- `rules/branches/main` and `rules/branches/release/1.0` each list `creation`, `deletion`, `non_fast_forward`, `required_linear_history`, `required_signatures` and `pull_request` from ruleset 29357263. `rules/branches/feat/1.5-repository-protection` is empty.
- Branches `main` (protected) and the step branch only. No tags. Remote refs from `git ls-remote origin`: the two branches, `refs/pull/1/head`, `refs/pull/2/head`, `refs/pull/2/merge` and `refs/pull/3/head` (`f7662dc`).
- The repository's activity list (18 entries) and public events. The first ref event is the creation of `main` at the rewritten `206557c`. The only force push is `0fbde60` to `f46917f` on `chore/project-identity`. The test branches were created and deleted as the record says.
- All 14 old seven-character hashes return HTTP 422 "No commit found". `0fbde60` returns HTTP 200 as the project identity, with parent `206557c` and tree `3a218ff`, the same as `f46917f`. This confirms L7 as recorded, and that a seven-character lookup finds a commit no branch points to.
- `f7662dc` (the throwaway commit, public for good through `refs/pull/3/head`) is the project identity, parent `aefc789`, tree `56fb0be`, which is `main`'s tree, and changes no files.
- All eight pull request 2 commits (`24a4f49`, `ec18e3f`, `ddac303`, `e3c85f4`, `6a5a7d1`, `ea72ab9`, `a8a8a93`, `ffb68a6`) show as verified with reason `valid`. Pull request 2 is still a draft.
- The account profile shows only the pseudonym `juna` as name, and nothing in company, location, email, blog or bio. Its only public repository is this one. `balvexrider/balvex` returns HTTP 404 without authentication, so it is private.
- The project's agent settings file sets no `GH_TOKEN`, `GITHUB_TOKEN` or other environment variable.
- Both stored review reports match my originals byte for byte.

Rests on the record (needs admin rights or the owner's machine):
- Empty bypass lists. The unauthenticated API leaves out `bypass_actors`. Live checks 1 to 6, run with the owner's admin account and refused, are good indirect evidence that no bypass applies to that account.
- Secret scanning, push protection, vulnerability alerts, private vulnerability reporting, and interaction limits with their expiry (2027-06-12).
- The results of live checks 1 to 8.
- The token's permissions and expiry (2027-03-12), `gh auth status`, the keychain clean-up, the environment variables, and the revocation of the earlier authorisation (owner's word).
- Deletion of the old repository under the previous account (owner's word).

## Earlier findings confirmed against the live state

| ID | Status | Evidence |
|---|---|---|
| H1 | Confirmed closed | Live check 8: a merge with the token into an unprotected throwaway branch was refused with HTTP 403 "Resource not accessible by personal access token". Because the base branch had no rules, the refusal can only come from the token's permissions. Live check 7 shows the same for a settings change. Both rest on the record. Closure also depends on M6 and M7 |
| M1 | Confirmed closed | I saw `creation` live on `release/1.0`. Live check 4 refused a new `release/0.0` with "creations being restricted" (record) |
| M6 | Closed as specified, with a residual gap (M7) | Criterion 8 and task 7 list the checks, and the record gives each result. See M7 |
| L1 | Confirmed closed | I saw the tag ruleset include `~ALL` with `creation`, `update` and `deletion`. Live checks 5 and 6 refused `v0.0.0-check` and `check-tag` (record) |
| L3 and N7 | Confirmed closed | All eight commits verified (above) |
| L7 | Confirmed closed | Checked myself (above). Owner accepted the exposure |
| L8 | Mostly closed, see L11 | Goal and criteria 8 and 9 updated |
| L9 | Closed on the owner's word | Old repository deleted before publishing |
| L4 | Still deferred until after task 10, as planned | |
| L6 | Recorded, now with the second repository, see L10 | |
| N4 | Closed | ADR 0001 line 5 records the owner's approval |
| N6 | Closed | Plan amendment passes the workflow points to step 1.7 |

## Live checks 2 and 3

They are enough for criterion 9, and I do not need a further check.
- Check 2 shows the property the criterion asks for: a force push to `main` is refused. That `pull_request` refuses it before `non_fast_forward` is reached does not matter today, because `pull_request` refuses every direct update to `main` and `release/*`, and a merge through a pull request is never a non-fast-forward. `non_fast_forward` is a second layer that would only act if `pull_request` were removed. I confirmed it is live on both `main` and `release/1.0`.
- Check 3 also shows the property: `main` cannot be deleted. GitHub's own default-branch rule acts first. The `deletion` rule matters for `release/*` branches and for a `main` that stops being the default branch, which needs admin. I confirmed `deletion` is live on `release/1.0`. It cannot be tested by a push today because no `release/*` branch exists and `creation` blocks making one.
- Recommended, not required: when the owner next cuts a hotfix branch under the procedure in guide section 2.10, try a force push and a delete on it after turning the ruleset back on, and record the refusals.

## New findings

### M7. Medium. The keychain clean-up does not show that the removed credential is dead, and the count checks only one user name

Where: evidence record line 116 (the "Agent token (task 7)" section). Plan criterion 8.

Failure scenario: the keychain held an HTTPS credential for the project account that any agent could read with `git credential fill`. Removing it from the keychain does not revoke it at GitHub. The owner revoked "the earlier authorisation of the GitHub command line tool", but a credential that git's HTTPS helper stored may be a different token: a classic personal access token, or the token of another OAuth app or credential manager. If it is still valid, any copy an agent made before the clean-up, or one stored elsewhere on the machine, can still merge and change settings through the API, which undoes H1. Also, the follow-up count only matches lines starting with `username=balvexrider`, and `git credential fill` returns only the first matching entry. A credential stored under another user name, or for `api.github.com` or `gist.github.com`, would not be counted.

Suggested fix: the owner checks, in the account settings, that Developer settings shows no classic personal access token and only the agents' fine-grained token, and that the Applications pages show no authorised OAuth app or GitHub App with repository access. The owner revokes anything else. On the machine, the owner runs `security find-internet-password -s github.com` (and the same for `api.github.com`) without `-g`, so no secret is shown, and records that each reports that no item could be found. Record both results in the evidence record.

### L10. Low. An unidentified private repository on the project account

Where: evidence record, known limits table, the L6 row.

Failure scenario: `balvexrider/balvex` is private (I confirmed the 404 without authentication) and the owner has not yet identified it. The agents' token cannot see it, but the account-wide SSH key can clone and push to it. So agents can read and change a repository outside this project, and if it holds anything personal, that content is one copy away from a public repository. An unknown repository on an account that exists since June 2026 is more likely forgotten than hostile, but nobody has checked.

Suggested fix: before the judge, the owner opens the account's security log and finds the `repo.create` entry for it (date and session), then deletes or moves the repository, or records what it is. If the log shows a session the owner does not recognise, stop under rule 10 and rotate the password, the SSH key and the token.

### L11. Low. Plan criterion 5 still describes only `v*` tags

Where: `docs/plans/2026-12-11-step-1.5-repository-protection.md` line 13.

Failure scenario: criterion 5 says "A ruleset on `v*` tags", while the live ruleset, the goal and criterion 9 cover all tags. The judge scores against the criteria, so they should agree.

Suggested fix: change it to "A ruleset on all tags".

### L12. Low. The live branch ruleset has two parameters that are not in the stored file

Where: evidence record line 104 ("each matches its file in name, target, enforcement, empty bypass list, conditions, rules and parameters"). `.github/rulesets/main-and-release.json` lines 31 to 43. Plan criterion 6.

Failure scenario: the live `pull_request` rule also has `required_reviewers: []` and `require_extra_approval_for_unattributed_changes: true`, which GitHub added by default. GitHub's documentation says the second one has no effect while required approvals are 0. It applies one extra approval to pull requests that GitHub's own coding agent opens without a person attributed, so it will matter once approvals go to 1. The record's claim of an exact match is therefore slightly inaccurate, and a future drift check that compares the file with the live ruleset would flag these two keys.

Suggested fix: add both keys with their live values to the stored file, or correct the record to name them as GitHub defaults.

### N8. Note. A public comment on pull request 1 names the tool and a scratch path

The judge report pasted as a comment on pull request 1 names the agent instructions file and a scratch folder path that contains the tool's name. The identity rule covers commit messages, tag messages, and pull request titles and descriptions, which are all clean (0 matches), not comments. The file and folder names are public in the repository tree anyway. No personal detail is in the comment. If the owner wants comments covered, extend the rule, and post only reports already stored in the repository.

### N9. Note. The public events list dates the "made public" event to the creation time

The `PublicEvent` carries 2026-12-11T22:37:00Z, the repository's creation time, although the record shows the repository was private later that day: the rulesets API returned "make this repository public" after pull request 1 merged at 23:22. This looks like GitHub dating the event to creation. It does not change the audit, but anyone reading the events list may misread it.

### N10. Note. Renewals depend on memory

The token expires on 2027-03-12 and the interaction limits on 2027-06-12. Nothing reminds the owner. When the token expires, agents lose access, which fails safe. When the interaction limits lapse, strangers can post again, which does not fail safe. Consider adding both dates to the roadmap tracking in step 1.9.

## Pre-publication audit, repeated over what is now public

Scope: every commit reachable from `main` (`aefc789`), `refs/pull/1/head` (`5fbc31a`) and the step branch (`ffb68a6`): 25 commits and 233 objects. `f7662dc` (`refs/pull/3/head`) and `0fbde60` (activity view) were read through the API. Same search terms and categories as before: the owner's real name, the owner's home folder path, the previous account's name, the previous account's email number, the owner's company name and the owner's personal email, all case-insensitive.

| Check | Result |
|---|---|
| Author and committer of all 25 commits | 24 have the project identity as both. `aefc789` has the same author and GitHub's web-flow committer |
| Messages, author and committer fields | 0 matches |
| Every file in every commit, text and binary | 0 matches |
| Every reachable object | 0 matches |
| Every path | 0 matches |
| `0fbde60` and `f7662dc` through the API | Project identity, 0 matches |
| Attribution in the four new messages | 0 |
| Pull request titles and descriptions (1, 2, 3), issue comments (2), review comments (0), reviews (0), repository metadata, account profile, account repository list | 0 matches outside API URLs. The only raw matches were account URLs in the API answers, whose path matches the home-folder term when case is ignored. Attribution: 0 in titles and descriptions, see N8 for one comment |
| gitleaks over 25 commits | 1 match, the known fake fixture in the guard's test file at `24ccf7f` (N1 of the first review) |
| Old history | All 14 old hashes not found on GitHub |

Result: nothing GitHub now shows for this repository holds a personal detail or a real secret.

## Open before `development-judge`

- M7: the owner's check of tokens and authorised apps, and the keychain count of any account. Recommended before the judge. If deferred, open an issue with the owner's agreement, as the guide allows for Medium findings.
- L10: the security log check for the second repository. Recommended before the judge.
- L11 and L12: one-line text fixes.
- After the judge: task 10 (the owner's merge, the first through the ruleset), then L4 (the merge commit's time zone). Pull request 2 is still a draft and must be marked ready.

## Commands run (all read-only)

- In the review worktree: `git status`, `git rev-parse`, `git log`, `git diff --stat` and `git diff e3c85f4 ffb68a6`, `git for-each-ref`, `git ls-remote origin`, `git rev-list`, `git cat-file --batch`, `git grep -I` and `-a` over all revisions, `git show` piped to `cmp`, `grep` and `awk` on the plan, evidence record and agent settings file, and `gitleaks git --redact -v` over the three heads.
- From the scratch folder, without authentication: `curl` to the GitHub API for the repository, `rulesets`, `rulesets/29357263`, `rulesets/29357264`, `rules/branches/` for `main`, `release/1.0` and the step branch, `branches`, `tags`, `activity`, `events`, `pulls`, `issues`, `issues/comments`, `pulls/comments`, `pulls/N/reviews`, `commits/<hash>` for the eight pull request 2 commits, `0fbde60`, `f7662dc`, `f46917f` and the 14 old hashes, `users/balvexrider`, `users/balvexrider/repos` and `repos/balvexrider/balvex`. `jq` to read the answers. GitHub documentation already saved from the first review.
- Blocked by the guard: none. My first audit run passed several revisions in one shell variable, which this shell does not split, so it failed with an error. I re-ran it with the revisions written out. `gh api` and `git fetch` were not attempted.
- At the end, the review worktree is clean at `ffb68a6`, and the remote heads of `main` (`aefc789`) and the step branch (`ffb68a6`) are unchanged.
