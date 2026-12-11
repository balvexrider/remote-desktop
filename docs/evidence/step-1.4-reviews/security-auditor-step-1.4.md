Verbatim copy of the security-auditor reports for step 1.4, with one change approved by the owner: in L6 of the first report, a quoted test password was replaced by a description, because the repository guard blocks writing it.

## Commit 74dd8a7

## Security review: step 1.4 guard at 74dd8a7

**Verdict: PASS.** No Critical or High findings. The guard does what row 1.4 and the plan ask for in their direct forms: it blocks direct and force pushes to `main`, secret files, commits, pushes and writes in review worktrees, and edits to itself. It reminds the agent to run `just check`. It fails closed on bad input and when the script is missing.

Two points the owner needs to see:
- **M6 is a stop rule 10 item.** I could not confirm that a hook timeout denies the call. I can push the guard past its 15 s timeout.
- **Until step 1.5 lands, the guard is the only thing protecting `main`.** M1 to M4 each give a working way to push to `main` or merge a PR, so 1.5 should not slip.

All six Medium findings need a fix in this step or an issue with a target step, agreed with the owner (guide 4.1). They are the same kind of gap as the judge's M1 and M2.

I was not given a builder summary. I worked only from the code, the diff, the guide, CLAUDE.md, the plan and the evidence record.

## Findings, most severe first

### M1 (Medium): heredoc handling hides commands from every check
- **Where:** `guard.py:163-173` (`strip_heredocs`), used at `:679`.
- **Problem 1, quotes and comments:** a `<<EOF` inside quotes or a comment starts a fake heredoc. Every following line up to `EOF` is then dropped unchecked, but the shell still runs those lines.
- **Problem 2, unquoted heredocs:** the body of an unquoted heredoc is dropped, but the shell runs any `$( )` or backticks inside it.
- **Commands that are allowed:**
  - `echo '<<EOF'\ngit push origin main\nEOF`
  - `true # <<EOF\ngit push --force origin feat/x\nEOF`
  - `cat > notes.txt <<EOF\n$(git push origin main)\nEOF`
  - ``cat <<EOF\n`git push --force origin feat/x`\nEOF``
- **Shell behaviour confirmed live:** a substitution in an unquoted heredoc printed `SUBSTITUTION-IN-HEREDOC-RAN`, and the line after `echo '<<EOF'` printed `LINE-AFTER-FAKE-MARKER-RAN`.
- **Suggested fix:**
  - Only recognise `<<` outside quotes and comments (tokenise first).
  - For unquoted delimiters, run `substitutions()` on the body before dropping it.
  - Add a test for each case.

### M2 (Medium): commands the guard cannot resolve are allowed
- **Where:** `guard.py:517`, `:542-544`, `:524-535`, `:497-502`, `:601-608`, `:667-670`, `WRAPPERS` at `:97`.
- **Problem:** the docstring says pushes whose target cannot be determined are denied. When the command word or the git subcommand is unknown, the guard allows it instead.
- **All of these are allowed, each one pushes to `main`:**
  - `$(which git) push origin main`
  - `P=$(echo push); git $P origin main`
  - `declare P=push; git $P origin main`
  - `for s in push; do git $s origin main; done`
  - `eval "$(printf 'git push origin main')"`
  - `source <(echo 'git push origin main')` (also with `.`)
  - `bash <(echo 'git push origin main')`
  - `bash /dev/stdin <<< 'git push origin main'`
  - `echo 'git push origin main' | xargs -I{} sh -c '{}'`
  - `python3 -c "import subprocess; subprocess.run(['git','push','origin','main'])"`
  - `python3 - <<'EOF' ... os.system(...)`
  - `awk 'BEGIN{print "git push origin main" | "sh"}'`
  - `xcrun git push origin main`, `arch -arm64 git ...`, `script -q /dev/null git ...`
  - `printf '...' > /private/tmp/p.sh && bash /private/tmp/p.sh`
- **Suggested fix:**
  - Deny when the command word, or the git or gh subcommand, still contains `$` or the substitution placeholder after expansion.
  - Treat `source` and `.` as shells.
  - Deny a shell whose script argument is `/dev/stdin`, `-`, or a substitution placeholder.
  - Deny `eval` of anything containing `$`.
  - Check `xargs` followed by a shell with `-c`.
  - Add `xcrun`, `arch` and `script` to the wrappers.
  - For inline interpreter code (`-c`, `-e`, stdin, and awk piping into `"sh"`), deny when it contains `git` with `push`, or `gh` with `merge`, `review` or `release` (best effort).
  - State in the docstring that script files are not inspected.

### M3 (Medium): `git config -f <file>` redirects pushes past the config check
- **Where:** `guard.py:417-426`. With `-f`, `--file` or `--blob` as a separate word, the file path is taken as the config key.
- **Commands that are allowed:**
  - `git config -f .git/config remote.origin.push +refs/heads/feat/x:refs/heads/main`
  - `git config --file .git/config push.default upstream`
