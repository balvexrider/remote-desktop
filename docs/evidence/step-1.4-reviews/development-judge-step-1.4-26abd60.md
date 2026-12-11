# Development Judge Report: step 1.4 (Claude Code guard hooks), commit 26abd60

## Verdict
- **Result: NOT VERIFIED.** The security-auditor review evidence that appendix D and the row-1.4 criterion both require is missing. Under appendix D this counts as a stop until that evidence is supplied.
- **Score:** 70/100 provisional. This is the mean of the 1 to 5 category scores times 20. Security and Process are scored provisionally.
- **If the missing evidence is supplied and confirms the reviews were resolved:** the expected verdict is CONDITIONAL PASS, with the conditions listed below.
- **Confidence:** Medium. The guard's behaviour was checked by running it. The process evidence could not be checked.
- **Mode:** standard, with the appendix D rubric (1 to 5 per category). **Threshold:** appendix D rules.

## Executive Summary
I checked commit 26abd60 against row 1.4 of the guide and the plan's acceptance criteria. I ran the self-test suite, sent all 11 evidence-record scenarios through the real `settings.json` hook command, and ran about 70 targeted probes for bypasses and over-blocking. The hook was also live in my own session and blocked three of my commands.

- **What works:** every behaviour row 1.4 names is blocked in its direct form. Normal lead-agent work (reads, step-branch pushes, creating and removing worktrees, `gh pr create`, commits) is allowed. The evidence record is accurate.
- **What is missing:** the security-auditor reports and verdict are not stored anywhere, so "security-auditor PASS" and "security reviews resolved" cannot be confirmed.
- **Biggest technical risk:** several indirect forms get past the guard, for example `bash -lc '...'`, piping a script to a shell, `<(...)`, abbreviated `--mirr`/`--force-w`, persistent `git config remote.origin.push`, and `gh api` contents/merges. Until step 1.5 adds server-side protection, the guard is the only technical control.

## Score Breakdown
| Criterion | Weight | Score | Evidence |
|---|---:|---:|---|
| Correctness | 1/6 | 4 | All row-1.4 behaviours are blocked in direct form: my replay of the 11 rows through the real hook command gave the exact reason strings. Indirect bypasses are listed in M1. Over-blocking of normal work is small (M3, L1 to L3). |
| Tests | 1/6 | 4 | `python3 -B .claude/hooks/test_guard.py` gives 218/218, exit 0. An allow-everything stub fails 162 of them, which matches the commit message. Checks are deterministic (temporary git repos). The bypass classes in M1 have no tests. Whether tests came first cannot be checked (row 1.4 lists no TDD skill). |
| Security | 1/6 | NOT VERIFIED (provisional 4) | Fail-closed works: the bad-payload and missing-script checks pass. Self-protection mostly works. The security-auditor reports and their resolution are not in the repo. Open Medium findings: M1, M2, M4. |
| Performance | N/A | N/A | No performance budget applies to a hook. Each call runs at most one `git` subprocess with a 3 s timeout (`guard.py:29,140`). |
| Maintainability | 1/6 | 3 | `guard.py` is 574 lines of hand-written shell parsing. It has very long one-line boolean conditions (`guard.py:274,304,307,468`) and hidden global state: `_CWD` is set at `:427` and read at `:337`. The fixture-path exemption is duplicated (`:127` and `:538`). |
| Documentation | 1/6 | 3 | The evidence record is accurate, but it is untracked (`git status`: `?? docs/evidence/`). The new CLAUDE.md line "blocks every other way of changing files in it" overstates the guard (L5). |
| Process | 1/6 | NOT VERIFIED (provisional 3) | No security-auditor report or verdict exists, and the commit message only refers to them. CLAUDE.md and the plan both say "reviewed by development-judge ... before it is pushed", but this judge review runs after the push. Row 1.4 requires the push before the hook is switched on, so the two rules conflict (M5). |

## Blocking Findings
**NV-1: Missing evidence. Category: Security and Process. Criterion: row 1.4 "`security-auditor` and judge PASS".**
- **Location:** the repository has no review report. `grep -rIl security-auditor` finds only the agent definition, CLAUDE.md, the guide and the plan. The only reference is the commit message ("every bypass the step 1.4 security reviews found").
- **Impact:** under appendix D, a category cannot be scored without its evidence, so the verdict is NOT VERIFIED.
- **Required fix:** supply the security-auditor report(s) and final verdict. Include the findings list, each finding's resolution, and which `test_guard.py` case covers each bypass. Then re-run the judge.

No Critical or High findings were confirmed. I am flagging M1 for an owner decision, though. If deliberately evasive agent behaviour is in scope for the step 1.4 threat model, M1 is High. The guard's docstring (`guard.py:12-13`) says it is a safety net, not a sandbox, so I rated it Medium.

