# Development Judge Report: step 1.4 (Claude Code guard hooks), whole step at 9e21d10

## Verdict
- **Result: CONDITIONAL PASS.** Three conditions are listed below. All must be met and confirmed by the judge before the owner fast-forwards `main`.
- **Score:** 77/100. This is the mean of the six applicable appendix D scores (23/6 = 3.83) times 20, the same method as the earlier judge.
- **Confidence:** Medium. Correctness, tests and the evidence figures were checked by running them. Two things rest on documents only: the timeout behaviour of `onFailure` and the owner approvals.
- **Mode:** standard, with the appendix D rubric (1 to 5 per category). **Threshold:** appendix D rules.

## Executive Summary
I judged step 1.4 as a whole: commit 26abd60 plus the follow-up 74dd8a7 to 9e21d10. I checked it against guide row 1.4, the plan's acceptance criteria and the approved follow-up plan.

**What holds:**
- Every row-1.4 criterion is met with evidence, and the security-auditor PASS that was missing before is now stored (four rounds).
- Every earlier judge and auditor finding is either fixed with a named test or recorded as a known limit with a target.
- The suite gives 379/379.
- Each fix commit's new tests fail against the previous guard. The counts match the record except for one count that is off by one.
- The earlier maintainability condition is met.

**What is open:**
- A new Medium finding: wrapper options such as `time -p`, `command -p` and `env -S` make the guard skip every check. `env -S` gets a `git commit` through even in a review worktree.
- The live timeout check is still open. I treat it as a condition, not a blocker. Contrary to the brief, it does not need `main` to move first: a scratch project or a session started in the builder worktree loads the new `settings.json`. It should be run before the fast-forward, because it also proves the new hook configuration loads at all.

