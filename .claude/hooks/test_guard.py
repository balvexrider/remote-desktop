#!/usr/bin/env python3
"""Self-checks for guard.py. Run: python3 .claude/hooks/test_guard.py

Secret-looking literals are built by concatenation so this file never contains one.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import guard  # noqa: E402

TMP = tempfile.mkdtemp()
os.environ["TEST_PROJECT"] = os.path.join(TMP, "on-feat")


def repo(name, branch):
    d = os.path.join(TMP, name)
    subprocess.run(["git", "init", "-q", "-b", branch, d], check=True)
    return d


ON_MAIN = repo("on-main", "main")
ON_FEAT = repo("on-feat", "feat/1.6-tooling")
ROOT = repo("root", "main")
REVIEW = os.path.join(ROOT, ".worktrees", "review-1.6")
STEP = os.path.join(ROOT, ".worktrees", "feat-1.6")
os.makedirs(REVIEW)
os.makedirs(STEP)


def commit_guard(text, branch=None):
    """Commit .claude/hooks/guard.py with `text` in ROOT, on `branch` if given, then return to main."""
    g = ["git", "-C", ROOT, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    if branch:
        subprocess.run(g + ["checkout", "-q", "-b", branch], check=True)
    os.makedirs(os.path.join(ROOT, ".claude", "hooks"), exist_ok=True)
    with open(os.path.join(ROOT, ".claude", "hooks", "guard.py"), "w") as f:
        f.write(text)
    subprocess.run(g + ["add", ".claude"], check=True)
    subprocess.run(g + ["commit", "-q", "--allow-empty", "-m", branch or "main"], check=True)
    sha = subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    if branch:
        subprocess.run(g + ["checkout", "-q", "main"], check=True)
    return sha


commit_guard("strong = True\n")
commit_guard("strong = False\n", "weak")
commit_guard("strong = True\n", "same")
UPSTREAM = commit_guard("strong = True  # newer, merged by the owner\n", "upstream")
subprocess.run(["git", "-C", ROOT, "update-ref", "refs/remotes/origin/main", UPSTREAM], check=True)

PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"
PGP = "-----BEGIN " + "PGP PRIVATE KEY BLOCK-----"


def bash(cmd, cwd=ON_FEAT):
    return guard.decide({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": cwd})


def write(path, content="x", tool="Write", cwd=ON_FEAT):
    if tool == "MultiEdit":
        ti = {"file_path": path, "edits": [{"old_string": "a", "new_string": content}]}
    elif tool == "NotebookEdit":
        ti = {"notebook_path": path, "new_source": content}
    else:
        ti = {"file_path": path, ("content" if tool == "Write" else "new_string"): content}
    return guard.decide({"tool_name": tool, "tool_input": ti, "cwd": cwd})


def denied(r):
    return bool(r) and r.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


D, A = denied, (lambda r: not denied(r))

cases = [
    # 1. pushes to protected branches, force pushes, unknown targets
    ("push main explicit", D(bash("git push origin main"))),
    ("push master explicit", D(bash("git push origin master"))),
    ("push refspec to main", D(bash("git push origin feat/x:main"))),
    ("push refs/heads/main", D(bash("git push origin HEAD:refs/heads/main"))),
    ("push heads/main", D(bash("git push origin feat:heads/main"))),
    ("push HEAD while on main", D(bash("git push origin HEAD", cwd=ON_MAIN))),
    ("push @ while on main", D(bash("git push origin @", cwd=ON_MAIN))),
    ("bare push while on main", D(bash("git push", cwd=ON_MAIN))),
    ("push -u while on main", D(bash("git push -u origin", cwd=ON_MAIN))),
    ("push after cd into main repo", D(bash(f"cd {ON_MAIN} && git push"))),
    ("git -C main repo push", D(bash(f"git -C {ON_MAIN} push"))),
    ("dry-run to main still blocked", D(bash("git push --dry-run origin main"))),
    ("delete main colon", D(bash("git push origin :main"))),
    ("delete main flag", D(bash("git push origin --delete main"))),
    ("matching refspec", D(bash("git push origin :"))),
    ("glob refspec", D(bash("git push origin 'refs/heads/*:refs/heads/*'"))),
    ("variable refspec", D(bash("BR=main; git push origin $BR"))),
    ("unresolved variable refspec", D(bash("git push origin $BRANCH"))),
    ("force long", D(bash("git push --force origin feat/x"))),
    ("force short", D(bash("git push -f origin feat/x"))),
    ("force clustered", D(bash("git push -uf origin feat/x"))),
    ("force with lease", D(bash("git push --force-with-lease origin feat/x"))),
    ("force if includes", D(bash("git push --force-if-includes origin feat/x"))),
    ("force plus refspec", D(bash("git push origin +feat/x"))),
    ("force plus HEAD", D(bash("git push origin +HEAD:feat/x"))),
    ("push --all", D(bash("git push --all origin"))),
    ("push --mirror", D(bash("git push --mirror origin"))),
    ("push in chain", D(bash("git add -A && git commit -m x && git push origin main"))),
    ("push on new line", D(bash("git status\ngit push origin main"))),
    ("subshell", D(bash("(git push origin main)"))),
    ("brace group", D(bash("{ git push origin main; }"))),
    ("if then", D(bash("if true; then git push origin main; fi"))),
    ("background", D(bash("sleep 1 & git push origin main"))),
    ("bash -c", D(bash("bash -c 'git push origin main'"))),
    ("sh -c nested", D(bash("sh -c \"bash -c 'git push origin main'\""))),
    ("eval", D(bash("eval git push origin main"))),
    ("env wrapper", D(bash("env GIT_TRACE=1 git push origin main"))),
    ("command wrapper", D(bash("command git push origin main"))),
    ("timeout wrapper", D(bash("timeout 30 git push origin main"))),
    ("xargs", D(bash("echo main | xargs git push origin"))),
    ("command substitution", D(bash("echo $(git push origin main)"))),
    ("substitution in quotes", D(bash("echo \"$(git push origin main)\""))),
    ("backticks", D(bash("echo `git push origin main`"))),
    ("-c alias", D(bash("git -c alias.p=push p origin main"))),
    ("-c remote push", D(bash("git -c remote.origin.push=HEAD:main push"))),
    ("-c remote push with remote", D(bash("git -c remote.origin.push=HEAD:main push origin"))),
    ("set alias", D(bash("git config alias.p push"))),
    ("step branch push allowed", A(bash("git push -u origin feat/1.6-tooling"))),
    ("bare push on step branch allowed", A(bash("git push"))),
    ("push --no-verify allowed", A(bash("git push --no-verify origin feat/x"))),
    ("push -o allowed", A(bash("git push -o ci.skip origin feat/x"))),
    ("push --repo= allowed", A(bash("git push --repo=origin feat/x"))),
    ("non-git main mention allowed", A(bash("grep -n main README.md"))),
    ("commit message mentioning push allowed", A(bash("git commit -m 'docs: a; git push origin main'"))),
    ("heredoc commit evidence allowed", A(bash("git commit -m \"$(cat <<'EOF'\nchore: x\n\ngit push origin main is now blocked\nEOF\n)\""))),
    ("heredoc pr body allowed", A(bash("gh pr create --draft --body \"$(cat <<'EOF'\nEvidence:\ngit push --force origin feat/x was denied\nEOF\n)\""))),
    # 2. gh merge, approve, release, ref moves
    ("gh pr merge", D(bash("gh pr merge 3 --squash"))),
    ("gh pr review approve", D(bash("gh pr review 3 --approve"))),
    ("gh release create", D(bash("gh release create v1.0.0"))),
    ("gh api merge", D(bash("gh api -X PUT repos/o/r/pulls/3/merge"))),
    ("gh api move main ref", D(bash("gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc -F force=true"))),
    ("gh api fields imply POST", D(bash("gh api repos/o/r/pulls/3/reviews -f event=APPROVE"))),
    ("gh api delete ruleset", D(bash("gh api -X DELETE repos/o/r/rulesets/5"))),
    ("gh graphql merge", D(bash("gh api graphql -f query='mutation { mergePullRequest(input:{}) { clientMutationId } }'"))),
    ("gh pr create allowed", A(bash("gh pr create --draft --title x --body y"))),
    ("gh pr ready allowed", A(bash("gh pr ready 3"))),
    ("gh api read allowed", A(bash("gh api repos/o/r/pulls/3"))),
    ("gh api create ruleset allowed", A(bash("gh api -X POST repos/o/r/rulesets --input rules.json"))),
    # 3. secrets
    ("write .env", D(write("/r/.env"))),
    ("write .env.production", D(write("/r/.env.production"))),
    ("write .envrc", D(write("/r/.envrc", "export X=1"))),
    ("write .netrc", D(write("/r/.netrc"))),
    ("write pem", D(write("/r/certs/server.pem"))),
    ("write PEM upper case", D(write("/r/server.PEM"))),
    ("write key", D(write("/r/signing.key"))),
    ("write p12", D(write("/r/dev.p12"))),
    ("write pvk", D(write("/r/codesign.pvk"))),
    ("write ppk", D(write("/r/a.ppk"))),
    ("write id_ed25519", D(write("/r/id_ed25519"))),
    ("write keystore", D(write("/r/release.keystore"))),
    ("write key.properties", D(write("/r/android/key.properties", "storePassword=hunter2"))),
    ("private key content", D(write("/r/notes.txt", PEM + "\nabc"))),
    ("pgp private key content", D(write("/r/priv.asc", PGP))),
    ("doc quoting a key header is denied on purpose", D(write("/r/docs/x.md", "Keys look like " + PEM))),
    ("github token", D(write("/r/a.yml", "token: ghp_" + "a" * 36))),
    ("github fine-grained token", D(write("/r/a.yml", "t: github_pat_" + "A" * 82))),
    ("aws key", D(write("/r/a.yml", "id: AKIA" + "A" * 16))),
    ("google api key", D(write("/r/a.json", "AIza" + "A" * 35))),
    ("age key", D(write("/r/k.txt", "AGE-SECRET-KEY-1" + "Q" * 58))),
    ("turn secret", D(write("/r/turnserver.conf", "static-auth-" + "secret=abcdef0123456789"))),
    ("database url password", D(write("/r/a.toml", "url = \"postgres://app:S3cretPw@db:5432/x\""))),
    ("gradle store password", D(write("/r/build.gradle", "store" + "Password = hunter2"))),
    ("MultiEdit secret", D(write("/r/a.rs", "ghp_" + "a" * 36, tool="MultiEdit"))),
    ("NotebookEdit secret", D(write("/r/n.ipynb", "AKIA" + "A" * 16, tool="NotebookEdit"))),
    ("database url placeholder allowed", A(write("/r/docs/db.md", "postgres://user:password@localhost/db"))),
    ("database url variable allowed", A(write("/r/a.toml", "url = \"postgres://app:${DB_PASSWORD}@db/x\""))),
    (".env.example allowed", A(write("/r/.env.example"))),
    ("public key file allowed", A(write("/r/id_ed25519.pub", "ssh-ed25519 AAAA"))),
    ("public key header allowed", A(write("/r/a.txt", "-----BEGIN PUBLIC KEY-----"))),
    ("test fixture key allowed", A(write("/r/core/crypto/tests/fixtures/test.pem", PEM))),
    ("normal file allowed", A(write("/r/src/main.rs", "fn main() {}"))),
    ("redirect to key file", D(bash("echo x > server.key"))),
    ("redirect quoted .env", D(bash("echo x > '.env'"))),
    ("redirect clobber .env", D(bash("echo x >| .env"))),
    ("tee to .env", D(bash("echo x | tee .env"))),
    ("cp to .env", D(bash("cp a .env"))),
    ("key content in command", D(bash("echo '" + PEM + "' > notes.txt"))),
    ("python writes .env", D(bash("python3 -c \"open('.env','w').write('x')\""))),
    # 4. review worktrees
    ("commit in review", D(bash("git commit -m x", cwd=REVIEW))),
    ("push in review", D(bash("git push origin feat/x", cwd=REVIEW))),
    ("checkout in review", D(bash("git checkout main", cwd=REVIEW))),
    ("bisect in review", D(bash("git bisect start", cwd=REVIEW))),
    ("config alias in review", D(bash("git config alias.p push", cwd=REVIEW))),
    ("git -C review commit", D(bash(f"git -C {REVIEW} commit -m x"))),
    ("git --work-tree review commit", D(bash(f"git --git-dir={REVIEW}/.git --work-tree={REVIEW} commit -m x"))),
    ("cd review then commit", D(bash(f"cd {REVIEW} && git commit -m x"))),
    ("cd variable review", D(bash(f"W={REVIEW}; cd $W; git commit -m x"))),
    ("cd quoted variable review", D(bash(f"W={REVIEW}; cd \"$W\" && cargo fmt"))),
    ("cd unresolved variable then commit", D(bash("cd $SOMEWHERE && git commit -m x"))),
    ("pushd review", D(bash(f"pushd {REVIEW} && git commit -m x"))),
    ("subshell cd review", D(bash(f"(cd {REVIEW} && git commit -m x)"))),
    ("redirect in review", D(bash("echo x > notes.md", cwd=REVIEW))),
    ("redirect into review path", D(bash(f"echo x > {REVIEW}/notes.md"))),
    ("redirect into review via /tmp/..", D(bash(f"echo x > /tmp/..{REVIEW}/f"))),
    ("Write via /tmp/..", D(write(f"/tmp/..{REVIEW}/f"))),
    ("sed -i in review", D(bash("sed -i '' s/a/b/ file.rs", cwd=REVIEW))),
    ("sed -Ei in review", D(bash("sed -Ei 's/a/b/' f.rs", cwd=REVIEW))),
    ("sed --in-place in review", D(bash("sed --in-place 's/a/b/' f.rs", cwd=REVIEW))),
    ("python -c in review", D(bash("python3 -c \"open('a','w')\"", cwd=REVIEW))),
    ("find -delete in review", D(bash("find . -name '*.rs' -delete", cwd=REVIEW))),
    ("find -exec in review", D(bash("find . -exec rm {} +", cwd=REVIEW))),
    ("xargs rm in review", D(bash("ls | xargs rm", cwd=REVIEW))),
    ("rm in review", D(bash("rm file.rs", cwd=REVIEW))),
    ("cp into review", D(bash(f"cp a.rs {REVIEW}/a.rs"))),
    ("cargo fmt in review", D(bash("cargo fmt", cwd=REVIEW))),
    ("cargo update in review", D(bash("cargo update", cwd=REVIEW))),
    ("cargo fix in review", D(bash("cargo fix --allow-dirty", cwd=REVIEW))),
    ("clippy --fix in review", D(bash("cargo clippy --fix", cwd=REVIEW))),
    ("rustfmt in review", D(bash("rustfmt src/lib.rs", cwd=REVIEW))),
    ("dart format in review", D(bash("dart format .", cwd=REVIEW))),
    ("prettier in review", D(bash("npx prettier --write .", cwd=REVIEW))),
    ("npm install in review", D(bash("npm install", cwd=REVIEW))),
    ("gh pr merge in review", D(bash("gh pr merge 3 --squash", cwd=REVIEW))),
    ("gh pr comment in review", D(bash("gh pr comment 3 --body x", cwd=REVIEW))),
    ("gh api in review", D(bash("gh api repos/x/y/pulls/3", cwd=REVIEW))),
    ("Write tool in review", D(write(f"{REVIEW}/src/lib.rs"))),
    ("Edit tool in review", D(write(f"{REVIEW}/src/lib.rs", tool="Edit"))),
    ("NotebookEdit in review", D(write(f"{REVIEW}/n.ipynb", tool="NotebookEdit"))),
    ("lead discarding review changes with checkout is denied", D(bash(f"git -C {REVIEW} checkout -- .", cwd=ROOT))),
    ("lead rm -rf review is denied", D(bash("rm -rf .worktrees/review-1.6", cwd=ROOT))),
    ("git diff in review allowed", A(bash("git diff main...HEAD", cwd=REVIEW))),
    ("git status in review allowed", A(bash("git status --short", cwd=REVIEW))),
    ("git log in review allowed", A(bash("git log --oneline -5", cwd=REVIEW))),
    ("grep with arrow in review allowed", A(bash("grep -n 'fn .* -> Result' src/lib.rs", cwd=REVIEW))),
    ("rg with fat arrow in review allowed", A(bash("rg -n 'Some(x) => return' src", cwd=REVIEW))),
    ("cd review then grep allowed", A(bash(f"cd {REVIEW} && grep -n 'len > 0' src/*.rs"))),
    ("cargo test in review allowed", A(bash("cargo test --locked 2>&1", cwd=REVIEW))),
    ("cargo clippy in review allowed", A(bash("cargo clippy --locked -- -D warnings", cwd=REVIEW))),
    ("cargo fmt --check in review allowed", A(bash("cargo fmt --check", cwd=REVIEW))),
    ("just check in review allowed", A(bash("just check", cwd=REVIEW))),
    ("flutter analyze in review allowed", A(bash("flutter analyze", cwd=REVIEW))),
    ("dart format check in review allowed", A(bash("dart format --output=none --set-exit-if-changed .", cwd=REVIEW))),
    ("python test script in review allowed", A(bash("PYTHONDONTWRITEBYTECODE=1 python3 .claude/hooks/test_guard.py", cwd=REVIEW))),
    ("redirect to /dev/null in review allowed", A(bash("cargo build --locked > /dev/null 2>&1", cwd=REVIEW))),
    ("redirect to /tmp in review allowed", A(bash("cargo bench --locked > /tmp/bench.txt", cwd=REVIEW))),
    ("gh pr view in review allowed", A(bash("gh pr view 3", cwd=REVIEW))),
    ("gh pr diff in review allowed", A(bash("gh pr diff 3", cwd=REVIEW))),
    ("lead creates review worktree", A(bash("git worktree add --detach .worktrees/review-1.6 abc123", cwd=ROOT))),
    ("lead removes review worktree", A(bash("git worktree remove --force .worktrees/review-1.6", cwd=ROOT))),
    ("lead checks review status", A(bash("git -C .worktrees/review-1.6 status --short", cwd=ROOT))),
    ("lead checks remote head", A(bash("git -C .worktrees/review-1.6 ls-remote origin feat/x", cwd=ROOT))),
    ("lead makes .worktrees", A(bash("mkdir -p .worktrees", cwd=ROOT))),
    ("cargo test without --locked in review", D(bash("cargo test", cwd=REVIEW))),
    ("cargo run in review", D(bash("cargo run --locked", cwd=REVIEW))),
    ("flutter --update-goldens in review", D(bash("flutter test --update-goldens", cwd=REVIEW))),
    ("sort -o in review", D(bash("sort -o src/lib.rs a", cwd=REVIEW))),
    ("uniq output file in review", D(bash("uniq a src/lib.rs", cwd=REVIEW))),
    ("tree -o in review", D(bash("tree -o f", cwd=REVIEW))),
    ("awk print redirect in review", D(bash("awk '{print > \"f\"}' a", cwd=REVIEW))),
    ("yq -i in review", D(bash("yq -i '.a=1' f.yml", cwd=REVIEW))),
    ("xxd -r in review", D(bash("xxd -r a src/lib.rs", cwd=REVIEW))),
    ("git diff --output in review", D(bash("git diff --output=src/lib.rs", cwd=REVIEW))),
    ("swift package update in review", D(bash("swift package update", cwd=REVIEW))),
    ("python script from /tmp in review", D(bash("python3 /tmp/w.py", cwd=REVIEW))),
    ("awk comparison in review allowed", A(bash("awk '$1 > 5' a", cwd=REVIEW))),
    ("grep -o in review allowed", A(bash("grep -o 'fn [a-z_]*' src/lib.rs", cwd=REVIEW))),
    ("swift test in review allowed", A(bash("swift test", cwd=REVIEW))),
    ("hyperfine with options in review allowed", A(bash("hyperfine -w 3 'cargo bench --locked'", cwd=REVIEW))),
    ("hyperfine export to /tmp in review allowed", A(bash("hyperfine --export-json /tmp/h.json 'ls'", cwd=REVIEW))),
    ("hyperfine export into repo in review", D(bash("hyperfine --export-json h.json 'ls'", cwd=REVIEW))),
    ("hyperfine prepare command checked", D(bash("hyperfine -p 'rm -rf src' 'ls'", cwd=REVIEW))),
    ("cd to project dir variable allowed", A(bash("cd \"$TEST_PROJECT\" && git commit -m x"))),
    ("gh -R pr merge", D(bash("gh -R o/r pr merge 3"))),
    ("gh --repo= pr merge", D(bash("gh --repo=o/r pr merge 3"))),
    ("gh api -XPUT merge", D(bash("gh api -XPUT repos/o/r/pulls/3/merge"))),
    ("gh graphql from file", D(bash("gh api graphql -F query=@m.graphql"))),
    ("openssl keyout", D(bash("openssl req -new -keyout server.key -out a.csr"))),
    ("ssh-keygen -f", D(bash("ssh-keygen -t ed25519 -f id_ed25519 -N ''"))),
    ("curl -o .env", D(bash("curl -o .env https://example.com/x"))),
    ("rsync to .env", D(bash("rsync a .env"))),
    ("git checkout old guard", D(bash("git checkout HEAD~1 -- .claude/hooks/guard.py", cwd=ROOT))),
    ("git restore settings", D(bash("git restore --source=HEAD~1 .claude/settings.json", cwd=ROOT))),
    ("fixture path escape", D(write("/r/tests/fixtures/../../.env"))),
    # 5. the guard protects itself outside step worktrees
    ("Write guard.py in main checkout", D(write(f"{ROOT}/.claude/hooks/guard.py"))),
    ("Edit settings.json in main checkout", D(write(f"{ROOT}/.claude/settings.json", tool="Edit"))),
    ("Write settings.local.json", D(write(f"{ROOT}/.claude/settings.local.json", "{\"disableAllHooks\": true}"))),
    ("redirect into settings.local.json", D(bash("echo '{}' > .claude/settings.local.json", cwd=ROOT))),
    ("sed -i guard.py", D(bash("sed -i '' s/a/b/ .claude/hooks/guard.py", cwd=ROOT))),
    ("rm guard.py", D(bash("rm .claude/hooks/guard.py", cwd=ROOT))),
    ("guard change in a step worktree allowed", A(write(f"{STEP}/.claude/hooks/guard.py", "x = 1"))),
    ("agent definitions still editable", A(write(f"{ROOT}/.claude/agents/qa-engineer.md", "x"))),
    # 6. step 1.4 judge findings (docs/evidence/2026-12-11-step-1.4-hook-demo.md)
    # M1: indirect pushes
    ("bash -lc", D(bash("bash -lc 'git push origin main'"))),
    ("sh -ec", D(bash("sh -ec 'git push origin main'"))),
    ("pipe into bash", D(bash("echo 'git push origin main' | bash"))),
    ("heredoc into bash", D(bash("bash <<'EOF'\ngit push origin main\nEOF"))),
    ("sh -s", D(bash("sh -s < x.sh"))),
    ("bash script file allowed", A(bash("bash scripts/build.sh"))),
    ("bash --version allowed", A(bash("bash --version"))),
    ("process substitution", D(bash("cat <(git push origin main)"))),
    ("output process substitution", D(bash("echo x > >(git push origin main)"))),
    ("brace expansion refspec", D(bash("git push origin {main,}"))),
    ("--config-env push", D(bash("git --config-env=remote.origin.push=X push"))),
    ("GIT_CONFIG env push", D(bash("GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.push GIT_CONFIG_VALUE_0=HEAD:main git push"))),
    ("GIT_CONFIG_PARAMETERS push", D(bash("GIT_CONFIG_PARAMETERS=\"'remote.origin.push'='HEAD:main'\" git push"))),
    ("config remote push", D(bash("git config remote.origin.push HEAD:refs/heads/main"))),
    ("config remote mirror", D(bash("git config remote.origin.mirror true"))),
    ("config push default", D(bash("git config push.default matching"))),
    ("config branch merge", D(bash("git config branch.feat/x.merge refs/heads/main"))),
    ("config read remote push allowed", A(bash("git config --get remote.origin.push"))),
    ("config user name allowed", A(bash("git config user.name x"))),
    ("abbreviated --force-w", D(bash("git push --force-w origin feat/x"))),
    ("abbreviated --forc", D(bash("git push --forc origin feat/x"))),
    ("abbreviated --mirr", D(bash("git push --mirr origin"))),
    ("abbreviated --al", D(bash("git push --al origin"))),
    ("find -exec push", D(bash("find . -name x -exec git push origin main \\;"))),
    ("--git-dir of a repo on main", D(bash(f"git --git-dir={ON_MAIN}/.git push"))),
    ("send-pack", D(bash("git send-pack origin main"))),
    ("http-push", D(bash("git http-push https://x/r.git main"))),
    ("gh api merges", D(bash("gh api repos/o/r/merges -f base=main -f head=feat/x"))),
    ("gh api contents on main", D(bash("gh api -X PUT repos/o/r/contents/a.txt -f branch=main -f message=x -f content=eA=="))),
    ("gh api git commits", D(bash("gh api repos/o/r/git/commits -f message=x -f tree=abc"))),
    ("gh graphql createCommitOnBranch", D(bash("gh api graphql -f query='mutation { createCommitOnBranch(input:{}) { commit { oid } } }'"))),
    ("gh graphql mergeBranch", D(bash("gh api graphql -f query='mutation { mergeBranch(input:{}) { clientMutationId } }'"))),
    ("gh api read contents allowed", A(bash("gh api repos/o/r/contents/a.txt"))),
    # M2: the guard cannot be removed or swapped in a live checkout
    ("rm -rf .claude", D(bash("rm -rf .claude", cwd=ROOT))),
    ("rm -rf repo root", D(bash("rm -rf .", cwd=ROOT))),
    ("mv .claude away", D(bash("mv .claude /tmp/x", cwd=ROOT))),
    ("git rm -r .claude", D(bash("git rm -r .claude", cwd=ROOT))),
    ("git restore .claude from old commit", D(bash("git restore --source=HEAD~1 .claude", cwd=ROOT))),
    ("checkout branch with a weaker guard", D(bash("git checkout weak", cwd=ROOT))),
    ("switch to branch with a weaker guard", D(bash("git switch weak", cwd=ROOT))),
    ("reset --hard to a weaker guard", D(bash("git reset --hard weak", cwd=ROOT))),
    ("merge a weaker guard", D(bash("git merge weak", cwd=ROOT))),
    ("tar extract over the checkout", D(bash("tar xf /tmp/a.tar", cwd=ROOT))),
    ("checkout branch with the same guard allowed", A(bash("git checkout same", cwd=ROOT))),
    ("checkout -b allowed", A(bash("git checkout -b feat/new", cwd=ROOT))),
    ("reset --hard HEAD allowed", A(bash("git reset --hard HEAD", cwd=ROOT))),
    ("fast-forward to origin/main allowed", A(bash("git merge --ff-only origin/main", cwd=ROOT))),
    ("reset to origin/main allowed", A(bash("git reset --hard origin/main", cwd=ROOT))),
    ("checkout weaker guard in a step worktree allowed", A(bash(f"git -C {STEP} checkout weak", cwd=ROOT))),
    ("tar extract elsewhere allowed", A(bash("tar xf /tmp/a.tar -C /tmp/out", cwd=ROOT))),
    ("rm -rf build allowed", A(bash("rm -rf build", cwd=ROOT))),
    # M3: Android signing config that reads from a properties file
    ("gradle keyPassword from properties allowed", A(write("/r/android/app/build.gradle", "key" + "Password = keystoreProperties['keyPassword']"))),
    ("kotlin keyPassword from properties allowed", A(write("/r/android/app/build.gradle.kts", "key" + "Password = keystoreProperties[\"keyPassword\"] as String"))),
    ("gradle storePassword from env allowed", A(write("/r/build.gradle", "store" + "Password = System.getenv(\"STORE_PW\")"))),
    ("gradle quoted literal password", D(write("/r/build.gradle", "store" + "Password = \"hunter2\""))),
    # M4: more secret files and tokens
    ("write .git-credentials", D(write("/r/.git-credentials"))),
    ("write credentials.json", D(write("/r/credentials.json"))),
    ("write secrets.yaml", D(write("/r/secrets.yaml"))),
    ("write .npmrc", D(write("/r/.npmrc"))),
    ("write gpg", D(write("/r/backup.gpg"))),
    ("write crt", D(write("/r/server.crt"))),
    ("write cer", D(write("/r/apple.cer"))),
    ("anthropic key", D(write("/r/a.env.example", "KEY=sk-" + "ant-api03-" + "A" * 40))),
    ("stripe live key", D(write("/r/a.json", "sk_" + "live_" + "A" * 24))),
    # L1, L2: over-blocking
    ("push branch ending in main allowed", A(bash("git push -u origin fix/main"))),
    ("copy guard out allowed", A(bash("cp .claude/hooks/guard.py /tmp/guard-copy.py", cwd=ROOT))),
    ("copy into guard", D(bash("cp /tmp/g.py .claude/hooks/guard.py", cwd=ROOT))),
    # L3: process substitution in a review worktree
    ("diff with process substitution in review allowed", A(bash("diff <(git show HEAD:a) b", cwd=REVIEW))),
    ("process substitution in review still checked", D(bash("diff <(rm a) b", cwd=REVIEW))),
    # commit reminder
    ("commit gets reminder", "just check" in json.dumps(bash("git commit -m 'feat: x'") or {})),
    ("commit is not blocked", A(bash("git commit -m 'feat: x'"))),
    # robustness
    ("unbalanced quotes do not crash", isinstance(bash("echo 'unterminated"), (dict, type(None)))),
]

# Fail closed: bad input denies through main().
r = subprocess.run([sys.executable, "-B", os.path.join(HERE, "guard.py")], input="not json", capture_output=True, text=True)
cases.append(("bad payload denies", r.returncode == 0 and '"deny"' in r.stdout))

# Fail closed: settings.json denies when the script cannot run at all.
settings = json.load(open(os.path.join(HERE, "..", "settings.json"))) if os.path.exists(os.path.join(HERE, "..", "settings.json")) else None
if settings:
    hook = settings["hooks"]["PreToolUse"][0]
    cmd = hook["hooks"][0]["command"]
    cases.append(("settings matcher covers all write tools", hook["matcher"] == "Bash|Write|Edit|MultiEdit|NotebookEdit"))
    cases.append(("settings points at guard.py", "guard.py" in cmd))
    broken = subprocess.run(["sh", "-c", cmd], input="{}", capture_output=True, text=True,
                            env={**os.environ, "CLAUDE_PROJECT_DIR": "/nonexistent"})
    cases.append(("missing guard script denies", '"deny"' in broken.stdout))

shutil.rmtree(TMP, ignore_errors=True)
failed = [name for name, ok in cases if not ok]
for name in failed:
    print("FAIL:", name)
print(f"{len(cases) - len(failed)}/{len(cases)} passed")
sys.exit(1 if failed else 0)
