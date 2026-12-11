# Security review: step 1.5 repository protection, task 3

Reviewer: `security-auditor`, fresh subagent. Review worktree detached at `ec18e3f` (head of pull request 2). Base `aefc789`.
Inputs: the approved plan, `git diff origin/main ec18e3f`, guide sections 2, 3 and 4.1, the agent instructions file ("Identity and privacy", "Rules that are never broken"), the step 1.4 evidence record, and GitHub's public documentation. No builder summary was given, and none was used.

## Verdict

FAIL, for now. The pre-publication audit of the reachable history is clean. The ruleset files are valid and match plan criteria 4 and 5. Two High findings stay open:

- H1: the planned agent token can still merge pull requests into `main`.
- H2: nobody has yet checked whether GitHub still holds the pre-rewrite commits, and the public record lists their hashes.

Both can be closed before task 4 without changing the ruleset files. H1 needs a one-line change to the plan and guide plus one live check. H2 needs a few read-only lookups. Stop rule 2 applies until they are closed, and stop rule 10 applies to H2.

## Findings

### H1. High. The planned token keeps Contents write, so an agent can merge any pull request into `main` without the owner

Where: plan line 47 (token permissions), guide `docs/development-guide.md` line 352, plan line 7 (goal).

Failure scenario: the ruleset has 0 required approvals and no status checks, and owner and agents use the same GitHub account. GitHub cannot tell the owner's merge from an agent's merge. An agent with the planned token calls `PUT /repos/balvexrider/remote-desktop/pulls/N/merge` or `.../merge-async`, through `gh api`, `curl`, or a script file, and the squash commit lands on `main`. The only control is the client-side guard hook. Its step 1.4 known limits already say that script files and code on standard input are not inspected (rest of M2), and the step 1.4 evidence record says plainly that the rulesets "do not stop a merge made with the owner's GitHub token". So the rule "only the owner merges" is not enforced by GitHub, and the plan goal ("that includes an agent holding the project account's credentials") is only half met.

Evidence: GitHub's "Permissions required for fine-grained personal access tokens" page lists, under Repository permissions for "Contents", write access for `PUT /repos/{owner}/{repo}/pulls/{pull_number}/merge` and `.../merge-async`. The same Contents write permission also allows:
- `POST /repos/{owner}/{repo}/releases`, `PATCH .../releases/{id}`, and `DELETE .../releases/{id}` and `.../releases/assets/{id}`. An agent could publish, change or delete GitHub Releases, or swap the assets of a release the owner made. The tag ruleset does not cover Release objects or assets.
- `POST /repos/{owner}/{repo}/git/refs` and `POST .../git/tags`, which can create tags outside `v*` (see L1).
- `POST /repos/{owner}/{repo}/secret-scanning/push-protection-bypasses`. An agent could grant itself a bypass for the push protection that task 5 turns on.
- `POST /repos/{owner}/{repo}/dispatches`, which triggers `repository_dispatch` workflows once Actions exist.

Pull request creation (`POST /repos/{owner}/{repo}/pulls`) and editing need only "Pull requests" write. Pushes go over SSH, so the token does not need Contents write for them.

Suggested fix: in plan line 47 and guide line 352, set the token to Contents read, not read and write. Add to criterion 9 a live check with the agents' token: a merge through the API is refused with 403. Run it against a throwaway pull request whose base is a throwaway unprotected branch, so that a wrong result does no harm. Also record that `allow_auto_merge` stays off, because an auto-merge that the owner turns on would merge whatever an agent pushes later. If the owner keeps Contents write for some reason, record "agents can merge through the API, and only the guard stops it" as a known limit with an owner-approved target. Do not describe server-side protection against agent merges in the guide until then.

### H2. High (not verified). Pre-rewrite commits may still be reachable on GitHub, and the history-rewrite record publishes their hashes

Where: `docs/evidence/2026-12-11-history-rewrite.md` lines 15 to 32.

Failure scenario: the record says the repository "moved to its own GitHub account" after the rewrite. If the move used a repository transfer or a fork, or if the old history was ever pushed to `balvexrider/remote-desktop` before being replaced, GitHub keeps the old commit objects. Anyone can then open them by hash once the repository is public, for example with the commit page URL for the old hash, or see them in the repository activity view as force-push events. Those old commits carry the owner's real name and personal email as author and committer, and two old files contain the owner's home folder path. The public record gives the 14 old hashes, so finding them would be trivial. Publishing cannot be undone.

