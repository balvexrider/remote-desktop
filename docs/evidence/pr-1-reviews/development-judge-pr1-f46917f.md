# Development Judge Report: pull request 1 at f46917f, project identity rules and history rewrite

## Verdict
- Result: CONDITIONAL PASS
- Score: 76/100 (appendix D: the mean of the five applicable categories, 3.8, times 20, the same method as the step 1.4 reports)
- Confidence: High for the history, identity, record and test checks, which I ran. Medium for the GitHub signature status and for whether GitHub holds any pre-rewrite objects, which the guard stopped me checking (see Unverified Claims).
- Mode: standard, appendix D rubric
- Threshold: appendix D verdict rules

## Executive Summary
I judged `git diff origin/main f46917f` (base `206557c`) against the owner's seven identity rules, and audited all 15 commits on `origin/main` and the pull request branch. The history is clean: every commit is authored and committed by `juna` with the approved `noreply` address in `+0000`, no message or pull request text carries an AI co-author line or names the AI tool or its maker, and no file or path in any commit matches any of the owner's personal details. The hash map, the timestamps and the "only two files redacted" claim all check out against the old objects, which are still in the local object store. All seven rules are captured in `CLAUDE.md`, but the no-attribution rule covers only commit messages, while squash merges turn pull request titles and descriptions into commits on `main`. Together with a guide version that was not bumped and one wrong cross-reference, that puts Documentation at 3, hence CONDITIONAL PASS.

## Score Breakdown
| Category | Weight | Score | Evidence |
|---|---:|---:|---|
| Correctness | 20 | 4 | All seven rules present at `CLAUDE.md:15-22`. History audit clean (15 commits, identity, timezone, messages, files, paths). Hash map matches old and new subjects in order, and each old tree equals its new tree except the two declared redactions. Low gaps L3, L4, L5 in the check commands. |
| Tests | N/A | N/A | No code or test changed. The guard suite still passes as regression evidence: `394/394 passed`, exit 0. |
| Security | 20 | 4 | No personal detail in any commit, message, path or the pull request text. Identity and signing set in the repository's local config only, and the global email is not the project identity. `f46917f` carries an SSH signature header. GitHub verification and absence of old objects on GitHub not verified (N1, Unverified Claims). |
| Performance | N/A | N/A | Documentation and configuration change, no budget applies. |
| Maintainability | 20 | 4 | Small, additive change. No existing rule removed or weakened (diff of `CLAUDE.md` is 13 added lines only). Guide line 362 now points to the single source of the rule instead of duplicating it. |
| Documentation | 20 | 3 | Rewrite record accurate and every claim in it confirmed. Stored report byte-identical to the scratch copy. But M1 and M2 leave the no-attribution rule incomplete for squash merges and file names, the guide version was not bumped (L1), and the step 1.4 record points "below" to a section that is above (L2). |
| Process | 20 | 4 | Pull request follows appendix C, says it maps to no numbered step and that the owner approved it, evidence attached, judge dispatched in a review worktree. Owner approvals are recorded only as statements (Unverified Claims). |

Mean of applicable categories: (4 + 4 + 4 + 3 + 4) / 5 = 3.8, times 20 = 76.

## Blocking Findings
None.

## Non-Blocking Findings

**M1 (Medium, Documentation): the no-attribution rule does not cover pull request titles and descriptions**
- Location: `CLAUDE.md:21`, and `docs/development-guide.md:368`.
- Evidence: line 21 says "Commit messages carry no AI attribution". The repository merges by squash with the pull request title and description as the commit message (dispatch brief, and `squashMergeAllowed: true` with merge and rebase disabled in `gh repo view`). The session environment that agents run in supplies a default instruction to end every pull request description with a footer naming the AI tool. Nothing in `CLAUDE.md` tells an agent that this rule overrides that default for pull requests.
- Impact: one such footer in a pull request body becomes part of a commit on `main`. Once `main` is protected with no force pushes, removing it needs another history rewrite.
- Required fix: extend line 21 to commit messages, tag messages, and pull request titles and descriptions, and state that it overrides any default attribution text the tool supplies.

**M2 (Medium, Documentation): "no mention of the AI tool" does not say that file names count**
- Location: `CLAUDE.md:21`.
- Evidence: the approved rewrite reworded the old subjects of the commits now at `34413a8` and `24ccf7f` because they named the agent instructions file and the tool behind the hooks, so the owner treats a file or folder name containing the word as a mention. The rule does not say so, and future commits that touch the agent instructions file or the hooks folder are likely to name them.
- Required fix: add that file and folder names containing the word count as a mention, and that messages refer to them by role ("the agent instructions file", "the guard hook").