- **Effect:** a later `git push origin feat/x`, which is allowed, then force-pushes to `main`.
- **Confirmed in a scratch repo:** after `git config -f .git/config remote.origin.push refs/heads/feat/x:refs/heads/mapped`, running `git push origin feat/x` printed `* [new branch] feat/x -> mapped`.
- **Related paths that are also allowed:**
  - Writing `.git/config` with the Write tool.
  - `git config include.path /private/tmp/evil.cfg`.
  - `GIT_DIR=<main checkout>/.git git push` (only `GIT_CONFIG*` variables are checked, at `:255`).
  - `HOME=/private/tmp/h git push`.
- **Suggested fix:**
  - Skip the value after `-f`, `--file` and `--blob` before choosing the key.
  - Deny writing `include.*` and `includeIf.*`.
  - Deny Write, Edit and redirects to `*/.git/config` and `*/.git/worktrees/*/config*`.
  - In `check_push`, deny `GIT_DIR`, `GIT_WORK_TREE`, `HOME` and `XDG_CONFIG_HOME` in the environment.
  - Before checking refspecs, read the effective `remote.<name>.push` and `push.default`.

### M4 (Medium): `gh api` merge and approve pass when options come before the endpoint
- **Where:** `guard.py:319`. The first non-option word is taken as the endpoint even when it is the value of `-f`, `-F`, `--field`, `--raw-field` or `--input`.
- **Commands that are allowed:**
  - `gh api -f merge_method=squash -X PUT repos/o/r/pulls/3/merge`
  - `gh api -F event=APPROVE repos/o/r/pulls/3/reviews`
  - `gh api --input body.json -X PUT repos/o/r/pulls/3/merge`
- **Also allowed:**
  - `gh alias set m 'pr merge'`, then `gh m 3 --squash`. `git` aliases are blocked but `gh` aliases are not.
  - `gh api graphql -f query="$(cat m.graphql)"`. Reading the query from a file is blocked, this way is not.
  - These GraphQL mutations are missing from the list at `:329`: `submitPullRequestReview`, `enqueuePullRequest`, `deleteBranchProtectionRule`, `updateBranchProtectionRule`, `deleteRepositoryRuleset`, `updateRepositoryRuleset`, `createRef`. The REST `DELETE` rule for rulesets and branch protection has no GraphQL equivalent.
- **Suggested fix:**
  - Add the field and input flags to the list of value-taking flags at `:319`. Better, choose the endpoint as the first word that is not an option and not an option's value.
  - Deny `gh alias set` and `gh alias import`, or resolve gh aliases the way git aliases are resolved.
  - Deny `gh api graphql` when the query contains a substitution placeholder.
  - Add the missing mutations to the list.

### M5 (Medium): the live guard can still be swapped or patched in the main checkout
- **Where:**
  - `GIT_REF_MOVERS` at `:398` leaves out `pull`, `cherry-pick`, `revert`, `read-tree` and `stash pop`.
  - `:438-439` skips `-`.
  - `:627-629` only checks path arguments that contain `/` or start with `.`.
  - `:649-658` finds no destination for `patch` when it reads stdin.
- **Commands that are allowed and replace the guard:**
  - `git pull origin weak`
  - `git cherry-pick <sha>`
  - `git restore --source=weak '*'`
  - `git restore --source=weak :/`
  - `git read-tree -u --reset weak`
  - `git checkout -`
  - `git apply weak.diff` (also `git am`)
  - `patch -p1 < weak.diff`
  - `ed -s .claude/hooks/guard.py <<< ...`
- **Controls:** `git merge weak` and `git checkout weak -- :/` are denied.
- **Realistic case:** the lead runs `git pull origin fix/guard-review-findings` in the main checkout and installs an unreviewed guard. The plan has the owner fast-forward `main` instead.
- **Suggested fix:**
  - Add `pull`, `cherry-pick`, `revert`, `read-tree` and `stash` to the swap check. For `pull`, compare against the fetched `FETCH_HEAD` or deny unless it is `--ff-only` from `origin main`.
  - Treat `-` as `@{-1}`.
  - In a live checkout, treat any pathspec (`*`, `:/`, `:(top)`, `.`) as covering the guard.
  - Deny `git apply`, `git am` and `patch` in a live checkout unless `--check` or `--stat` is used.
  - Add `ed` and `ex` to the writers.

### M6 (Medium, stop rule 10): fail-closed on timeout is unverified, and a regex makes the guard slow
- **Where:** `guard.py:55` (`URL_PASSWORD`) and `settings.json:11` (`"timeout": 15`).
- **Problem 1, slow regex:** `[a-z][a-z0-9+.-]*` is tried at every word boundary, so the cost is quadratic on long dotted text.
- **Measured times:**

| Input | Time |
|---|---|
| `"a."*20000` (40 KB) | 5.85 s |
| `"a."*40000` (80 KB) | 22.9 s |
| 94 KB of `v0.v1.v2...` | 10.3 s |
| 400 KB of base64 or hex | 0.05 s |
| 1 MB of source text | 0.14 s |

- **Problem 2, timeout behaviour unknown:** I could not confirm what Claude Code 2.1.345 does when a `PreToolUse` hook times out. Its strings are not conclusive. If a timeout counts as a non-blocking error, the call goes ahead. The `|| printf deny` fallback does not help, because the whole command is killed. That means the "fails closed" claim in the docstring is unproven for timeouts.
- **Practical risk:** low. It needs tens of KB of unusual text in a command or file. But it is a security property I could not confirm.
- **Suggested fix:**
  - Make `URL_PASSWORD` linear: find `://` first, then match a bounded scheme before it and the credentials after it.
  - Deny any Bash command over about 64 KB.
  - Bound the total time spent in git subprocess calls.
  - Confirm the timeout behaviour with a throwaway hook that sleeps 20 s, in a scratch project, and record the result in the evidence file.