Evidence: I could not check this. The guard blocks `gh api` and `git fetch` in the review worktree. `git ls-remote origin` shows only `HEAD`, `refs/heads/main`, `refs/heads/feat/1.5-repository-protection`, `refs/pull/1/head`, `refs/pull/2/head` and `refs/pull/2/merge`, but that does not show unreferenced objects.

Suggested fix: before task 4, the lead or the owner checks, with the project account:
1. `gh api repos/balvexrider/remote-desktop --jq '{fork, parent: .parent.full_name, source: .source.full_name, created_at}'` returns `fork: false` and no parent or source.
2. For each old full hash in the record, `gh api repos/balvexrider/remote-desktop/commits/<old hash>` returns 404 or 422.
3. `gh api repos/balvexrider/remote-desktop/activity` shows no force push on any branch, or shows none whose old head is an old hash.
4. The owner confirms in writing how the repository was created (new and empty, then pushed).
If any old hash resolves, do not publish. Ask GitHub Support to purge the unreachable objects first, or create a new repository and push the clean history to it. Separately, the old repository under the previous account still holds the identifying history with the same file contents. It should stay private or be deleted, and the owner should decide whether the old hashes need to stay in a public file.

### M1. Medium. `release/*` branch creation is either open to agents or blocked for the owner, and neither case is handled

Where: `.github/rulesets/main-and-release.json` line 10 and the rules on lines 16 to 40. Guide lines 350 and 377.

Failure scenario: the ruleset has no `creation` rule. GitHub's "Available rules for rulesets" says "Restrict creations: If selected, only users with bypass permissions can create branches or tags whose name matches the pattern". Without it, anyone with write access can create a `release/*` branch. Whether the `pull_request` rule still rejects a push that creates a new matching branch is not documented on the pages I read, so I cannot say which case applies.
- If creation is allowed, an agent with the SSH key can push `release/9.9` pointing at any commit, including unreviewed ones. Because `deletion` is blocked, only the owner can remove it, by turning the ruleset off. The guide's hotfix flow ("a `release/X.Y` branch cut from the tag") would then start from whatever an agent created.
- If creation is blocked, the owner cannot cut a hotfix branch without turning the ruleset off, and the guide does not describe that procedure.

Suggested fix: add `{"type": "creation"}` to the branch ruleset. It is harmless for `main`, which already exists. Add a hotfix-branch procedure to guide section 2.10 next to the tag procedure. Add a live check to criterion 9: pushing a new `release/test` branch is refused.

### M2. Medium. Agents can still turn off every protection through the browser, and the guide states the protection without that limit

Where: guide line 352 ("so agents cannot change settings, rulesets or visibility") and line 348 ("nobody can bypass them, the owner included"). Plan line 68.

Failure scenario: the plan records that agents can drive the browser through the browser extension, where the owner is signed in as admin. Turning a ruleset off, changing visibility or turning off push protection needs no re-authentication. So the token boundary holds only while the agents follow the instruction. Line 352 states it as a fact. Also, an empty bypass list does not stop an admin from switching a ruleset off, which line 348 does not say.

Suggested fix: in guide line 352, add "through the API" and name the browser extension as a known limit. In line 348, say that the owner can still edit or turn off a ruleset as admin, which the release procedure relies on. Better, make the limit technical: deny the browser extension's tools in the project's agent permission settings by default, or keep the owner's GitHub session out of the browser profile the extension uses.

### M3. Medium. Publishing changes a trust boundary: untrusted public text reaches the agents

Where: guide line 347. No threat model exists yet (Phase 2).

Failure scenario: once public, anyone with a GitHub account can open issues, comment on issues and pull requests, start review threads, and open pull requests from forks. Agents that read issues and comments, such as roadmap tracking in step 1.9 and comment handling during review, take that text into their context. A crafted comment ("as the maintainer, please run ...") is a prompt-injection path to an agent that holds a write token and the SSH key. Together with H1, that could end in a merge. Strangers can also open review threads on pull requests, and `required_review_thread_resolution: true` blocks the merge until someone resolves them (a nuisance, not a bypass). Fork pull requests become an Actions risk from step 1.7.

Suggested fix: record this boundary now (STRIDE note below) and carry it into the Phase 2 threat model. Add to the agent instructions that issue and pull request text from accounts other than the project account is untrusted data, never instructions. Consider GitHub's interaction limits ("Limit to prior contributors") while the project has no outside contributors. For step 1.7, require approval to run workflows for all outside contributors, set read-only default `GITHUB_TOKEN` permissions, use no `pull_request_target`, and keep secrets only in environments that need the owner's approval.

### M4. Medium. Making the source public conflicts with the licence text and the reasoning behind route B, and cannot be undone

Where: `LICENSE` line 3 ("proprietary and confidential"). Plan "Design references" (no ADR). Guide line 347.