**L1 (Low, Documentation): guide version not updated**
- Location: `docs/development-guide.md:4` and `:6` still read version 1.3 "approved by the owner on 11 December 2026", while section 2.10 changed at `:362`.
- Evidence: the last guide content change, `f79db94`, bumped the version (`git log -G'^Version:'` lists `f79db94` and `772bd6d`). Section 0.4 says the guide is versioned in the repository.
- Fix: bump to 1.4 with the owner's approval date.

**L2 (Low, Documentation): wrong direction in a cross-reference**
- Location: `docs/evidence/2026-12-11-step-1.4-hook-demo.md:205` says "K1 and K2 are in the known limits below".
- Evidence: the "Known limits" section is at line 168 and the K1, K2 row at line 187, both above line 205.
- Fix: change "below" to "above".

**L3 (Low, Correctness): the pre-commit check reads the config, not the identity git will use**
- Location: `CLAUDE.md:18`.
- Evidence: `git config --show-origin` does not show `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME`, `GIT_COMMITTER_EMAIL`, `git -c user.email=...` or `git commit --author`, all of which override it. The pre-push check at `:19` would still catch a wrong identity before it leaves the machine, so rule 6 holds at push time.
- Fix: also run `git var GIT_AUTHOR_IDENT` and `git var GIT_COMMITTER_IDENT`, which report the effective identity including environment overrides.

**L4 (Low, Correctness): the pre-push range fails on a branch's first push**
- Location: `CLAUDE.md:19`, `git log ... <remote>/<branch>..HEAD`.
- Evidence: every step branch is new on the remote at its first push, so `<remote>/<branch>` does not exist and the command errors instead of listing commits.
- Fix: say to use `origin/main..HEAD` when the remote branch does not exist yet.

**L5 (Low, Correctness): the exact email is described, not stated**
- Location: `CLAUDE.md:15`.
- Evidence: the rule says "the project account's private `noreply` address" without giving it, so the checks at `:18-19` can only confirm the value matches whatever the local config holds. The address is already public in every commit header.
- Fix: write the exact address, `291416253+balvexrider@users.noreply.github.com`, in the rule.

**N1 (Note, Security): pre-rewrite commits are still in the local object store**
- Evidence: `git cat-file -t` returns `commit` for the old hashes `9a9a3cd`, `640fd1a`, `9e21d10` and `e5b20cd`. They are unreachable from every ref (`git rev-list --all | wc -l` gives 15, and `git for-each-ref` lists only the five expected refs), so a normal push does not send them. They still hold the old identity and messages. The dispatch brief's statement that the old hashes no longer exist in this repository is not accurate for the local clone.
- Suggested action: with the owner's agreement, expire the reflogs and prune unreachable objects in the main checkout, and delete the rewrite working clone in the session scratch folder, before any mirror push, backup or copy of the `.git` folder.

**N2 (Note, Process): only the pull request commit is signed**
- Evidence: `f46917f` has a `gpgsig` SSH signature header. The 14 commits on `main` have none (`git cat-file -p 206557c` and `772bd6d` show no `gpgsig`). The step 1.5 signed-commit ruleset applies to new pushes, and a squash merge made by GitHub is signed by GitHub, so no action is needed for merging.

**N3 (Note, Documentation): squash message wording in the guide**
- Evidence: `docs/development-guide.md:368` says the squash commit uses the pull request title, while the owner says title and description. Not changed by this pull request. Worth aligning when step 1.5 configures the repository's squash message setting.

**N4 (Note, Process): two judged reports changed after their verdicts**
- Evidence: the redactions in `development-judge-step-1.4-9e21d10.md:79` and `security-auditor-step-1.4.md:332` change only the home folder prefix to `~/`. Diffed against the scratch copies, each file differs in exactly that one line. The owner approved this, so in my view it does not reopen those verdicts.

**N5 (Note, Documentation): old hashes in new text**
- Evidence: the new section heading at `docs/evidence/2026-12-11-step-1.4-hook-demo.md:203` uses the pre-rewrite hash `640fd1a`, written after the rewrite. The map in `docs/evidence/2026-12-11-history-rewrite.md` resolves it (`640fd1a` to `206557c`), but the step 1.4 record does not link to the map. A one-line pointer near the top of the step 1.4 record would help readers.