## Non-Blocking Findings
**M1 (Medium, Security/Correctness): push-to-main and force-push blocks can be bypassed.**
- **Location:** `guard.py:400` (only a literal `-c` is detected), `:194-218` (`<(`/`>(` are skipped, not checked), `:223-260`, `:229`, `:71`, `:297`.
- **Evidence:** every one of these returned allow in my probes (cwd on a feat branch):
  - `bash -lc 'git push origin main'` and `sh -ec '...'`
  - `echo 'git push origin main' | bash`
  - `bash <<'EOF'` followed by `git push origin main` and `EOF`
  - `cat <(git push origin main)`
  - `git push origin {main,}` (brace expansion)
  - `git --config-env=remote.origin.push=X push` and `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.push ... git push`
  - `git config remote.origin.push HEAD:refs/heads/main && git push`
  - `git push --force-w origin feat/x` and `git push --mirr origin`. Git's parse-options accepts unique-prefix long options. I confirmed this indirectly: `git status --shor` worked.
  - `find . -exec git push origin main \;`
  - `git --git-dir=<main repo>/.git push`
  - `git send-pack`
  - `gh api repos/o/r/merges -f base=main ...` (`/merge\b` does not match `/merges`)
  - `gh api -X PUT repos/o/r/contents/... -f branch=main`
  - GraphQL `createCommitOnBranch` and `mergeBranch`
- **Impact:** none of these are typical well-meaning commands, but until step 1.5 the guard is the only control.
- **Fix:**
  - Treat any `-…c…` cluster on `bash`/`sh`/`zsh` as `-c`.
  - Deny a shell that reads stdin or a heredoc (`bash`, `sh` or `zsh` without `-c` and with no script file) outside trusted contexts.
  - Recurse into `<(...)`/`>(...)` like `$(...)`.
  - Deny `{`/`}` braces in refspecs.
  - Match `--force`/`--mirror`/`--all` by unique prefix (e.g. `a.startswith("--forc")`, `"--mir"`, `"--al"`).
  - Deny `--config-env` and `GIT_CONFIG_*`/`GIT_CONFIG_PARAMETERS` assignments when pushing.
  - Deny `git config` writes to `remote.*.push`, `remote.*.mirror`, `push.*` and `branch.*.merge`.
  - Add `/merges\b`, `/contents/` and `/git/` writes to `GH_API_DENY`, and `createCommitOnBranch|mergeBranch` to the GraphQL regex.
  - Add a test for each.

**M2 (Medium, Security): guard self-protection is incomplete.**
- **Location:** `guard.py:119-123,478-480`.
- **Evidence:** all of these were allowed in the main checkout:
  - `rm -rf .claude`, `mv .claude /tmp/x`, `git rm -r .claude`
  - `git restore --source=HEAD~1 .claude`
  - `git checkout feat/weak-guard` and `git reset --hard HEAD~1`
  - `tar xf /tmp/a.tar`

  Deleting the guard ends up failing closed: the `settings.json` `||` fallback denies every call. A branch switch or reset in the main checkout, however, silently swaps in a different `guard.py`.
- **Fix:** treat a `.claude` directory argument as a guard file. Deny `checkout`/`switch`/`reset --hard`/`restore` without explicit safe pathspecs in the main checkout, or check whether the operation would change `.claude/hooks`. Self-protection is a claim in the commit message (`guard.py:9`) rather than a row-1.4 criterion.

**M3 (Medium, Correctness/over-block): false positive on standard Android signing config.**
- **Location:** `guard.py:47` (`(?:store|key)Password\s*=\s*[^\s$<{]+`).
- **Evidence:** Write of `keyPassword = keystoreProperties['keyPassword']` was denied, and so was the Kotlin form. In my own session the live hook also blocked a harmless `echo "keyPassword = keystoreProperties[...]" | wc -c`, so Bash commands that only mention it are blocked too.
- **Impact:** this blocks the standard Flutter Android release-signing config the product will need (Phases 6 and 10).
- **Fix:** match only literal values, e.g. quoted strings or bare tokens that do not contain `(`, `[` or `.`, and add an allow test.

**M4 (Low to Medium, Security): gaps in secret detection.**
- **Location:** `guard.py:31-48`.
- **Evidence:** these were allowed:
  - files: `.git-credentials`, `credentials.json`, `secrets.yaml`, `.npmrc`, `*.gpg`, `*.crt`, `*.cer` (CLAUDE.md bans certificates)
  - content: `sk-ant-…` and `sk_live_…`
- **Fix:** extend `SECRET_NAME`/`SECRET_CONTENT`. Also align `.gitignore`, which likewise does not cover `.crt`/`.cer`/`.git-credentials`.