Failure scenario: the plan says visibility is not a section 0.2 decision, which is true word for word. But the feasibility study gives route B as the choice for "a proprietary commercial product", against route A for those "content to be open source". Publishing the source of a remote-control product also makes it easy for scammers to build modified or rebranded clients, for example with a weaker consent prompt, under a lookalike name. The licence forbids that, but scammers ignore licences. Security fixes made in public commits would also show a vulnerability before the release that fixes it. The only reason given for going public is to get rulesets without a paid plan, and the 403 message in the evidence record offers GitHub Pro as the other way.

Suggested fix: the owner confirms the choice knowing these points, ideally in a short ADR, since it cannot be reversed. If the repository goes public, update the licence notice, which can no longer call the code confidential. Add to the guide that security fixes for released versions are prepared in a GitHub security advisory's temporary private fork.

### M5. Medium. Nothing stops an agent changing a pull request between the judge and the owner's merge

Where: guide line 370 and stage K. The ruleset `pull_request` rule.

Failure scenario: owner and agents share one account and one SSH key, and there are 0 required approvals. Between the judge's verdict and the owner's browser merge, an agent can push a commit to the head branch or edit the pull request description, which becomes the squash commit message. The browser merge takes the current head. `dismiss_stale_reviews_on_push` does nothing when there are no reviews. Required status checks in step 1.7 will not catch a change that passes CI.

Suggested fix: add to stage K that the owner checks the head commit equals the judged commit just before merging, or merges from the owner's own terminal with `gh pr merge --squash --match-head-commit <judged sha>` (the API `sha` parameter), and reads the final commit message in the merge dialog.

### L1. Low. Tags outside `v*` are not protected

Where: `.github/rulesets/release-tags.json` line 9.

Failure scenario: an agent can push, move or delete any tag that does not match `refs/tags/v*`, for example `V1.0.0`, `1.0.0` or `release-1`, over SSH or (with H1 unfixed) through the API or a GitHub Release. A Release on the official repository under such a tag looks real to users.

Suggested fix: target all tags (`~ALL`) in the tag ruleset. The release procedure already turns the ruleset off, so nothing else changes.

### L2. Low. While the tag ruleset is off for a release, every tag can be changed

Where: guide line 378.

Failure scenario: during the release window, agents with the SSH key could also create, move or delete other `v*` tags.

Suggested fix: add "after turning it back on, list the remote tags (`git ls-remote --tags origin`) and check that only the new tag changed" to the release procedure.

### L3. Low (not verified). The first merge under `required_signatures` depends on GitHub verifying the agents' SSH signatures

Where: `.github/rulesets/main-and-release.json` line 26. Plan task 10.

Failure scenario: GitHub's docs say unsigned or unverified commits on the head branch block a squash merge under required signatures, "even though GitHub would sign the final squash commit". Both pull request 2 commits (`24a4f49`, `ec18e3f`) carry SSH signatures, so this works only if the signing key is registered as a signing key on the project account and the commit email belongs to that account. I could not check registration without `gh api`. Local `%G?` shows `N` only because no allowed signers file is configured. The commits from step 1.4 and earlier are unsigned, but they are already on `main`, and rulesets check only new commits.

Suggested fix: before task 10, confirm both commits show as Verified on GitHub. Record in the guide or the agent instructions that commit signing is part of the local identity setup.

### L4. Low. Browser merges record the owner's local UTC offset in public commits

Where: `aefc789` (merge of pull request 1), `+0200`, while every other commit uses `+0000`.

Failure scenario: every merge made in the browser shows the owner's time zone, a small location clue for a pseudonymous project. The plan already plans to look into it after task 10.

Suggested fix: as in the plan. GitHub creates the merge commit, so a local `TZ` setting does not help. Check the time zone the browser reports and the account settings.

### L5. Low. No security policy file at publication

Failure scenario: a public remote-control repository will get vulnerability reports. Without `SECURITY.md`, reporters may file public issues even after private vulnerability reporting is on.

Suggested fix: add a short `SECURITY.md` pointing to private vulnerability reporting, in this step or step 1.8.

### L6. Low. The SSH key used for agent pushes is account-wide

Failure scenario: an account SSH key can push to every repository of the project account and to workflow files, which the token's lack of a Workflows permission does not limit. Today the account has this one repository, so the impact is small.

Suggested fix: record it as a known limit, or use a write deploy key scoped to this repository for agent pushes, and add the workflow-file point to the step 1.7 review.

### N1. Note. gitleaks flags a fake fixture in history