## Verification Performed
All commands ran in the review worktree at `f46917f` unless noted. I changed no files in any checkout.

- `git status`: clean, detached at `f46917f`. Main checkout `git status --short`: empty. `git worktree list`: main at `206557c`, builder at `f46917f`, review at `f46917f`.
- `git log --format='%h|%an|%ae|%ad|%cn|%ce|%cd|%G?|%s' --date=iso origin/main f46917f`: 15 commits, every author and committer `juna <291416253+balvexrider@users.noreply.github.com>`, every date `+0000`. `git log --all --format='%aN %cN' | sort -u`: only `juna juna`.
- `git rev-list --all | wc -l`: 15. `git for-each-ref`: `main` and `origin/main` at `206557c`, the branch and its remote at `f46917f`, no tags.
- Commit messages: `git log --format='%H%n%B' origin/main f46917f | grep -inE 'claude|anthropic|co-authored|generated with|openai|gpt|copilot|gemini'` found nothing (exit 1). The same messages searched case-insensitively for the eight personal-detail terms: 0 matches. I also read every message in full.
- File contents: `git grep -l -i -E '<the eight personal-detail terms>' $(git rev-list --all)` listed no file (exit 1). This search includes binary files. An email-address pattern across all commits found no address in any file.
- File paths: every path ever committed (51 unique) searched for the same terms: 0 matches.
- Pull request title and body (`gh pr view 1 --json title,body,...`, saved to scratch and scanned with a short `python3 -I` script run outside the worktree): no AI tool name, maker, co-author line, personal-detail term, em or en dash, semicolon or double space in 48 lines. Head `f46917f`, base `main`, draft, merge state clean, one commit authored by `juna`.
- Old history (still in the local object store): `git log --format='%h %s' 640fd1a` gives 14 subjects in the same order as the map. Two old subjects were reworded (the commits now `34413a8` and `24ccf7f`), and one old body was reworded (now `9acf788`). That makes three, as the record says. Author and committer Unix times are identical pair by pair, and only the zone changed from `+0200` to `+0000`.
- Tree comparison, `git diff --stat <old> <new>` for all 14 pairs: empty for the first 11. `73f52ab` to `6fe013d` and `9e21d10` to `b777a84` differ only in the redacted report lines, and `640fd1a` to `206557c` differs in exactly the two declared files, one line each.
- Stored report: `git show f46917f:docs/evidence/step-1.4-reviews/development-judge-step-1.4-640fd1a.md | diff - <scratch copy>`: exit 0, 11184 bytes. It reads as a complete judge report in the standard structure, and contains no personal detail (covered by the content search above). It names only scratch paths under the session temp folder.
- Prose rules: the added lines of the whole diff and the `f46917f` message, searched for em dashes, en dashes, semicolons and double spaces. The only hit is a semicolon inside a quoted tool message in a code span in the verbatim report (line 32 of that file). No American spellings found in the added lines.
- Local identity: `git config --show-origin --get user.name` and `user.email` both come from the repository's `.git/config`, as do `gpg.format ssh` and `commit.gpgsign true`. The global `user.email` does not contain the project account name.
- `git cat-file -p f46917f`: has an SSH `gpgsig` header. Local `%G?` shows `N` only because no allowed-signers file is configured.
- `gh repo view balvexrider/remote-desktop --json ...`: private, created `2026-12-11T22:37:00Z`, last push `22:59:31Z`, squash merge only, empty description and homepage.
- `python3 -B .claude/hooks/test_guard.py`: `394/394 passed`, exit 0.
- Guard blocks I hit and did not work round: `git fetch`, a `for` loop, `gh api` (signature status and old hashes on GitHub), `gh ssh-key list`, `git remote -v`, `git fsck` and `git reflog`. I replaced the loop with one command per pair. The other checks are listed below as not verified.

## Unverified Claims
- Pull request body: "GitHub reports the signature as valid". The signature header exists, but I could not query GitHub's verification (`gh api` blocked in the review worktree).
- That GitHub never received the pre-rewrite commits. The creation and push times fit a fresh repository that got only the rewritten history, but I could not ask GitHub for an old hash.
- Owner approvals "in chat" for the plan, the pseudonym, the address, the rewrite and the redactions. Taken from the dispatch brief and the pull request. They are not recorded elsewhere in the repository apart from the rewrite record's one sentence.
- That the stored `640fd1a` report is what that judge delivered. It is byte-identical to the scratch copy, but I cannot prove the scratch copy is the delivered text.
- Whether the copy of the repository under the previous account still exists with the old history. Outside this repository and not checked.