## Score Breakdown
| Category | Score (1 to 5) | Evidence |
|---|---:|---|
| Correctness | 4 | Replay through the real `settings.json` command matches the evidence rows: 9 denies, `git status` allowed in the review worktree, and the `just check` reminder as context, all rc=0. In my probes, 43 of 47 deny cases were denied. The 4 that got through are all J1. 23 of 24 normal-work cases were allowed. The one over-block is harmless (N-2). |
| Tests | 4 | 379/379, exit 0. Running each commit's tests against the previous guard gives 234/287 (53 red), 299/352 (53 red), 352/369 (17 red) and 370/379 (9 red), so the new tests were red against the guard they replaced. An allow-everything stub fails 212/287, 264/352 and 286/379, matching the record. Temporary git repos make the checks deterministic. Weak points: tests check only allow or deny (known limit L6), wall-clock limits (J6), and no test for J1. |
| Security | 4 | The auditor's PASS reports at 74dd8a7, 3443f82, 41c0dab and b31012c are stored. All Medium items are fixed with tests or are known limits the owner approved. Fail-closed works for bad payloads and a missing script. Worst-case 64 KB inputs take 0.10 to 0.70 s against the 15 s timeout. Open: J1 (Medium, new) and the live timeout check (stop rule 10). |
| Performance | N/A | No budget applies to a hook. For the record: the slowest 64 KB input took 0.70 s, and `checkout` with 8 refs took 0.03 s. |
| Maintainability | 4 | The earlier condition is met. `_CWD` is gone and `review_allows(cmd, words, cwd)` is at `guard.py:428`. The old long conditions are now named helpers: `releasing` at `:365`, `writes_files` at `:407`, `GIT_BRANCH_WRITE` and `review_git_allows` at `:463` and `:527`. Remaining weight is J9: `check_words` is about 235 lines (`:645-880`), and 28 lines are over 120 characters. |
| Documentation | 3 | The record checks out on almost every point I could verify: counts 287, 17, 9, 379, the stub figures, replay rows, remote state, stored reports and the known-limits rows against the code. Inaccuracies: J2 (52 should be 53), J3 (the docstring states the timeout behaviour as fact), J4 (the "Still to do" order rests on a wrong premise) and J5 (the docstring's list is out of date). |
| Process | 4 | The follow-up plan was approved by the owner (`docs/plans/...:24-36`). Tests came first, which the replay confirms. Review order was independent, with judge, then auditor, then three confirmations. Reports are stored. M5 is reconciled in the plan. All checkouts are clean, the remote has `main` at 26abd60 and the branch at 9e21d10, and there are no tags. The process notes are disclosed and do not lower the score (J7, N-1). |

## Blocking Findings
None at Critical or High.

## Non-Blocking Findings

**J1 (Medium, Security/Correctness): after a wrapper's own options, the guard checks the wrong word or nothing at all.**
- **Location:** `guard.py:656-690`, then `:702-703` and `:705`.
  - `WRAPPERS` entries (`time`, `command`, `exec`, `sudo` and others) drop only the wrapper word. A following option such as `-p` then becomes `cmd`, and no rule matches it.
  - For `env`, `-S` takes the next word as its value and drops it (`:670`), so `words` ends up empty and `:702` returns with no checks.
- **Allowed in my probes** (`probe.py`, `probe2.py`):
  - Main checkout: `time -p git push origin main`, `command -p git push origin main`, `env -S 'git push origin main'`, `sudo -u x git push origin main`, `time -p gh pr merge 3`, `command -p gh release create v1`, `time -p rm -rf .claude` and `env -S 'rm -rf .claude'`.
  - Review worktree: `env -S 'git commit -m x'`.
- **Over-block from the same cause:** `time -p cargo test --locked` in a review worktree is denied. The live guard also blocked my own `/usr/bin/time -p python3 ...`.
- **Impact:** limited, given the good-faith threat model and the step 1.5 rulesets. But it is a structural fail-open path, not one missing form. It reaches every check, including the review-worktree allowlist, through standard POSIX options. The auditor's N3 fix covered only the six wrappers listed in `WRAPPER_VALUE_OPTS`.
- **Fix:**
  - In the unwrap loop, skip every leading option word of any wrapper.
  - Treat the value of `env -S` or `--split-string` as a nested command passed to `check_command`.
  - Deny when the resolved command word starts with `-`, or when a wrapper leaves no command.
  - Tests first, covering each form above. The auditor then confirms.

**J2 (Low, Documentation):** the record (`docs/evidence/2026-12-11-step-1.4-hook-demo.md:100`) and the 3443f82 commit message say "52 failed against 74dd8a7". Running the 3443f82 tests against the 74dd8a7 guard gives 299/352, which is 53 failures (the list is the M2 to M6 cases). With 74dd8a7's own `settings.json`, the `onFailure` case would add a 54th. Correct the record.

**J3 (Low to Medium, Documentation/Security):** `guard.py:15-18` states that `onFailure: "block"` blocks a timed-out call, as settled fact. The record (`:186-188`) and every auditor report say this is not yet confirmed live. Also, the auditor's M6 advice to bound total git subprocess time was neither adopted nor listed as a known limit. `swaps_guard` can make up to about 16 calls with a 3 s timeout each (`:603-617`), so a hung git relies on `onFailure`.

**J4 (Low, Documentation):** "Still to do" (`:188`) orders the timeout check after the owner moves `main`, and the brief gives the reason as "the hook loads from the main checkout". That premise does not hold for the test the record itself describes, "a slow throwaway hook in a scratch project", which does not depend on this repository's `main`. A session started in `.worktrees/fix-guard` should also load the new `settings.json` from its own project directory. That second point is my inference, not tested.

**J5 (Low, Documentation):** the docstring at `guard.py:10-11` lists "checkout, switch, reset, merge or rebase". The guard now also covers `pull`, `cherry-pick`, `revert`, `read-tree`, `apply`, `am` and `patch` (`:469`, `:826`, `:870`).

**J6 (Low, Tests):** `fast(..., limit=2.0)` uses wall-clock time (`test_guard.py:84-87`, `:472-473`, `:495`). The margin today is about 20 times, but section 2.7 asks for deterministic tests. Consider a larger limit, or counting work instead of time.

**J7 (Low, Process):** the earlier judge worked round a live guard block outside the repository, using a placeholder and a `python3` rewrite. The record (`:163-166`) and the 9e21d10 message disclose it. The file was outside the repository, the line was not a secret, and the repository was not affected. It is still a reviewer deliberately working round a hook, which CLAUDE.md's spirit forbids. The lead's briefs now say "do not work round it", as mine did. I hit three live blocks in this review and did not work round any of them.

**J8 (Low, Process/Documentation):** known-limit targets read "Issue in step 1.9" (record `:174-184`). That names where the issue will be opened, not the step that fixes it. Guide 4.1 asks for a target step. When the issues are created in 1.9, the owner should give each Medium-derived limit (heredocs, stdin scripts, `stash pop`) a fix step.

**J9 (Low, Maintainability):** `check_words` (`guard.py:645-880`) handles about a dozen concerns. The git branch (`:762-839`) is inline, while gh and push have their own functions. Long conditions remain at `:700`, `:748`, `:751`, `:829-831` and `:862`. Suggest extracting `unwrap()` as part of the J1 fix, and `check_git()`, with no behaviour change.

**N-1 (Note, Process):** the stored auditor report carries an owner-approved redaction, disclosed in its header (`security-auditor-step-1.4.md:1`). It left one garbled sentence at `:192` ("The content a literal Gradle store password is denied at any path"). This does not affect the Process score.

**N-2 (Note, over-block):** `python3 --version` in a review worktree is denied (`guard.py:455-457`). The live guard blocked my own call.

**N-3 (Note):** the installed Claude Code is now 2.1.346, while the auditor saw 2.1.345. The live check should record the version it runs on.

**N-4 (Note):** I found no prompt-injection attempts in the reviewed material.

## Verification Performed
All commands were run in `~/Projects/remote-desktop/.worktrees/review-guard-fix` (detached at 9e21d10) or in `/private/tmp/claude-501/s/200584850351/scratchpad/judge2/`.

**Test suite:** `python3 -B .claude/hooks/test_guard.py` printed `379/379 passed`, exit 0.

**Red-first replay.** Each commit's `test_guard.py` was run against the previous commit's `guard.py`, in scratch directories `a` to `d`:
| Tests from | Guard from | Result | Failures | Record says |
|---|---|---|---:|---:|
| 74dd8a7 | 26abd60 | 234/287 | 53 | 53 |
| 3443f82 | 74dd8a7 | 299/352 | 53 | 52 (J2) |
| 41c0dab | 3443f82 | 352/369 | 17 | 17 |
| b31012c | 41c0dab | 370/379 | 9 | 9 |

**Mutation.** An allow-everything stub that keeps the fail-closed `main()` gave 75/287, 88/352 and 93/379. That is 212, 264 and 286 failures, all matching the record.

**Replay through the real hook command.** `replay.py` ran the exact `settings.json` command with `CLAUDE_PROJECT_DIR` set to the review worktree. The 9 deny rows (push main, force, `server.pem`, shell `.env`, commit, push and touch in a review worktree, Write in a review worktree) were denied with the recorded reasons. `git status` was allowed. The commit reminder came back as `additionalContext`. Every call returned rc=0.

**Probes** (`probe.py` and `probe2.py`), each in throwaway git repos it deleted afterwards:
- 47 deny cases covering refspec forms, quoting, wrappers, `gh api` method and field placement, user-level `~/.claude/settings*.json`, guard swaps with `.`, `-s` and globs, `cp -r`, `rsync`, `chmod`, `truncate`, `perl -pi`, `ln`, and review-worktree writes. Only the 4 J1 forms were allowed.
- 24 normal-work cases: worktree add and remove, step push with `-C`, fetch, `pull --ff-only`, `gh pr create`, a commit with a heredoc, review-worktree `cargo test`, the test script, `git diff` and `git show` to `/tmp`, and Android signing config. Only `python3 --version` in a review worktree was denied.
- Timings: 64 KB of dotted text 0.11 s, `gh` words 0.10 s, `://` repeated 0.23 s, many substitutions 0.70 s, `checkout` with 8 refs 0.03 s.

**Code read:** all of `guard.py`, `test_guard.py` and `settings.json`, plus the diff against 26abd60 for `CLAUDE.md` and `.gitignore`. The guide's changes in the range come from step 1.3 (e4bfce3).

**Repository state:**
- `git status --short` was empty in the review worktree, the builder worktree `.worktrees/fix-guard` (9e21d10) and the main checkout (`main` at 26abd60).
- `git worktree list` shows the three checkouts.
- `git ls-remote --heads --tags origin` lists `main` at 26abd60, `fix/guard-review-findings` at 9e21d10, and no tags.

**Live guard blocks in my session (old guard, 26abd60).** I did not work round any of them:
1. `python3 --version` in the review worktree (N-2). I split the command.
2. `cd $d` to a variable the guard cannot resolve. I switched to literal paths, as the guard's message advises.
3. `/usr/bin/time -p python3 ...`. I dropped the timing, so the "about 3 seconds" figure is not verified.

**Binary check:** `strings` on the Claude Code binary did not settle where `onFailure` belongs.

**Housekeeping:** `/private/tmp/claude-501/s/200584850351/scratchpad/judge2/xrun.py` was already there before I started, and I did not create it. I wrote nothing in the repository and pushed nothing.

## Unverified Claims
- **The timeout claim.** "`onFailure: "block"` blocks the call when the hook times out" (`guard.py:16-18`, the 3443f82 message, the record) has not been observed live. The hooks docs are cited, but neither the auditor nor I could open them.
- **"Tests were written first".** The order of writing cannot be observed. The red-first replay above is strong indirect evidence.
- **"Verbatim" reports.** There are no originals to compare the stored reports against.
- **Owner approvals.** The approvals of the known limits, the timeout handling and the redaction are recorded by the lead, with no record in the owner's own words.
- **"Suite runs in about 3 s instead of 46".** Not timed, because the live guard blocked my timing command.
- **"The judge's probe script denies every M1 bypass".** I did not re-run that script. The M1 cases in `test_guard.py:332-364` pass, which covers the claim.

## Specification Coverage
| Requirement (guide row 1.4, plan row 1.4, follow-up plan) | Status | Evidence |
|---|---|---|
| Block direct pushes to `main` | Satisfied (J1 gap) | Replay row, `test_guard.py:115-160` and `:332-364`, my probes |
| Block force pushes | Satisfied (J1 gap) | Replay row, tests `:133-141` and `:351-354`, `long_option` at `guard.py:279` |
| Block writing secret-looking files and keys | Satisfied, with known limits | Replay rows, tests `:185-224` and `:390-398`, `.gitignore` additions |
| Block commits, pushes and file writes in review worktrees | Satisfied, except J1's `env -S` | Replay rows, tests `:226-309` |
| Remind to run `just check` before commits | Satisfied | Replay row (context), test `:512` |
| Each hook triggered once on purpose and shown to block | Satisfied for 26abd60, replayed for 9e21d10 | Record `:16-30`, my replay |
| `security-auditor` PASS | Satisfied | `security-auditor-step-1.4.md`: four PASS verdicts |
| Judge PASS | Conditional | This report |
| Follow-up 1: tests first for M1 to M4, L1 to L3, L5, L6 and maintainability | Satisfied | Red-first replay, tests `:330-405`, `_CWD` removed |
| Follow-up 2: fresh auditor review stored, then judge | Satisfied | Stored reports, this review |
| Follow-up 3: lead pushes, owner fast-forwards | Pending, correctly | Remote `main` at 26abd60, branch at 9e21d10 |
| Earlier judge M1 to M5, L1 to L6 resolved | Satisfied | Fixed with tests, or recorded (M5 in the plan, L4 to step 1.5) |
| Auditor M1 to M6, L1 to L6, N1 to N5, R1 to R3 resolved | Satisfied, except M6 live part | Tests `:406-510`, known-limits table `:172-184` |
| Live timeout check | Not Verified | Record `:186-188` |

## Recommended Next Actions
Conditions, in order, all before the owner fast-forwards `main`:
1. **C1 (Documentation 3 to 4, and the stop rule 10 item).**
   - **Owner or lead, new Claude Code session, no repository change:** run the timeout check in a scratch project whose `settings.json` uses this exact hook shape (`type`, `command`, `timeout`, `onFailure: "block"` on the hook object), with a hook that sleeps past its timeout. Record the Claude Code version (now 2.1.346) and the result.
   - **Recommended in the same session:** start a session in `.worktrees/fix-guard` and show that `git push --dry-run origin main` is denied, which proves the new `settings.json` still loads the hook.
   - **If a timeout does not block:** correct `guard.py:15-18`, add a known limit with an owner-agreed target step, and tell the owner. The measured worst case is 0.7 s, so this is not a blocker for the step.
2. **C2 (Documentation 3 to 4).** Builder fixes:
   - J2: 52 should be 53.
   - J4: the "Still to do" order.
   - J5: the docstring's command list.
   - Record the C1 result in the evidence record.
3. **C3 (J1 Medium, guide 4.1).** Either fix J1 in this step, tests first with the forms listed under J1, extracting `unwrap()` while there (J9), and have `security-auditor` confirm. Or record it as a known limit with the owner's agreement and a target step.
4. **Re-judge.** Conditions 2 and 3 make a new commit, so the step returns to stage G. The judge then confirms the conditions.
5. **After the fast-forward, not a condition:** in a new session from the main checkout, confirm that one deny (`git push --dry-run origin main`) comes from the 9e21d10 guard.
6. **Optional:** J6, J8 (fix steps for the known-limit issues in 1.9), N-1, N-2.

## Final Rationale
Every applicable category scores 3 or more, and Correctness and Security score 4. No Critical or High finding is open. Under appendix D that gives a CONDITIONAL PASS, with conditions on the one category at 3 (Documentation).

- **Correctness and Security sit at 4, not 5,** because of J1. It is a real fail-open path in the parser, but under the owner's good-faith threat model, with step 1.5 rulesets coming, its impact is limited. It is the same class as the auditor's Low N3, so Medium rather than High.
- **The timeout check is a condition, not a blocker.** It is not a row-1.4 criterion. Measured inputs stay far below the timeout. The added key can only improve on 26abd60's behaviour, provided the configuration still loads. And the check can run now, without moving `main`. It must still come before the fast-forward, because it is the only evidence that the new `settings.json` shape is accepted.
- **The process notes do not lower Process.** The workaround happened outside the repository, was disclosed and had no repository effect. The redaction was approved and disclosed.
- **The earlier maintainability condition is met.** The file's growth comes from coverage, so Maintainability stays at 4 with J9 as advice.

Stop rule 3 does not apply. Merge needs C1 to C3 met and confirmed by the judge.

Scratch scripts, kept for re-checking:
- `/private/tmp/claude-501/s/200584850351/scratchpad/judge2/probe.py`
- `/private/tmp/claude-501/s/200584850351/scratchpad/judge2/probe2.py`
- `/private/tmp/claude-501/s/200584850351/scratchpad/judge2/replay.py`
- `/private/tmp/claude-501/s/200584850351/scratchpad/judge2/stub.py`
- version-pair directories `a` to `g` in the same folder