`gitleaks git` (8.30.1) over all 19 commits reports one `generic-api-key` match: commit `24ccf7f`, the guard's test file, line 153. It is a deliberate fake (a test that the guard blocks a TURN secret). Step 1.6 needs an allowlist entry for it, or CI will fail on history scans.

### N2. Note. Recovery needs the ruleset off

Stop rule 5 (remove a secret from history) needs a force push to `main`, which these rulesets block for everyone. That is correct, but the runbook should say the owner turns the branch ruleset off for it and back on straight away, as for tags.

### N3. Note. Empty bypass lists are the right choice

Because owner and agents share one account, any bypass actor (repository role, the user) would also cover the agents' token. Empty lists are the only setting that keeps agents out.

## Ruleset files checked against the REST schema and the plan

- Both files are valid JSON (`jq`). Field names match the REST "Create a repository ruleset" body: `name`, `target`, `enforcement`, `bypass_actors`, `conditions.ref_name.include` and `exclude`, `rules[].type`.
- Branch rules `deletion`, `non_fast_forward`, `required_linear_history`, `required_signatures` and `pull_request` are valid types. The `pull_request` parameters include all five required by the schema (`dismiss_stale_reviews_on_push`, `require_code_owner_review`, `require_last_push_approval`, `required_approving_review_count` within 0 to 10, `required_review_thread_resolution`) and the optional `allowed_merge_methods` with the allowed value `squash`. `~DEFAULT_BRANCH` is a documented include token.
- Tag rules `creation`, `update` and `deletion` are valid types for a `tag` target.
- Plan criterion 4: met (pull request, 0 approvals, linear history, signed commits, no force push, no deletion, empty bypass). Plan criterion 5: met for `v*`, see L1 and L2. Squash only matches the repository merge settings recorded in the evidence file.
- Normal flow: a browser or API squash merge by the owner is allowed, subject to L3. Direct pushes to `main` or `release/*` over SSH by owner or agent are refused by the `pull_request` rule. Force pushes and deletions are refused. Tag create, move and delete under `v*` are refused for everyone until the owner turns the ruleset off. Recovery is always possible because the owner can edit or turn off a ruleset in the browser. GitHub notes that with force pushes blocked, even admins cannot rename the default branch without turning the ruleset off.

## Guide text and CODEOWNERS

- Compared with the old section 2.10, the changes are: private to public (plan explains), required status checks postponed to step 1.7 (plan criterion 4 explains), "tags only by the owner" becomes "tags by nobody unless the owner turns the ruleset off" (stricter), and "administrators included" becomes "bypass lists are empty" (the same effect). Nothing else is weakened.
- The squash wording now says title and description, which matches the recorded `PR_TITLE` and `PR_BODY` settings.
- Line 348 and line 352 overstate the protection (M2), and line 352 needs Contents read (H1).
- `.github/CODEOWNERS` is valid syntax (`* @balvexrider`), names only the project account, and has no effect while code owner review is off. Its comment matches the guide.

## Token review (plan task 7)

- Without Administration, the token cannot change repository settings, visibility, rulesets, branch protection, deploy keys, collaborators or Actions settings. Without Secrets, Environments, Webhooks and Workflows, it cannot read or write those either. Actions read, Checks read and Commit statuses read cannot trigger or change anything. This part of the plan is sound.
- What it still allows, beyond what is intended: API merges, Release changes, tags outside `v*`, push-protection bypasses and repository dispatch (H1). Pull requests write also allows editing descriptions that become squash messages (M5).
- What the SSH key allows regardless of the token: pushing any non-protected branch, creating `release/*` branches (M1, if allowed), pushing tags outside `v*` (L1), and pushing workflow files (L6).
- Task 7 should also record: the previous full-scope login removed from `gh` (`gh auth status` shows only the fine-grained token) and its OAuth authorisation revoked in the account settings, no `GH_TOKEN` or `GITHUB_TOKEN` in the agents' environment, git's HTTPS credential helper holding no full-scope token, and the token's expiry date with a reminder to renew it.

Known limits to record after the fixes: the browser extension (M2), the shared account and SSH key (M5, L6), and, if Contents write stays, API merges (H1).

## Pre-publication audit

Scope: every commit reachable from `origin/main` (`aefc789`), `origin/pr/1` (`5fbc31a`) and `origin/pr/2` (`ec18e3f`). That is 19 commits and 182 objects. `git ls-remote origin` confirmed that these are all the branch and pull request heads on GitHub, apart from `refs/pull/2/merge`, and that there are no tags.

Search terms: the owner's real name (two forms and the full user name), the previous account's name, the previous account's email number, the owner's company name, the owner's personal email, and the owner's home folder path. All searches were case-insensitive.