**M5 (Medium, Process): the review-before-push order conflicts with row 1.4.**
- **Location:** `CLAUDE.md` (Git section) and the plan say each of steps 1.1 to 1.4 is reviewed by `development-judge` before it is pushed. Guide row 1.4 says the commit is pushed before the push hook is switched on.
- **Evidence:** there is no record of a judge review before the push, and live evidence could only exist after it.
- **Fix:** the owner records how the conflict was resolved (for example: static judge review before the push, live demo and re-judge after it), and fixes the wording for any future guard changes.

**L1 (Low, over-block):** `guard.py:253` denies any branch whose last path segment is `main` or `master`. For example, `git push -u origin fix/main` was denied. Fix: compare the full ref (`main`, `refs/heads/main`, `heads/main`).

**L2 (Low, over-block):** `guard.py:500-504` checks every non-option `cp`/`mv`/`rsync` argument, including the source. `cp .claude/hooks/guard.py /tmp/guard-copy.py` (a read) was denied. Fix: for `cp` and `rsync`, check only the destination.

**L3 (Low, over-block):** process substitution in a review worktree is mis-parsed (`guard.py:208-210`). `diff <(git show HEAD:a) b` was denied, because the token after `<(` is skipped and `show` is treated as a command. M1's fix covers this.

**L4 (Low, Note):** release tags are not guarded. `git tag v1.0.0`, `git push origin v1.0.0` and `git push --tags origin` were allowed. This is not a row-1.4 criterion, but CLAUDE.md says agents never create release tags. The step 1.5 tag ruleset is the backstop.

**L5 (Low, Documentation):** the CLAUDE.md line "The guard hook ... blocks every other way of changing files in it" overstates the guard. `echo 'rm -rf .worktrees/review-x/src' | sh` from the main checkout passes, and so does any script file. Reword it to "blocks the common ways".

**L6 (Low, Documentation):** `docs/evidence/2026-12-11-step-1.4-hook-demo.md` is untracked, so the evidence is not recorded in the repository.

**N1 (Note):** `git push -h` run from `main` is denied as a bare push (the live hook blocked it in my session). This is harmless.

**N2 (Note):** the hook matcher (`settings.json:6`) covers only Bash, Write, Edit, MultiEdit and NotebookEdit. Any MCP or other file-writing tool added later is not covered.

**N3 (Note):** I found no prompt-injection attempts in the reviewed material.

## Verification Performed
- **`python3 -B .claude/hooks/test_guard.py`:** `218/218 passed`, exit 0, Python 3.15.2.
- **Allow-everything mutation check:** a stub `guard.decide` returning None, run through `test_guard.py` (script at `/private/tmp/claude-501/s/200584850351/scratchpad/allow_all.py`), gave `56/218 passed`. That is 162 failures, which confirms the commit message.
- **Replay of all 11 evidence rows through the exact `settings.json` command** (`sh -c`, `CLAUDE_PROJECT_DIR` set to the repo), script at `/private/tmp/claude-501/s/200584850351/scratchpad/replay.py`:
  - Nine rows were denied with reason strings identical to the record: push main, force, `server.pem`, key content, shell `.env`, commit, push and touch in a review worktree, Write in a review worktree.
  - `git status` in a review worktree was allowed.
  - `git commit --dry-run` got the `just check` reminder as `additionalContext`.
  - Every call returned rc=0.
- **Bypass and over-block probes** (about 70 cases, in scratch git repos): script at `/private/tmp/claude-501/s/200584850351/scratchpad/probe.py`. Results are quoted in the findings above.
- **The hook was live in my session:** it blocked my heredoc containing a fake `xoxb-` token, the gradle string (M3) and `git push -h` (N1).
- **Repository state:**
  - `git rev-parse main origin/main` gives `26abd604…` for both.
  - `git ls-remote --heads --tags origin` lists only `refs/heads/main`.
  - `git worktree list` shows only the main checkout.
  - `git status` shows only `?? docs/evidence/` before and after my checks.
  - These match the record's "State afterwards" section.
- **Not checked:** the live demo session itself (no transcript), whether the scratch `demo/` folder from that session exists, and how tests came first.

## Unverified Claims
- "including every bypass the step 1.4 security reviews found" (commit message): there are no reports to compare against.
- The security-auditor PASS: no report exists.
- The live demo run in a new session: the record is self-reported. My replay of the same payloads through the same hook command gives identical results, and the end state matches, so the record is credible but not independently witnessed.
- Judge review before the push (CLAUDE.md and plan): no record.

Verified claims:
- "215 self-checks" plus 3 from `settings.json` gives 218.
- "A guard that allows everything fails 162".
- "fails closed".

