## Confirmation of J1: step 1.4 guard at e5b20cd

**Verdict: PASS.** J1 is fixed, `unwrap()` causes no regressions or over-blocks in normal work, and the new evidence rows match the code and the stored artefacts. I found nothing new that an ordinary-looking command reaches.

**Test run:** `python3 -B .claude/hooks/test_guard.py` in the review worktree printed `393/393 passed` and exited 0.

## J1
**The judge's `probe2.py` (`/private/tmp/claude-501/s/200584850351/scratchpad/judge2/probe2.py`) now denies all nine of its J1 cases:**
- In the main checkout: `time -p gh pr merge 3`, `time -p rm -rf .claude`, `env -S 'rm -rf .claude'`, `command -p gh release create v1`, `time -p git checkout -- .claude`, `time -p echo x > .env`.
- In a review worktree: `time -p git commit -m x`, `env -S 'git commit -m x'`, `command -p touch a`.
- `time -p cargo test --locked` in a review worktree is allowed, as it should be.

**My `probe9.py` (`/private/tmp/claude-501/s/200584850351/scratchpad/probe/probe9.py`) also denies:**
- `command -p git push origin main` and `command -- git push origin main`
- `exec -a x git push origin main`
- `sudo -u root ...` and `sudo -E ...`
- `env -S`, `env '-Sgit push origin main'` and `env --split-string=`
- `env -u X git push origin main`
- `nohup git push origin main`
- `time -p git push origin main` inside `if ... then ... fi`
- `time X=1 git push origin main`
- `command env A=1 git push origin main`
- `nohup nice -n 5 timeout 30 git push origin main`
- a bare `-p git push origin main` (the new rule for a command word that starts with `-`)

## Normal work: no regressions or over-blocks
**Still allowed:**
- `time cargo build --locked` and `time -p cargo build --locked`
- `env RUST_LOG=debug cargo test --locked` and `RUST_LOG=debug cargo test --locked`
- `env | grep PATH` and `env -i PATH=/usr/bin ls`
- `nohup python3 -m http.server 8000 > /dev/null 2>&1 &`
- `command -v cargo >/dev/null && echo yes` and `command -V just`
- `exec 3>&1; echo hi` and `exec ls -la`
- Shell structures: `if`/`then`/`fi`, `while read ...; do ...; done`, `for ...; do ...; done`, `case ... esac`, `! grep -q`
- `timeout 600 cargo test --locked`, `nice -n 10 cargo build --locked`, `sudo -n true`
- Lead work: step-branch pushes (also under `time`), `gh pr create`, `git commit`, `echo $((1-2))`
- In a review worktree: `time cargo test --locked` and `env RUST_LOG=x cargo test --locked`

**Denied in a review worktree, but not regressions** (both were denied the same way at b31012c, so they are Info only):
- `command -v cargo`: the guard reads it as running `cargo` with no subcommand.
- `if git diff --quiet; then echo clean; fi`: the closing words `fi`, `done` and `esac` are treated as commands, and they are not on the review read list.

**Info, not reachable by an ordinary-looking command:** a few long-option forms are still not unwrapped:
- `sudo --user root git push origin main`
- `time --output log git push origin main` (GNU `time` only)
- `env -P /usr/bin git push origin main` (BSD `env`)

Each could be closed by adding `--user`, `--group`, `--output`, `--format` and `-P` to `WRAPPER_VALUE_OPTS` (`guard.py:116-118`, and the `env` branch at `:676`).

**Info, test naming (same class as known limit L6):** the case `"command word starting with a dash"` (`time -x git push origin main`) is now denied by the push-to-`main` rule, because `-x` is skipped as an option. It never reaches the new rule at `guard.py:739`. That rule works, as the bare `-p git push origin main` probe shows, but no test exercises it.

## Evidence rows checked
- **"12 new cases failed against `9e21d10`" is correct.** I ran the e5b20cd `test_guard.py` against the 9e21d10 `guard.py` in `/private/tmp/claude-501/s/200584850351/scratchpad/verify/cfg3/` and got `381/393`. The 12 failures are 11 new deny cases plus the new allow case `time -p cargo test in review allowed`.
- **"all 393 pass"** matches my run.
- **J2 correction (53, not 52):** I did not re-count it. The judge's replay is the source.
- **Live timeout check:** this matches the artefacts in `/private/tmp/claude-501/s/200584850351/scratchpad/timeout-test/`.
  - In `block`, `settings.json` puts `"onFailure":"block"` on the hook object with `sleep 10` and a 2 s timeout. `out.txt` quotes `PreToolUse:Bash hook error: [sleep 10]: timed out; blocking because onFailure is "block"`, and there is no `ran.txt`.
  - In `control`, there is no `onFailure`, and `ran.txt` exists.
  - The Claude Code version (2.1.345) and the `fix-guard` replay of `time -p git push --dry-run origin main` are not in those artefacts, so I could not check them. They rest on the owner's run.
- **New known-limit rows** (total time of the guard's own git calls, wall-clock tests, `python3 --version` in a review worktree) and the **docstring changes** agree with the code.

## Commands run
- `git rev-parse HEAD` and `git status --short` in the review worktree (clean, at e5b20cd), and `git status --short` in the main checkout (clean).
- `git diff 9e21d10 e5b20cd` for `guard.py`, `test_guard.py` and the evidence record. I also read J1, J9 and the conditions in the judge's stored report.
- `python3 -B .claude/hooks/test_guard.py` printed `393/393 passed`.
- I ran the judge's `probe2.py` and wrote `probe9.py`.
- I ran the e5b20cd tests against the 9e21d10 guard in the scratchpad.
- I read the `timeout-test` artefacts without changing them.
- I wrote nothing in the repository and pushed nothing. Neither the guard nor the permission system blocked anything in this round.