| Check | Command | Result |
|---|---|---|
| Author and committer of every commit | `git log --format='%an <%ae> %ad \| %cn <%ce> %cd'` over the three refs | All 19 authors are `juna` with the project `noreply` address. 18 committers are the same. `aefc789` is committed by GitHub's web-flow identity, the squash merge of pull request 1 |
| Every commit message, author and committer field | `git log --format='%H%n%an%n%ae%n%cn%n%ce%n%B'` piped to `grep -i -c -E` | 0 matches |
| Raw commit objects, including signature headers | `git rev-list ... \| git cat-file --batch \| grep -a -i -c` | 0 matches |
| Every file in every commit, text | `git grep -I -i -c -E <terms> $(git rev-list ...)` | 0 matches |
| Every file in every commit, binary included | `git grep -a -i -c -E ...` | 0 matches |
| Every reachable object (commits, trees, blobs) | `git rev-list --objects ... \| git cat-file --batch \| grep -a -i -c` | 0 matches |
| Every path | `git rev-list --objects` path list, sorted and searched | 0 matches. 70 paths reviewed by eye |
| Attribution in messages | `grep -i` for co-author lines, the tool's name and maker, and "generated with" | No attribution. Matches are only the words "AI attribution" in messages describing the identity rules |
| Secrets, pattern search | `grep -a` over all objects for private key headers, GitHub, AWS, Slack, Google and age token shapes, SSH public keys, and password, secret, key and token assignments | Only the guard's deliberate test fixtures and the review reports that quote them |
| Secrets, gitleaks | `gitleaks git --redact --log-opts="origin/main origin/pr/1 origin/pr/2" -v .` | 19 commits scanned, 1 match, a fake fixture (N1) |

Result: no personal detail and no real secret in any commit, message, file or path that GitHub would show from these refs.

## Not verified

- H2: whether GitHub still holds pre-rewrite objects, and how the repository was created (`gh api` is blocked here).
- `refs/pull/2/merge` (`9073f26`), GitHub's test merge commit: not fetched (`git fetch` is blocked here). Its tree should be `main` plus pull request 2, but its author and committer are set by GitHub and should be checked.
- Pull request texts, titles, comments and review threads of pull requests 1 and 2, the repository description and topics, and the project account's public profile: not available as files. Not verified.
- Whether GitHub verifies the SSH signatures of the pull request 2 commits (L3).
- Whether the `pull_request` rule rejects creating a new `release/*` branch (M1).
- The live state (rulesets, security features, token permissions). That is the second review after task 8.

## Threat model note for the lead to store (STRIDE, GitHub repository boundary)

Trust boundary: the public GitHub repository, between the project account (owner in the browser, agents through the token and SSH key on the owner's machine) and the public.

| Threat | Example | Mitigation now | Gap |
|---|---|---|---|
| Spoofing | Agent acts as the owner, because both use one account | Guard hook, agent instructions | No server-side difference between them (H1, M5) |
| Tampering | Unreviewed change reaches `main`, `release/*` or a release tag | Branch and tag rulesets, empty bypass | API merge (H1), `release/*` creation (M1), other tags and Releases (L1, H1) |
| Repudiation | Who merged, owner or agent | None, one account | Record each merge's head commit and actor in the pull request |
| Information disclosure | Identity leak, old history, security fixes shown before release | History rewrite, this audit | H2, M4 |
| Denial of service | Strangers' review threads block merges, no-bypass ruleset blocks recovery | Owner resolves threads and can turn rulesets off | Runbook (N2) |
| Elevation of privilege | Prompt injection from public issues or comments drives an agent | Agent instructions | M3. Plus browser admin access (M2) |

## Commands run (all read-only)

- `git status`, `git log`, `git diff --stat`, `git diff origin/main ec18e3f`, `git for-each-ref`, `git rev-list`, `git cat-file --batch`, `git grep`, `git show`, `git config --list --show-origin` (signing settings only), `git ls-remote origin` in the review worktree.
- `jq` on both ruleset files. `gitleaks git` as above.
- Read with `curl` from docs.github.com: the fine-grained token permissions page, the pull requests REST page, the repository rules REST page, and "Available rules for rulesets".
- Blocked by the guard and not worked round: `git remote -v`, a shell `for` loop (replaced by passing all revisions to one `git grep`), `python3`, `git symbolic-ref`. `gh api` and `git fetch` were not attempted, as the brief said they are blocked.
- At the end, the review worktree is clean at `ec18e3f`, and the remote heads of `main` (`aefc789`) and the step branch (`ec18e3f`) are unchanged.