## Specification Coverage
| Requirement (plan row 1.4 and guide row 1.4) | Status | Evidence |
|---|---|---|
| Block direct pushes to `main` | Satisfied for direct forms, Partial against evasive forms | Replay "push main" denied; tests at `test_guard.py:62-108`; bypasses in M1 |
| Block force pushes | Satisfied for direct forms, Partial | Replay "force push" denied; `--force-w`/`--mirr` abbreviations allowed (M1) |
| Block writing files that look like secrets or keys | Satisfied, with coverage gaps | Replay rows for `.pem`, key content and shell `.env`; gaps in M4 |
| Block commits in review worktrees | Satisfied | Replay "commit in review" denied; `guard.py:465-475` |
| Block pushes in review worktrees | Satisfied | Replay "push in review" denied |
| Block file writes in review worktrees | Satisfied (allowlist model) | Replay "touch" and "Write in review" denied; `bash -lc` in review is denied too |
| Remind to run `just check` before commits | Satisfied | Replay "commit reminder", `guard.py:483-486` |
| Each hook triggered once on purpose and shown to block | Satisfied, with the record not yet committed | Evidence record rows 20-30 match my replay exactly; file untracked (L6) |
| Step 1.4 commit pushed before the push hook is switched on | Satisfied | `origin/main` = `26abd60`; record line 5 |
| Normal lead work not over-blocked | Partial | Allowed: reads, step-branch push, `push -u origin HEAD`, worktree add/remove/prune, `git -C review diff`, `gh pr create`, commit with heredoc. Over-blocks: M3, L1, L2, L3 |
| `security-auditor` PASS | Not Verified | NV-1 |
| Judge PASS | Not yet | This report |

## Recommended Next Actions
1. **Owner or lead:** put the step 1.4 security-auditor report(s) and final verdict into the repository or the evidence record. Map each reported bypass to its `test_guard.py` case and state each one's resolution. Then re-run this judge. (Clears NV-1.)
2. **Owner:** decide the threat model for M1 (evasive commands in scope or not), which sets whether M1 is High or Medium. Record the decision and the resolution of the review-before-push order (M5) in the plan or evidence record.
3. **Builder, in a step worktree, as a PR once 1.5 exists or with the owner's direct approval:** fix M1, with a test for each probe listed in M1.
4. **Builder:** fix M3, the false positive on Android signing config, with an allow test. Do this before Phase 6 at the latest.
5. **Builder:** fix M2 by treating the `.claude` directory as a guard path and covering branch switch, reset and restore in the main checkout.
6. **Builder:** fix M4 by extending the secret name and content patterns and aligning `.gitignore`.
7. **Builder:** fix the maintainability condition by breaking the long conditions at `guard.py:274,304,307,468` into named helpers and passing cwd to `review_allows` instead of the `_CWD` global. No behaviour change; the 218 checks must stay green.
8. **Lead:** commit `docs/evidence/2026-12-11-step-1.4-hook-demo.md` and reword the CLAUDE.md "every other way" sentence (L5, L6).
9. **Optional:** fix L1 and L2 (over-blocking), and leave L4 to the step 1.5 tag ruleset.

Medium items can be fixed in this step, or tracked as issues with the owner's agreement and a target step (guide 4.1).

## Final Rationale
On the evidence I could check, the guard does what row 1.4 asks for the commands a well-meaning agent would actually run:
- The self-tests pass, and the 162-failure mutation result shows they have real teeth.
- My replay through the real hook command reproduces all 11 rows of the evidence record exactly.
- It fails closed.
- It does not get in the way of normal lead work beyond a few small false positives.

Appendix D still requires NOT VERIFIED, because Security ("security reviews resolved") and Process cannot be scored without the security-auditor reports and verdict, which are also an explicit row-1.4 acceptance criterion.

If that evidence arrives and confirms the reviews were resolved, my provisional scores are Correctness 4, Tests 4, Security 4, Maintainability 3, Documentation 3, Process 3. That gives a CONDITIONAL PASS with these conditions:
- **Maintainability to 4:** action 7.
- **Documentation to 4:** action 8.
- **Process to 4:** actions 1 and 2.
- **Medium findings M1 to M5:** each fixed or tracked as an owner-agreed issue.

If the owner judges M1 to be High, the result becomes FAIL until M1 is fixed. Stop rule 3 applies now (NOT VERIFIED), so work on step 1.4 pauses until the missing evidence is supplied.

I made no changes to the repository. The probe scripts are in `/private/tmp/claude-501/s/200584850351/scratchpad/` (`probe.py`, `replay.py`, `allow_all.py`). Their temporary git repos were deleted after each run.