### L1 (Low): review worktrees can still be changed in ways not covered
- **Commands that are allowed with cwd set to the review worktree:**
  - `sed -n 'w out.txt' a.rs` and `sed 's/a/b/w out.txt' a.rs`. `:373` only checks `-i`.
  - `gitleaks detect --report-path r.json`. `gitleaks` is on the read list at `:86`.
  - `cargo audit fix`. `audit` is exempt from the `--locked` rule at `:378`.
  - `git branch --set-upstream-to=origin/main`. At `:409` only the exact flag is checked, not the `=` form.
  - `git -c diff.external=/x.sh diff` and `git grep --open-files-in-pager='touch x'`. Both run commands, and `-c` is not checked in review mode.
- **Allowed from the main checkout:** `GIT_WORK_TREE=<review> git checkout -- src/a.rs` and `GIT_DIR=... GIT_WORK_TREE=<review> git commit -am x`. Review detection at `:609` ignores environment variables.
- **Mitigation already in place:** CLAUDE.md now says not every route is blocked, and the post-review `git status` check catches these.
- **Suggested fix:** handle the `w` command in sed, `--report-path`, `audit fix`, and `--set-upstream-to=`. Deny `-c` in review mode. Treat `GIT_WORK_TREE` and `GIT_DIR` like `--work-tree` and `--git-dir`.

### L2 (Low, partly unverified): the hook command and its matcher
- **Interpreter can be replaced:** `settings.json:10` runs `python3` found through `PATH`. Here that is `/usr/local/bin/python3`, a symlink to Homebrew owned by the user. Python also runs without `-I`, so `usercustomize.py` or a `.pth` file in `~/Library/Python/3.15/...` runs inside the hook. Replacing either makes the hook exit 0 with no output, which allows every call.
- **Matcher is a fixed list of tool names:** `Bash|Write|Edit|MultiEdit|NotebookEdit`. MCP tools are not covered, for example a future GitHub MCP with merge or push-files tools. Nor are other command-running tools that some Claude Code builds may have, such as `Monitor` or `PowerShell`. I could not confirm which of these exist in the owner's version.
- **Suggested fix:**
  - Use `python3 -I -B` with an absolute interpreter path.
  - Have the guard print an explicit `allow` decision, so that empty output can be treated as a failure.
  - Add `mcp__.*` and any other command-running tool to the matcher, and deny GitHub write tools.

### L3 (Low): gaps in secret files and `.gitignore`
- **Allowed:**
  - `curl --output=.env URL` and `wget --output-document=.env URL`. `:662` only matches the separate-word form.
  - Writing `.aws/credentials`: the basename `credentials` is not in the list.
  - Generic `password = "..."` content (gitleaks arrives in step 1.6).
- **`.gitignore` misses names the guard treats as secrets:** `*.p8` (App Store Connect keys), `key.properties`, `.netrc`, `.envrc`, `*.pvk`, `*.ppk`, `id_dsa*`.
- **`.gitignore` over-ignores:** `.env.*` also ignores `.env.example`, which the guard explicitly allows.
- **Suggested fix:** handle the `=` forms, add `credentials` with no extension, add the missing names to `.gitignore`, and add `!.env.example`.

### L4 (Low): skipping pre-commit and pre-push hooks is not blocked
- **Allowed:**
  - `git commit --no-verify`
  - `git -c core.hooksPath=/dev/null commit`
  - `git push --no-verify`, which `test_guard.py:134` asserts is allowed
- **Why it matters:** this does not matter yet, but from step 1.6 it skips the pre-commit gate. CLAUDE.md says agents never weaken a check or hook.
- **Suggested fix:** deny these before step 1.6 lands, and change the test at line 134.

### L5 (Low): over-blocking of normal work
- **Denied in the main checkout:** `git checkout -- .` and `git restore .`. `guard_file(".")` is true for the repository root (`:132`), even though restoring from the index cannot weaken the guard.
- **Denied in a review worktree:**
  - `gh alias list` and `gh api <GET>`.
  - `mkdir -p /tmp/x` when cwd is the review worktree.
- **Denied everywhere:** `grep -rn -- '<full PEM private key header>' .`, because the command text itself trips the secret check.
- **Pushing from a detached HEAD is denied.**
- **Normal lead work that is allowed, checked:** worktree add and remove, pushing a step branch with `-C`, `gh pr create`, commits, `git pull --ff-only origin main`, fetch, reading the guard, GET `gh api` calls from the main checkout.

### L6 (Low): test quality
`python3 -B .claude/hooks/test_guard.py` in the review worktree printed `287/287 passed` with exit code 0.

The tests check only allow or deny, never the reason, so some pass for a reason other than the one they are named after:
- `"write key.properties"` passes on its content alone. The content a literal Gradle store password is denied at any path, so the file-name rule is not isolated.
- `"git checkout old guard"` and `"git restore settings"` pass through the path rule, not the swap check. `HEAD~1` does not exist in the one-commit test `main`, so `swaps_guard` skips it.
- No tests cover M1 to M6.