## Specification Coverage
| Requirement | Status | Evidence |
|---|---|---|
| 1. Never use the real name or personal email in commits or repository metadata | Satisfied | `CLAUDE.md:15` (commits, tags, repository metadata). History and pull request text clean. Repository description and homepage empty. |
| 2. Use only the approved pseudonym and the account's noreply address | Satisfied | `CLAUDE.md:15`. All 15 commits use `juna` and the approved address. L5: the address is not written out. |
| 3. No AI attribution, references to the AI tool or AI co-author lines in commit messages | Partial | `CLAUDE.md:21` covers commit messages. Guide `:362` aligned. History and this pull request's text clean. M1 (pull request text that becomes the squash commit) and M2 (file names) are not covered. |
| 4. Never use the previous account's username, email, credentials or identity | Satisfied | `CLAUDE.md:16`, plus "never name that account". No match for the previous account's name or email number in any file, path or message. |
| 5. Local git identity only, global config untouched | Satisfied | `CLAUDE.md:17`. Identity and signing come from the repository's `.git/config`. Global email is not the project identity. |
| 6. Verify author and committer before every commit and push | Satisfied, with gaps | `CLAUDE.md:18-19`. L3 (environment overrides at commit time) and L4 (first push of a branch). |
| 7. History must not expose the previous account or personal details before publishing | Satisfied for reachable history | `CLAUDE.md:22`. Audit of all 15 commits clean. Rewrite record accurate. N1 (local unreachable objects) and the GitHub-side check are open for the owner before publishing. |
| Guide 2.10 consistent with the new section | Satisfied | `docs/development-guide.md:362` points to `CLAUDE.md`. L1: version not bumped. |
| Hash map matches commit order and subjects | Satisfied | 14 rows match `git log --reverse origin/main` and the old objects' subjects in order. |
| Step 1.4 leftovers stored (final report, K1 and K2 limits, K3 fixes) | Satisfied | Report stored verbatim. K1 and K2 row at `hook-demo.md:187`. K3 fixed at `:199` ("393 passed", "reaches it, and 394 pass."). L2 wrong direction at `:205`. |
| New prose follows the writing rules | Satisfied | No banned punctuation or American spellings in the added prose, the commit message or the pull request text. |
| Guard self-tests still pass | Satisfied | `394/394 passed`, exit 0. |

## Recommended Next Actions
1. Builder, `CLAUDE.md:21` (M1, M2): apply the rule to commit and tag messages and to pull request titles and descriptions, state that it overrides any default attribution text the tool adds, and say that file and folder names containing the word count as a mention.
2. Builder, `docs/development-guide.md:4` and `:6` (L1): bump the guide to version 1.4 with the owner's approval date.
3. Builder, `docs/evidence/2026-12-11-step-1.4-hook-demo.md:205` (L2): "below" to "above". Optionally add the pointer to the hash map (N5).
4. Optional, same commit: L3 (`git var GIT_AUTHOR_IDENT` and `GIT_COMMITTER_IDENT` in the pre-commit check), L4 (`origin/main..HEAD` for a new branch), L5 (write out the exact address).
5. Re-run `python3 -B .claude/hooks/test_guard.py` and the history searches, update the pull request evidence and reviews table, and send the new head to the judge for confirmation. A new commit returns the step to stage G.
6. Owner, before the repository is made public: confirm on GitHub that `f46917f` shows as Verified, confirm that requests for the old hashes listed in the rewrite record return "No commit found", decide on pruning the local unreachable objects and the scratch rewrite clone (N1), and decide what happens to the repository copy under the previous account.

## Final Rationale
Every applicable appendix D category scores 3 or more, and Correctness and Security score 4. The seven rules are each present, the history and pull request text are clean on every check I could run, and the rewrite record's claims are confirmed against the old objects. No Critical or High finding is open. Documentation scores 3 because the instructions file leaves the no-attribution rule open for squash-merged pull request text and for file names (M1, M2), the guide's version no longer matches its content (L1), and one cross-reference is wrong (L2). Under appendix D that gives CONDITIONAL PASS. The condition to raise Documentation to 4 is to fix M1, M2, L1 and L2, all wording changes with no new design work, and to have the judge confirm them on the new head before the owner merges. The signature status on GitHub and the absence of old objects on GitHub are not verified, so they are listed as owner checks before publication rather than scored as failures.