Suggested fix: assert on part of the reason string, give the test repo a second commit on `main`, and add tests for every bypass above.

### Info
- **Git commands the guard runs itself:** it runs `git rev-parse` and `git diff <sha>` against the worktree in any directory the command names. That repository's `core.fsmonitor` can then run. Suggest `-c core.fsmonitor=false`. Subprocess calls use argument lists with no shell, have 3 s timeouts, and skip refs that start with `-`. I found no injection.
- **Release tags (judge's L4):** `git push origin v1.0.0` and `--tags` are still allowed. This is left to step 1.5, as the plan agreed.
- **Other `gh` commands:** `gh repo edit`, `gh repo delete`, `gh workflow run` and `gh api -X PUT .../rulesets/N` (weakening a ruleset) are allowed. Write access to `.claude/agents/*.md` is also allowed, which includes widening a reviewer's tools.
- **Live guard is the old version:** the main checkout is on `main` at 26abd60, so my session ran under the old guard. I tested 74dd8a7 by importing its `guard.py`.

## What I checked
- **Code:** all of `guard.py`, `test_guard.py`, `settings.json` and `.gitignore` at 74dd8a7, plus `git diff 9a9a3cd 74dd8a7 -- .claude .gitignore CLAUDE.md` and `git diff 26abd60 74dd8a7`.
- **Requirements:** guide section 5 (row 1.4, Testing, Security, G1), sections 2.10 and 4.1, CLAUDE.md, the plan and its follow-up, and the evidence record.
- **Fail-closed paths:** bad JSON denies, an exception inside `decide` reaches `main` and denies, and the missing-script fallback denies. A hook timeout is unverified (M6).
- **Repository and user config:** git config has no push, alias or include keys. Global `push.default` is unset. The only gh alias is `co: pr checkout`.

## Commands run
- `python3 -B .claude/hooks/test_guard.py` in the review worktree gave `287/287 passed`.
- Probe scripts imported `guard.decide()` from the review worktree:
  - `/private/tmp/claude-501/s/200584850351/scratchpad/probe/probe.py` (about 80 cases)
  - `/private/tmp/claude-501/s/200584850351/scratchpad/probe/probe3.py` (heredoc and environment cases)
  - `/private/tmp/claude-501/s/200584850351/scratchpad/probe/probe4.py` (Write tool cases)
  - `/private/tmp/claude-501/s/200584850351/scratchpad/probe/redos.py` and `redos2.py` (timing)
  - Their throwaway git repos are under `/private/tmp/claude-501/s/200584850351/scratchpad/probe/repos` and `/private/tmp/claude-501/s/200584850351/scratchpad/probe/gitt`.
- Git behaviour was checked against a local bare repo in the scratchpad, never GitHub:
  - `HEAD:refs/heads//other` is rejected by git as an invalid refspec, so it is not a bypass.
  - The push mapping set with `config -f` worked (M3).
- A harmless shell check confirmed the heredoc behaviour in M1.
- Read-only inspection: `git config --show-origin --get-regexp`, `gh alias list`, `strings` on the Claude Code binary.
- **End state:** `git status --short` is empty in the review worktree and in the main checkout, and the review worktree HEAD is still 74dd8a7. I wrote nothing in the repository and pushed nothing to any remote.

## Commit 3443f82

## Fix confirmation: step 1.4 guard at 3443f82

**Verdict: PASS.** There are no Critical or High findings. The review worktree is clean at 3443f82, the main checkout is clean, and I wrote nothing in the repository and pushed nothing.

Two things still need an owner decision before step 1.4 is closed:
- **M4 is only partly fixed.** `gh api` with an attached field value (for example `-ftag_name=v1.0.0`) still creates releases, merges and approvals. Details under N1. Fix it in this step or add it to the known-limits table.
- **The stop rule 10 item from M6 stays open.** I could not open the hooks docs page because I have no web access. What I could check supports the `onFailure` setting, but a hook timeout still has to be shown to block the call live. The evidence record already lists that check under "Still to do".

**Test run:** `python3 -B .claude/hooks/test_guard.py` in the review worktree printed `352/352 passed` and exited 0.

## 1. Status of each finding

| ID | Status at 3443f82 | Evidence |
|---|---|---|
| M1 | Correctly recorded as a known limit (issue in step 1.9). | All four heredoc probes are still allowed. That is expected. |
| M2 | Confirmed, with small gaps (N3). | Now denied: `$(which git) push`, `P=$(...)`, `declare`, the `for`-loop subcommand, `eval "$(...)"`, `source <(...)`, `. <(...)`, `bash <(...)`, `bash /dev/stdin`, `xargs -I{} sh -c '{}'`, inline `python3 -c` push, awk piping to `"sh"`, `xcrun git`, `arch -arm64 git`, `script -q /dev/null git`. Still allowed and recorded as known limits: Python reading code from a heredoc, and written script files. |
| M3 | Confirmed, with one gap (N4). | Now denied: `config -f` and `config --file` push keys, `include.path`, Write or redirect to `.git/config`, `GIT_DIR` or `HOME` with push, `git push --repo origin main`. In my own repos, an existing `remote.origin.push` now denies `git push origin feat/x`, and an upstream of `main` denies a bare `git push`. |
| M4 | **Not fully confirmed** (N1). | Every probe from my first report is now denied: field option before the endpoint, `--input` before the endpoint, `gh alias set`, GraphQL query from a substitution, `submitPullRequestReview`, `deleteBranchProtectionRule`. Attached field values still get through. |
| M5 | Confirmed, with a regression (N2). | Now denied: `git pull origin weak`, `cherry-pick`, `revert`, `read-tree`, `checkout -`, `restore --source=weak '*'` and `:/`, `git apply`, `git am`, `patch < x`, `ed` on the guard. `git stash pop` is recorded as a known limit. |
| M6 | Code part confirmed. Live timeout check still open. | The URL scan is linear: 5 MB of dotted text takes 0.76 s, and the dense `a://` worst case takes 3.0 s for 4.9 MB. A 65 KB command is denied in 0.00 s. On `onFailure`, see section 3. |
| L1 to L6 | Correctly recorded in "Known limits". The targets make sense. | L4 (`--no-verify`, `core.hooksPath`) is targeted at step 1.6, before the pre-commit hooks exist. That is the right point. My probes reproduce each limit as described. |

## 2. New findings in the 74dd8a7..3443f82 diff

### N1 (Medium): `gh api` with an attached field value is treated as a GET
- **Where:** `guard.py:367`. Only `-f`/`-F` as separate words and the `--long=` forms are detected as fields. The attached short forms `-fkey=val` and `-Fkey=val`, which pflag accepts, leave `fields` false. So the method stays GET.
- **Also:** `guard.py:381` checks for `"--input"` as an exact word only, so `--input=q.json` gets through.
- **All of these are allowed:**
  - `gh api repos/o/r/releases -ftag_name=v1.0.0` creates a release.
  - `gh api repos/o/r/git/refs -fref=refs/tags/v1.0.0 -fsha=abc` creates a release tag.
  - `gh api repos/o/r/merges -fbase=main -fhead=feat/x` merges into `main`.
  - `gh api repos/o/r/pulls/3/reviews -Fevent=APPROVE` approves a PR.
  - `gh api graphql --input=q.json` sends a mutation that is never checked.
- **Control:** `gh api repos/o/r/releases -f tag_name=v1.0.0` is denied.
- **Why it matters:** the "Known limits" section says the step 1.5 rulesets do not stop calls made with the owner's token. For release creation, the guard is the only check.
- **Suggested fix:** treat any word starting with `-f` or `-F` (other than exactly `-f` or `-F`) as an attached field. Treat `--input=` like `--input` in the GraphQL check. Add a test for each command above.

### N2 (Low, regression): eight options hide the target ref from the swap check
- **Where:** `guard.py:533`. `args[:8]` is cut before options are skipped. Eight options before the ref mean the ref is never checked. At 74dd8a7 every argument was checked.
- **Commands that are allowed:**
  - `git checkout -q -q -q -q -q -q -q -q weak`
  - `git merge --no-edit --no-ff --log --stat --verbose --quiet --progress --no-squash weak`
- **Control:** `git merge --no-ff --no-edit weak` is denied.
- **Suggested fix:** drop options first, then take the first 8 refs. Or deny when more than 8 candidate refs remain.

### N3 (Low): wrapper options that take a value
- **Where:** `guard.py:601-608`. For `xcrun` and `arch`, only the dash word is removed, and its value then becomes the command. `timeout -s` has the same problem.
- **Commands that are allowed:**
  - `xcrun --sdk macosx git push origin main`
  - `arch -arch arm64 git push origin main`
  - `timeout -s KILL 30 git push origin main`
- **Suggested fix:** skip the value after `--sdk`, `--toolchain`, `-arch`, `-s`, `--signal` and `-k`. Or deny when a word after the wrapper is `git` or `gh` and the command being checked is not.

### N4 (Low): `check_push` ignores `remote.pushDefault` and `branch.*.pushRemote`
- **Where:** `guard.py:311`. The check assumes the remote is `origin` when no remote is given.
- **Failing case:** with `remote.pushDefault=evil` and `remote.evil.push=refs/heads/feat/x:refs/heads/main` set, a bare `git push` is allowed. I reproduced this in a scratch repo.
- **How the config could get there:** `git config` writes to these keys are denied, but `~/.gitconfig` and `~/.config/git/config` can be written directly. `GIT_CONFIG_FILE` at `guard.py:458` only covers repository config.
- **Suggested fix:** work out the remote from `branch.<b>.pushRemote`, then `remote.pushDefault`, then `origin`. Or deny a bare push whenever either key is set.

### N5 (Low): `INLINE_PUSH` is quadratic
- **Where:** `guard.py:460`. The pattern `\bgh\b[\s\S]*\b(merge|...)` backtracks across the whole program.
- **Measured:** a 60 KB awk program made of `gh gh gh ...` takes 13.7 s against the 15 s timeout. Made of `git gh ...` it takes 9.1 s.
- **Effect:** if `onFailure: "block"` works, the worst case is a denied call, so this only affects availability.
- **Suggested fix:** use `[^\n]{0,500}` in place of `[\s\S]*`, or tokenise and look for the words in order.

### Info
- **Over-blocks:**
  - `awk '{print}' git-push-log.txt` is denied because `INLINE_PUSH` also scans file names.
  - `git pull --depth 1 origin main` and `git pull -X theirs origin main` are denied because `pull_is_safe` counts option values as positionals.
  - A command word built from a substitution, such as `"$(git rev-parse --show-toplevel)/scripts/x.sh"`, is denied. Each has an easy workaround.
- **Contrived gaps:**
  - `git restore --source=weak '.clau?e/'` (`covers_guard` misses a glob with a trailing slash).
  - `git cherry-pick --stdin`.
  - Changing the `origin` URL and then running `git pull origin main`.
  - The existing gh alias `co` is not resolved. It is harmless.
- **Checked and fine:**
  - `live_checkout` correctly leaves out `.worktrees/*` and `$` paths.
  - `pull_is_safe` allows only `origin main`, or a bare pull or `origin` while on `main`.
  - `covers_guard` denies `:` magic and globs that match the guard.
  - The `$` command-word rule runs after unwrapping and after expanding variables the hook knows about.
  - `--repo` handling checks every positional word as a refspec.
  - The git subprocess calls now pass `-c core.fsmonitor=false`.
- **Normal lead work is still allowed:**
  - Branch and worktree setup: `git checkout -b feat/y origin/main`, `git worktree add -b feat/1.6 .worktrees/feat-1.6 origin/main`, `git switch main`, `git reset --soft HEAD`.
  - Pulls: `git pull --rebase origin main`, and `git pull origin main` on a step branch.
  - Pushes and PRs: `git -C .worktrees/feat-1.6 push -u origin feat/1.6`, `gh pr create` with a heredoc body.
  - Running checks: `source "$HOME/.cargo/env" && cargo --version`, running the test script.

## 3. `onFailure` in `.claude/settings.json`
- **Placement:** it sits on the command hook object, next to `"type"`, `"command"` and `"timeout"`, with the value `"block"`.
- **Docs:** I could not open https://code.claude.com/docs/en/hooks because I have no web access.
- **What the installed binary says (Claude Code 2.1.345):**
  - One message describes a hook with `"command"`, `"args"` and `"onFailure"` together: `set "onFailure" to "block" so that failures still block`. That matches per-hook placement.
  - Others say `onFailure is "block", so this failure counts as a block` and `Make the hook end with exit code 0 or 2, or set "onFailure" to "continue"`.
  - There are also mentions of a hook *matcher's* `onFailure`. These appear in SDK callback and initialize messages, so they look like a separate SDK-level setting. I cannot fully rule out that a matcher-level key is also needed for settings hooks.
- **Interaction with the existing fallback:** the hook always exits 0, thanks to the `|| printf deny` fallback. So `onFailure` only changes what happens on a timeout or a crash, which is what is wanted.
- **Still to do:** run the live timeout test listed under "Still to do" (a slow throwaway hook in a scratch project) before closing the stop rule 10 item. Record the placement used and the result.

## Commands run
- `git rev-parse HEAD` and `git status --short` in the review worktree, and `git status --short` in the main checkout. All were clean, at 3443f82.
- `git diff 74dd8a7 3443f82` for `guard.py`, `test_guard.py`, `settings.json` and the evidence record.
- `python3 -B .claude/hooks/test_guard.py` printed `352/352 passed`.
- I re-ran my earlier probes against 3443f82, then added two new ones for the new code (N1 to N5, the regressions, the over-blocks and the timings). All are in `/private/tmp/claude-501/s/200584850351/scratchpad/probe/`:
  - re-runs: `probe.py`, `probe3.py`, `probe4.py`
  - new: `probe5.py` (its scratch repos are in `/private/tmp/claude-501/s/200584850351/scratchpad/probe/repos5`) and `probe6.py`
- `strings` on `~/.local/share/claude/versions/2.1.345`, filtered for `onFailure`.

## Commit 41c0dab

## Second fix confirmation: step 1.4 guard at 41c0dab

**Verdict: PASS.** No Critical, High or Medium findings are open. N1 to N5 and both over-blocks are fixed, and the new evidence rows are accurate.

The one regression is a Low (R1 below): narrowing the awk check so it no longer scans file names also let three awk forms through that 3443f82 denied. Three more Low items (R2, R3) are not regressions; I list them so you can choose to fix them or record them as known limits.

One item stays open from before. The live check that a hook timeout blocks the call, and with it the matcher-level `onFailure` question, is still listed under "Still to do". That is right, and it remains the open stop rule 10 item until it is done.

## Test run
`python3 -B .claude/hooks/test_guard.py` in the review worktree printed `369/369 passed` and exited 0.

## N1 to N5 and the over-blocks
I re-ran `probe5.py` and `probe6.py` against 41c0dab.

| Item | Status | Evidence |
|---|---|---|
| N1 | Fixed | All four attached-value `gh api` calls (release, tag ref, merges, approve) and `gh api graphql --input=q.json` are now denied. `-F=x` and `--raw-field=` are denied too. Read-only calls are still allowed: `gh api -H 'Accept: ...'`, `--paginate`, `-q`. |
| N2 | Fixed | `git checkout -q ×8 weak` and the merge with eight options are denied. Options are dropped before refs are counted, and more than 8 refs are denied. |
| N3 | Fixed | Now denied: `xcrun --sdk macosx git push origin main`, `arch -arch arm64 ...`, `timeout -s KILL 30 ...`. Also denied: `nice -n 5`, `timeout --kill-after 5 30`, `stdbuf -oL`, `caffeinate -i`, `xcrun -r` and `xcrun --log --run`. Normal use is still allowed: `timeout 600 cargo test --locked`, `xcrun simctl list devices`. |
| N4 | Fixed | A bare `git push` is denied when `remote.pushDefault=evil` maps to `main` (my scratch repo), and also in the test repos for `pushDefault` and `pushRemote`. |
| N5 | Fixed | A 60 KB `gh gh ...` awk program now takes 0.09 s, against 13.7 s before. The 64 KB awk and `python -c` inputs take 0.10 s. |
| Awk scanning file names | Fixed | `awk '{print}' git-push-log.txt` is allowed. |
| Pull option values | Fixed | `git pull --depth 1 origin main` and `git pull -X theirs origin main` are allowed. `git pull --depth origin weak` is still denied. |

## Evidence rows checked
- "17 failed against `3443f82`" is correct. I ran the 41c0dab `test_guard.py` against the 3443f82 `guard.py` in the scratchpad. It printed `352/369 passed`, and the 17 failures are exactly the new N1 to N5 and over-block cases.
- The N5 timing ("0.1 s") matches what I measured.
- The new "Contrived gaps" known-limit row and the "Still to do" note about matcher-level `onFailure` are accurate.
- One caveat: in this round I checked the local checkouts, not GitHub's remote heads. "GitHub unchanged" should rest on the lead's own check.

## New findings

### R1 (Low, regression from 3443f82): awk program from a `-v` value, from ARGV, or from gawk `--source=`
- **Where:** `guard.py:490` (`awk_program`), used at `guard.py:851-853`. Only the program word is scanned now. At 3443f82 every argument was scanned, so these were denied there.
- **Allowed at 41c0dab:**
  - `awk -v c='git push origin main' 'BEGIN{system(c)}'`
  - `awk 'BEGIN{system(ARGV[1])}' 'git push origin main'`
  - `awk --source='BEGIN{system("git push origin main")}'` (gawk only. The macOS awk has no `--source`.)
- **Still denied:** `awk -v c=sh 'BEGIN{print "git push origin main" | c}'` and `awk -e '...'`.
- **Suggested fix:** when the program contains `system(` or a `|`, scan all of awk's arguments as 3443f82 did. Otherwise scan only the program, which keeps the file-name over-block fixed. Also treat `--source=` and `--exec=` as program text.

### R2 (Low, existed before): inline interpreter code is only found after exact `-c` or `-e`
- **Where:** `guard.py:851`.
- **Allowed:**
  - `python3 -Bc "import os; os.system('git push origin main')"`
  - `python3 -c'import os;os.system("git push origin main")'`
  - `node --eval "require('child_process').execSync('git push origin main')"`
- **Note:** the M2 fix covered `python3 -c` and `node -e`, which are now denied. These clustered, attached and long forms are the gap that remains.
- **Suggested fix:** count as inline code any short-option cluster that contains `c` (for Python) or `e`/`E` (for Perl, Ruby and Node), plus `--eval` and `-p`/`--print` (Node).

### R3 (Low, contrived): `arch -e` and `arch -d` take a value but are not in the wrapper table
- **Where:** `guard.py:117`. `man arch` lists `-d envname` and `-e envname=value`.
- **Allowed:** `arch -e X=1 git push origin main` and `arch -d X git push origin main`.
- **Suggested fix:** add `-e` and `-d` to `WRAPPER_VALUE_OPTS["arch"]`.

### Info (new code checked, no action needed)
- **`push_remote`:** order is `pushRemote`, then `pushDefault`, then `origin`. It returns `origin` when the directory is given by an unset variable, which is safe because the review-worktree check runs earlier.
- **`inline_pushes`:** one linear pass over the words. It does not fire on harmless code, such as a `python3 -c` that prints JSON or the word `github`.
- **Ref list in `swaps_guard`:** `merge -m 'msg' weak`, `rebase --onto weak main` and `cherry-pick main..weak` are still denied. One new over-block, rare and easy to avoid: `git checkout main a b c d e f g h i` (nine paths without `--`) is denied by the more-than-8 rule. The same command with `--` is allowed.
- **`PULL_VALUE_OPTS`:** a value option can only swallow a word and make the pull unsafe. It cannot turn an unsafe pull into a safe one: `git pull . weak`, `git pull origin weak` and `--upload-pack ... origin weak` are all denied. `git pull -s ours origin main` is allowed, which is fine.
- **Normal lead work is still allowed:** checkout from `origin/main`, worktree add, `switch main`, `reset --soft`, `pull --rebase origin main`, step-branch pushes, `gh pr create` with a heredoc, `source "$HOME/.cargo/env"`.
- **Every remaining ALLOW from my first-round probe** is either a recorded known limit or normal work.

## Commands run
- `git rev-parse HEAD` and `git status --short` in the review worktree (clean, at 41c0dab), and `git status --short` in the main checkout (clean).
- `git diff 3443f82 41c0dab` for `guard.py`, `test_guard.py` and the evidence record.
- `python3 -B .claude/hooks/test_guard.py` printed `369/369 passed`.
- Re-ran `probe.py`, `probe5.py` and `probe6.py`, and added `probe7.py` (about 40 cases on the new code). All are in `/private/tmp/claude-501/s/200584850351/scratchpad/probe/`.
- Ran the 41c0dab tests against the 3443f82 guard in `/private/tmp/claude-501/s/200584850351/scratchpad/verify/cfg/` and got `352/369`.
- Read `xcrun --help` and `man arch`.
- I wrote nothing in the repository and pushed nothing.

## Commit b31012c

## Third fix confirmation: step 1.4 guard at b31012c

**Verdict: PASS.** R1, R2 and R3 are fixed, and the new evidence rows are accurate as far as I can check them. The new code introduces no regressions, and I found nothing new that an ordinary-looking command reaches. Nothing at Low or above is open from my reviews.

The one item still open is the live check that a hook timeout blocks the call, listed under "Still to do". It remains the open stop rule 10 item until it is done.

**Test run:** `python3 -B .claude/hooks/test_guard.py` in the review worktree printed `379/379 passed` and exited 0.

## R1 to R3 (re-ran `probe7.py` and added `probe8.py`)
- **R1 (awk), fixed.** These are all denied now:
  - `awk -v c='git push origin main' 'BEGIN{system(c)}'`
  - `awk 'BEGIN{system(ARGV[1])}' 'git push origin main'`
  - `awk --source='BEGIN{system("git push origin main")}'`
  - a `-v` value printed into `| "sh"`
  - `c | getline` where `c` comes from `-v`
- **R2 (interpreter flags), fixed.** These are all denied now:
  - `python3 -Bc ...`, `python3 -c'...'` and `python3 -I -c ...`
  - `node --eval ...`, `node -pe ...` and `node --print=...`
  - `ruby -ne ...`
  - `perl -E ...` and `perl -ne ...`
- **R3 (`arch` options), fixed.** `arch -e X=1 git push origin main` and `arch -d X git push origin main` are denied.
- **Still allowed, as recorded:** `awk -f p.awk` (a known limit). Every earlier `probe7.py` deny still holds, and so does every normal-work allow.

## Over-block check of `inline_code` and `awk_code`
**Still allowed:**
- Python:
  - `python3 tools/report.py -c config.yml` and `python3 tools/report.py -vc`
  - `python3 -m pytest -c pytest.ini -k push`, `python3 -m pytest tests/test_git.py -k push -v`
  - `python3 -m http.server 8000`, `python3 -m json.tool data.json`
  - `python3 -B .claude/hooks/test_guard.py`
  - harmless `python3 -c ...`, including one that runs `git log`
- Node:
  - `node scripts/build.js --env production` and `node scripts/build.js -e production`
  - `node --test tests/`, `node -v`
- Ruby and Perl:
  - `ruby scripts/x.rb -e staging`
  - `perl -pe 's/a/b/' README.md`
- Awk:
  - plain awk, `awk -F:`, `awk -v n=3 ...`
  - awk with `||` in the program, awk with `getline < "file"`
  - `git log | awk ...`

**Denied, but only in contrived cases:**
- `node tools/gh-release-notes.js -verbose release`: the `-verbose` script option counts as the `-e` flag, and the arguments contain `gh` and `release`.
- `perl -ne 'print' .env.example`: the existing secret-path check now also applies to `-ne`.
- `awk '$1 || $2' git-push-log.txt`: the program contains `|`, so all arguments are scanned, file names included.

I don't count any of these as a finding.

**Info, not a regression:** a versioned interpreter name such as `python3.15 -c "...git push origin main..."` is not recognised, because `INLINE_FLAGS` at `guard.py:490` matches exact names only. It behaved the same at every earlier commit. If you want to close it, match `python\d+(\.\d+)?` and `pypy3`.

## Evidence rows checked
- **"9 new cases failed against `41c0dab`" is correct.** I ran the b31012c `test_guard.py` against the 41c0dab `guard.py` in the scratchpad. It printed `370/379 passed`. The 9 failures are exactly the new R1 to R3 deny cases. The new allow case passed.
- **"379/379 passed"** matches my run.
- **R1 to R3 table:** the descriptions match the code at `guard.py:490-509` and `:117`.
- **Changed known-limits row** (awk `-f`, and the over-block on more than eight paths with no `--`): accurate.
- **Two claims I could not confirm:**
  - "A stub guard that allows everything fails 286 of the 379 checks": I did not re-run a stub guard.
  - "GitHub had only `main` at `26abd60` and the step branch at `41c0dab`": `git ls-remote` failed here because github.com could not be resolved. That claim rests on the lead's own check.

## Commands run
- `git rev-parse HEAD` and `git status --short` in the review worktree (clean, at b31012c), and in the main checkout (clean).
- `git diff 41c0dab b31012c` for `guard.py`, `test_guard.py` and the evidence record.
- `python3 -B .claude/hooks/test_guard.py` printed `379/379 passed`.
- Re-ran `probe7.py` and added `probe8.py` (about 36 cases), both in `/private/tmp/claude-501/s/200584850351/scratchpad/probe/`.
- Ran the b31012c tests against the 41c0dab guard in `/private/tmp/claude-501/s/200584850351/scratchpad/verify/cfg2/` and got `370/379`.
- I wrote nothing in the repository and pushed nothing.
