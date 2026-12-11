#!/usr/bin/env python3
"""PreToolUse guard for this repository (development guide, step 1.4).

Denies:
  1. git push to main or master, force pushes, and pushes whose target cannot be determined,
     including git config that redirects pushes, git send-pack, and shells reading commands from stdin
  2. merging, approving, releasing or writing to a branch through gh
  3. writing files that look like secrets or keys, and content that contains secrets
  4. anything but listed read-and-test commands inside a review worktree (.worktrees/review-*)
  5. changes to the guard itself (.claude/settings*.json, .claude/hooks/) outside a step worktree:
     editing, removing or moving it, and checkout, switch, reset, merge or rebase that would replace it
Reminds the agent to run `just check` before every git commit.

It is a safety net for well-meaning agents, backed by server-side branch protection
(step 1.5), not a sandbox. It fails closed: any internal error denies the call, and
settings.json denies when this script cannot run at all.

Files under tests/fixtures/, testdata/ or test-vectors/ are exempt from the secret checks so
test-only keys can exist. Never put a real key there.

Run the self-checks with: python3 .claude/hooks/test_guard.py
"""
import itertools
import json
import os
import re
import shlex
import subprocess
import sys

PROTECTED = {"main", "master"}
GIT_TIMEOUT = 3

SECRET_NAME = re.compile(
    r"(^\.env(\..+)?$|^\.envrc$|^\.netrc$|^\.npmrc$|^key\.properties$|^\.git-credentials$"
    r"|^credentials\.json$|^secrets?\.(ya?ml|json|toml)$"
    r"|\.(pem|key|p8|p12|pfx|pvk|ppk|keystore|jks|mobileprovision|gpg|crt|cer)$"
    r"|^id_(rsa|dsa|ecdsa|ed25519)(\..*)?$)",
    re.I,
)
SECRET_NAME_OK = re.compile(r"(^\.env\.(example|sample|template)$|\.pub$)", re.I)
SECRET_CONTENT = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY(?: BLOCK)?-----"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|\bgh[pousr]_[A-Za-z0-9]{36,}"
    r"|\bgithub_pat_[A-Za-z0-9_]{20,}"
    r"|\bxox[abprs]-[A-Za-z0-9-]{10,}"
    r"|\bAIza[0-9A-Za-z_-]{35}"
    r"|AGE-SECRET-KEY-1[0-9A-Z]{20,}"
    r"|\bsk-ant-[A-Za-z0-9_-]{20,}"
    r"|\b[rs]k_live_[0-9A-Za-z]{16,}"
    r"|static-auth-secret\s*=\s*[^\s$<{]{6,}"
    r"|(?:store|key)Password\s*=\s*(?:\"[^\"$]+\"|'[^'$]+'|[^\s$<{\"'(\[.]+(?=\s|$))"
)
URL_PASSWORD = re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@\"']+:([^/\s@\"']+)@", re.I)
PLACEHOLDER = re.compile(r"^(\$|<|\{|\*+$|x+$|(pass(word)?|pwd|secret|changeme|example|redacted)$)", re.I)
FIXTURE_DIRS = ("/tests/fixtures/", "/testdata/", "/test-vectors/")

GIT_KNOWN = {
    "add", "am", "apply", "bisect", "blame", "branch", "cat-file", "checkout", "cherry-pick",
    "clean", "clone", "commit", "config", "count-objects", "describe", "diff", "fetch",
    "for-each-ref", "format-patch", "gc", "grep", "init", "log", "ls-files", "ls-remote",
    "ls-tree", "merge", "merge-base", "mv", "name-rev", "notes", "pull", "push", "rebase",
    "reflog", "remote", "reset", "restore", "rev-list", "rev-parse", "revert", "rm", "shortlog",
    "show", "show-ref", "stash", "status", "switch", "symbolic-ref", "tag", "update-index",
    "update-ref", "verify-commit", "worktree", "hash-object", "check-ignore", "help", "version",
}
GIT_READ = {
    "status", "diff", "log", "show", "blame", "grep", "ls-files", "ls-tree", "rev-parse",
    "rev-list", "cat-file", "describe", "shortlog", "show-ref", "ls-remote", "merge-base",
    "name-rev", "for-each-ref", "count-objects", "verify-commit", "check-ignore", "help", "version",
}
GH_READ = {
    ("pr", "view"), ("pr", "diff"), ("pr", "checks"), ("pr", "list"), ("pr", "status"),
    ("run", "view"), ("run", "list"), ("issue", "view"), ("issue", "list"), ("repo", "view"),
}
GH_API_DENY = re.compile(r"(/merges?\b|/git/|/contents/|/releases|/pulls/\d+/reviews)")
GH_API_DENY_DELETE = re.compile(r"(/rulesets|/branches/[^/]+/protection)")

READ_CMDS = {
    "ls", "cat", "head", "tail", "less", "more", "wc", "grep", "egrep", "fgrep", "rg", "ag",
    "sort", "uniq", "diff", "cmp", "comm", "file", "stat", "du", "df", "tree", "jq", "yq", "awk",
    "cut", "tr", "nl", "column", "fold", "paste", "od", "xxd", "hexdump", "strings", "echo",
    "printf", "true", "false", "test", "[", "pwd", "which", "type", "basename", "dirname",
    "realpath", "readlink", "date", "sleep", "uname", "sw_vers", "sysctl", "id", "whoami",
    "tokei", "cloc", "gitleaks", "shellcheck", "actionlint", "swiftlint", "xcodebuild",
    "popd", "dirs",
}
CARGO_READ = {
    "build", "b", "test", "t", "check", "c", "clippy", "bench", "doc", "tree", "metadata",
    "nextest", "deny", "audit", "machete", "geiger", "fuzz", "miri", "llvm-cov", "version",
    "--version", "-V",
}
JUST_READ = {"check", "check-all", "test", "bench", "fuzz", "miri", "lint", "audit", "deny", "--list", "-l"}
WRITERS = {"rm", "mv", "cp", "touch", "mkdir", "rmdir", "tee", "truncate", "dd", "install", "ln",
           "chmod", "chown", "patch", "unzip", "tar", "rsync"}
WRAPPERS = {"command", "builtin", "exec", "nohup", "time", "sudo", "!", "{", "}", "then", "do",
            "else", "elif", "if", "while", "until"}
SAFE_REDIRECT = ("/dev/null", "/dev/stdout", "/dev/stderr", "/tmp/", "/private/tmp/", "/dev/fd/")
FIND_WRITE = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}


class Deny(Exception):
    pass


def deny(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": "Blocked by guard: " + reason}}


def note(text):
    return {"systemMessage": text,
            "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}}


def resolve(path, cwd):
    return os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))


def in_review(path, cwd):
    return "/.worktrees/review-" in resolve(path, cwd) + "/"


def guard_file(path, cwd):
    """True for the guard's files, and for a directory that holds them (removing it removes the guard)."""
    full = resolve(path, cwd)
    if "/.worktrees/" in full:
        return False
    if "/.claude/hooks/" in full + "/" or re.search(r"/\.claude/settings(\.local)?\.json$", full):
        return True
    return full.endswith("/.claude") or os.path.isdir(os.path.join(full, ".claude", "hooks"))


def is_fixture(path):
    return any(d in "/" + os.path.normpath(path) + "/" for d in FIXTURE_DIRS) and ".." not in path.split("/")


def secret_name(path):
    if is_fixture(path):
        return False
    base = os.path.basename(path)
    return bool(SECRET_NAME.search(base)) and not SECRET_NAME_OK.search(base)


def secret_content(text):
    if SECRET_CONTENT.search(text):
        return True
    return any(not PLACEHOLDER.match(m.group(1)) for m in URL_PASSWORD.finditer(text))


def git(cwd, *args):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=GIT_TIMEOUT)
    return r.stdout.strip()


def current_branch(cwd):
    return git(cwd, "symbolic-ref", "--short", "-q", "HEAD") or None


# ---------- shell parsing ----------

def strip_heredocs(command):
    out, pending = [], []
    for line in command.split("\n"):
        if pending:
            if line.strip() == pending[0]:
                pending.pop(0)
            continue
        out.append(line)
        pending += [m.group(2) for m in re.finditer(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1", line)
                    if not line[max(0, m.start() - 1):m.start()] == "<"]
    return "\n".join(out)


SUB = "$__SUB__"


def substitutions(command):
    """Bodies of $( ), <( ), >( ) and backticks, wherever they are (quoted or not), and the command
    with each one replaced by SUB, so the rest of it still parses as one command."""
    bodies = re.findall(r"`([^`]*)`", command)
    command = re.sub(r"`[^`]*`", SUB, command)
    out, i = [], 0
    while i < len(command):
        if command[i:i + 2] in ("$(", "<(", ">("):
            depth, j = 1, i + 2
            while j < len(command) and depth:
                depth += {"(": 1, ")": -1}.get(command[j], 0)
                j += 1
            bodies.append(command[i + 2:j - 1])
            out.append(SUB)
            i = j
        else:
            out.append(command[i])
            i += 1
    return bodies, "".join(out)


def tokenize(command):
    lex = shlex.shlex(command.replace("\\\n", " ").replace("\n", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError:
        return re.findall(r"[;&|()<>]+|[^\s;&|()<>]+", command.replace("'", " ").replace('"', " "))


def is_punct(tok):
    return bool(tok) and all(c in "();<>|&" for c in tok)


def segments(tokens):
    """Split into simple commands. Returns (words, redirect_targets) pairs."""
    seg, targets, out, i = [], [], [], 0
    while i < len(tokens):
        t = tokens[i]
        if is_punct(t) and ">" in t:
            nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
            if t.endswith("&") and (nxt.isdigit() or nxt == "-"):
                i += 2
                continue
            if nxt and not is_punct(nxt):
                targets.append(nxt)
            i += 2
            continue
        if is_punct(t) and "<" in t:
            i += 2
            continue
        if is_punct(t):
            out.append((seg, targets))
            seg, targets = [], []
        else:
            seg.append(t)
        i += 1
    out.append((seg, targets))
    return [(s, r) for s, r in out if s or r]


# ---------- checks ----------

PUSH_BANNED = ("force", "force-with-lease", "force-if-includes", "mirror", "all", "prune")


def long_option(a, names):
    """True when `a` is --name, --name=..., or a prefix git accepts as an abbreviation of one of `names`."""
    name = a[2:].split("=", 1)[0]
    return a.startswith("--") and len(name) >= 2 and any(n.startswith(name) for n in names)


def check_push(args, cwd, env_config, env):
    if any(k.startswith(("remote.", "push.", "branch.")) for k in env_config):
        raise Deny("`git -c remote.*`, `push.*` or `branch.*` with push is not allowed. Push a step branch by name.")
    if any(k.startswith("GIT_CONFIG") for k in env):
        raise Deny("`GIT_CONFIG_*` variables with push are not allowed. Push a step branch by name.")
    positional, i, deleting = [], 0, False
    while i < len(args):
        a = args[i]
        if long_option(a, PUSH_BANNED):
            raise Deny(f"`git push {a}` is not allowed. Force pushes and pushes of all branches are banned (development guide 2.10).")
        if a == "-d" or long_option(a, ("delete",)):
            deleting = True
        elif a.startswith("-") and not a.startswith("--") and "f" in a[1:]:
            raise Deny("force push (`-f`) is not allowed (development guide 2.10).")
        elif a.startswith("-") and not a.startswith("--") and "d" in a[1:]:
            deleting = True
        if a in ("-o", "--push-option", "--repo", "--receive-pack", "--exec"):
            i += 2
            continue
        if not a.startswith("-"):
            positional.append(a)
        i += 1
    refspecs = positional[1:]
    for ref in refspecs:
        if any(c in ref for c in "$*{}") or ref == ":":
            raise Deny(f"push refspec `{ref}` is not allowed. Push one step branch by its literal name, or use `git push -u origin HEAD` on the step branch.")
        if ref.startswith("+"):
            raise Deny(f"`{ref}` is a force push (development guide 2.10).")
        src, colon, dst = ref.partition(":")
        target = dst if colon else src
        if target in ("HEAD", "@", ""):
            target = current_branch(cwd) or "HEAD"
        if re.sub(r"^(refs/)?heads/", "", target) in PROTECTED or target == "HEAD":
            raise Deny(f"pushing to or deleting `{target}` is not allowed. Changes reach main only through a pull request merged by the owner (CLAUDE.md).")
    if not refspecs:
        if deleting:
            raise Deny("`git push --delete` needs an explicit branch.")
        branch = current_branch(cwd)
        if branch is None or branch in PROTECTED:
            raise Deny(f"`git push` from branch `{branch or 'unknown'}` would push to a protected branch. Push a step branch by name (CLAUDE.md).")


def check_gh(words):
    rest, i = [], 1
    while i < len(words):
        if words[i] in ("-R", "--repo", "--hostname") and i + 1 < len(words):
            i += 2
            continue
        if not words[i].startswith(("--repo=", "-R=")):
            rest.append(words[i])
        i += 1
    words = words[:1] + rest
    sub = tuple(words[1:3])
    releasing = sub[:1] == ("release",) and len(sub) == 2 and sub[1] not in ("view", "list", "download")
    if sub in (("pr", "merge"), ("pr", "review")) or releasing:
        raise Deny(f"`gh {' '.join(sub)}` is not allowed. Only the owner merges, approves and releases (CLAUDE.md).")
    if len(words) > 1 and words[1] == "api":
        method, fields, endpoint, body = "GET", False, "", " ".join(words)
        for i, w in enumerate(words[2:], 2):
            if w in ("-X", "--method") and i + 1 < len(words):
                method = words[i + 1].upper()
            elif w.startswith("-X") and len(w) > 2:
                method = w[2:].upper()
            elif w.startswith("--method="):
                method = w.split("=", 1)[1].upper()
            elif w in ("-f", "-F", "--field", "--raw-field", "--input"):
                fields = True
            elif not w.startswith("-") and not endpoint and words[i - 1] not in ("-X", "--method", "-H", "--header", "-q", "--jq", "-t", "--template"):
                endpoint = w
        if fields and method == "GET" and "-X" not in words and "--method" not in words:
            method = "POST"
        if method != "GET" and GH_API_DENY.search(endpoint):
            raise Deny(f"`gh api {method} {endpoint}` is not allowed. Agents never merge, approve, release or move branch refs (CLAUDE.md).")
        if method == "DELETE" and GH_API_DENY_DELETE.search(endpoint):
            raise Deny("deleting rulesets or branch protection is not allowed. Agents never weaken a gate (CLAUDE.md).")
        if endpoint == "graphql" and any("=@" in w for w in words) or (endpoint == "graphql" and "--input" in words):
            raise Deny("GraphQL queries from a file cannot be checked. Pass the query inline.")
        if endpoint == "graphql" and re.search(r"mergePullRequest|addPullRequestReview|enablePullRequestAutoMerge|updateRefs?|deleteRef|createCommitOnBranch|mergeBranch", body):
            raise Deny("this GraphQL mutation merges, approves or moves refs. Only the owner does that (CLAUDE.md).")


def short_flag(a, letter):
    """True when `a` is a short-option cluster such as -abc that contains `letter`."""
    return a.startswith("-") and not a.startswith("--") and letter in a[1:]


def writes_files(cmd, args):
    """True when the options of a normally read-only command make it write files."""
    for a in args:
        if a == "--fix" or a in ("--autofix", "--write", "--in-place"):
            return True
        if a.startswith(("--fix=", "--output", "--update-goldens")) and a != "--output=none":
            return True
    positional = [a for a in args if not a.startswith("-")]
    if cmd == "sort" and any(a == "-o" or short_flag(a, "o") for a in args):
        return True
    if cmd == "tree" and "-o" in args:
        return True
    if cmd == "uniq" and len(positional) > 1:
        return True
    if cmd == "xxd" and "-r" in args:
        return True
    if cmd == "yq" and ("-i" in args or "--inplace" in args):
        return True
    return cmd == "awk" and any(re.search(r"printf?\b[^;}]*>|system\s*\(|\|\s*getline", a) for a in args)


def review_allows(cmd, words, cwd):
    """True when a command is on the read-and-test list for review worktrees."""
    args = words[1:]
    if writes_files(cmd, args):
        return False
    if cmd == "swift":
        return args[:1] in (["build"], ["test"])
    if cmd in READ_CMDS:
        if cmd == "swiftlint" and args[:1] in (["--fix"], ["autocorrect"]):
            return False
        return True
    if cmd == "find":
        return not any(a in FIND_WRITE for a in args)
    if cmd == "sed":
        return not any(a.startswith("--in-place") or short_flag(a, "i") or short_flag(a, "I") for a in args)
    if cmd == "cargo":
        sub = next((a for a in args if not a.startswith("+")), "")
        if sub == "fmt":
            return "--check" in args
        locked = any(a in ("--locked", "--frozen") for a in args) or sub in ("version", "--version", "-V", "tree", "deny", "audit", "machete", "geiger")
        return sub in CARGO_READ and locked
    if cmd == "just":
        return all(a in JUST_READ for a in args if not a.startswith("-")) and bool(args)
    if cmd in ("flutter", "dart"):
        sub = args[0] if args else ""
        return sub in ("analyze", "test", "doctor", "--version") or (sub == "format" and "--output=none" in args) \
            or (cmd == "flutter" and args[:2] == ["pub", "get"] and "--enforce-lockfile" in args)
    if cmd in ("python3", "python"):
        script = next((a for a in args if not a.startswith("-")), "")
        return script.endswith(".py") and not any(a in ("-c", "-m") for a in args) and in_review(script, cwd)
    if cmd == "hyperfine":
        return True  # benchmarked commands are checked separately
    return False


GIT_BRANCH_WRITE = {"-d", "-D", "-m", "-M", "-c", "-C", "-f", "--delete", "--move", "--copy", "--force", "-u",
                    "--set-upstream-to", "--unset-upstream", "--edit-description"}
GIT_CONFIG_READ = {"--get", "--list", "-l", "--get-regexp", "--get-all"}
GIT_CONFIG_PUSH_KEY = re.compile(r"^(remote\..+\.(push|pushurl|mirror)|remote\.pushdefault|push\..+|branch\..+\.(merge|remote|pushremote))$")
GIT_REF_MOVERS = {"checkout", "switch", "reset", "merge", "rebase"}
GUARD_PATHSPECS = (":/.claude/hooks", ":/.claude/settings.json")
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}


def review_git_allows(sub, rest):
    """True when a git subcommand only reads, so it may run in a review worktree."""
    opts = rest[1:]
    if sub in GIT_READ:
        return not any(x.startswith("--output") for x in opts)
    if sub == "branch":
        return all(a.startswith("-") and a not in GIT_BRANCH_WRITE for a in opts)
    if sub == "config":
        return any(a in GIT_CONFIG_READ for a in opts)
    if sub == "stash":
        return opts[:1] in (["list"], ["show"])
    return sub == "worktree" and opts[:1] == ["list"]


def config_write_key(opts):
    """The key a `git config` call sets, or None when it only reads."""
    positional = [a.lower() for a in opts if not a.startswith("-")]
    if positional[:1] in (["get"], ["list"]) or any(a in GIT_CONFIG_READ for a in opts):
        return None
    if positional[:1] in (["set"], ["unset"]):
        return positional[1] if len(positional) > 1 else None
    if "--unset" in opts or "--unset-all" in opts:
        return positional[0] if positional else None
    return positional[0] if len(positional) > 1 else None


def swaps_guard(gcwd, rest):
    """True when checkout, switch, reset, merge or rebase in a live checkout would change the guard.
    The commit at origin/main is exempt: only the owner moves it."""
    if "/.worktrees/" in gcwd or "$" in gcwd:
        return False
    args = rest[1:rest.index("--")] if "--" in rest else rest[1:]
    upstream = git(gcwd, "rev-parse", "-q", "--verify", "refs/remotes/origin/main^{commit}")
    for a in args:
        ref = a.split("=", 1)[1] if a.startswith("--onto=") else a
        if ref.startswith("-"):
            continue
        sha = git(gcwd, "rev-parse", "-q", "--verify", ref + "^{commit}")
        if not sha or sha == upstream:
            continue
        r = subprocess.run(["git", "-C", gcwd, "diff", "--quiet", "--no-ext-diff", sha, "--", *GUARD_PATHSPECS],
                           capture_output=True, timeout=GIT_TIMEOUT)
        if r.returncode != 0:
            return True
    return False


def extract_dest(cmd, args):
    """Where tar or unzip extracts to, or None when the call does not extract."""
    if cmd == "tar":
        extracting = any(a in ("--extract", "--get") or short_flag(a, "x") for a in args) \
            or (args and not args[0].startswith("-") and "x" in args[0])
        flag = ("-C", "--directory")
    else:
        extracting = not any(a in ("-l", "-t", "-v", "-Z") for a in args)
        flag = ("-d",)
    if not extracting:
        return None
    for i, a in enumerate(args[:-1]):
        if a in flag:
            return args[i + 1]
    return next((a.split("=", 1)[1] for a in args if a.startswith("--directory=")), ".")


def check_words(words, targets, cwd, env, results, depth):
    # Expand $VAR from assignments in the same command. Leave unknown ones as they are.
    expand = lambda m: env.get(m.group(1), os.environ.get(m.group(1), m.group(0)))  # noqa: E731
    words = [re.sub(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?", expand, w) for w in words]
    targets = [re.sub(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?", expand, t) for t in targets]
    while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
        k, v = words[0].split("=", 1)
        env[k] = v
        words = words[1:]

    # Unwrap wrappers so the real command is checked.
    while words:
        w = os.path.basename(words[0])
        if w in WRAPPERS or w == "export":
            words = words[1:]
            while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
                k, v = words[0].split("=", 1)
                env[k] = v
                words = words[1:]
        elif w == "env":
            words = words[1:]
            while words and (words[0].startswith("-") or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0])):
                if "=" in words[0] and not words[0].startswith("-"):
                    k, v = words[0].split("=", 1)
                    env[k] = v
                words = words[2:] if words[0] in ("-u", "-C", "-S") else words[1:]
        elif w in ("timeout", "nice", "stdbuf", "caffeinate"):
            words = words[1:]
            while words and (words[0].startswith("-") or re.match(r"^\d", words[0])):
                words = words[1:]
        elif w == "xargs":
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[2:] if words[0] in ("-n", "-I", "-P", "-L", "-E", "-d", "-s") else words[1:]
            if words and os.path.basename(words[0]) == "git" and "push" in words:
                raise Deny("`xargs git push` is not allowed: the target branch cannot be checked.")
        else:
            break

    reviewing = in_review(".", cwd) or "$" in cwd
    for t in targets:
        if secret_name(t):
            raise Deny(f"writing to `{t}` looks like a secret or key file. Agents never write secrets (CLAUDE.md).")
        if guard_file(t, cwd):
            raise Deny("the guard (.claude/settings*.json, .claude/hooks/) can only change in a step worktree through a reviewed pull request.")
        if (reviewing or in_review(t, cwd)) and (in_review(t, cwd) or not resolve(t, cwd).startswith(SAFE_REDIRECT)):
            raise Deny("no file writes in a review worktree. Reviewers report findings and never change files (CLAUDE.md).")
    if not words:
        return cwd

    cmd = os.path.basename(words[0])
    args = words[1:]

    if cmd in ("cd", "pushd"):
        dest = args[0] if args else os.path.expanduser("~")
        return "$UNRESOLVED" if "$" in dest else resolve(dest, cwd)

    if cmd in SHELLS:
        i = next((k for k, a in enumerate(args) if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", a)), None)
        if i is not None:
            script = next((a for a in args[i + 1:] if not a.startswith("-")), None)
            if script is not None:
                check_command(script, cwd, dict(env), results, depth + 1)
            return cwd
        has_script = any(not a.startswith(("-", "+")) for a in args)
        stdin_flag = any(short_flag(a, "s") or short_flag(a, "i") for a in args)
        info_only = any(a in ("--version", "--help") for a in args)
        if (stdin_flag or not has_script) and not info_only:
            raise Deny(f"`{cmd}` reading commands from standard input or a heredoc cannot be checked. Use `{cmd} -c '...'` or a script file.")
    if cmd == "find":
        for k, a in enumerate(args):
            if a in ("-exec", "-execdir", "-ok", "-okdir"):
                inner = list(itertools.takewhile(lambda w: w not in (";", "\\;", "+"), args[k + 1:]))
                if inner:
                    check_words(inner, [], cwd, dict(env), results, depth + 1)
    if cmd == "eval":
        check_command(" ".join(args), cwd, dict(env), results, depth + 1)
        return cwd
    if cmd == "hyperfine":
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-p", "--prepare", "-c", "--cleanup", "-s", "--setup", "--conclude") and i + 1 < len(args):
                check_command(args[i + 1], cwd, dict(env), results, depth + 1)
                i += 2
            elif a.startswith("--export-") and i + 1 < len(args):
                if (in_review(".", cwd) or in_review(args[i + 1], cwd)) and not resolve(args[i + 1], cwd).startswith(SAFE_REDIRECT):
                    raise Deny("benchmark exports from a review worktree go to /tmp, not the repository.")
                i += 2
            elif a.startswith("-") and "=" not in a and a not in ("-i", "--ignore-failure", "-N", "--show-output") and i + 1 < len(args):
                i += 2
            elif a.startswith("-"):
                i += 1
            else:
                check_command(a, cwd, dict(env), results, depth + 1)
                i += 1

    path_args = [a for a in args if ("/" in a or a.startswith(".")) and "$" not in a]
    touches_review = reviewing or any(in_review(a, cwd) for a in path_args)

    if cmd == "git":
        gcwd, gitdir, config, i = cwd, None, {}, 0
        while i < len(args) and args[i].startswith("-"):
            a = args[i]
            if a in ("-C", "-c", "--config-env", "--git-dir", "--work-tree", "--namespace") and i + 1 < len(args):
                val = args[i + 1]
                if a == "-C" or a == "--work-tree":
                    gcwd = "$UNRESOLVED" if "$" in val else resolve(val, gcwd)
                if a == "--git-dir":
                    gitdir = resolve(val, gcwd)
                    if in_review(val, gcwd):
                        gcwd = gitdir
                if a in ("-c", "--config-env"):
                    k, _, v = val.partition("=")
                    config[k.lower()] = v
                i += 2
            elif a.startswith(("--work-tree=", "--git-dir=", "--config-env=")):
                val = a.split("=", 1)[1]
                if a.startswith("--config-env="):
                    config[val.partition("=")[0].lower()] = ""
                elif a.startswith("--git-dir="):
                    gitdir = resolve(val, gcwd)
                    if in_review(val, gcwd):
                        gcwd = gitdir
                else:
                    gcwd = resolve(val, gcwd)
                i += 1
            else:
                i += 1
        rest = args[i:]
        if any(k.startswith("alias.") for k in config):
            raise Deny("`git -c alias.*` is not allowed. Run the git command directly.")
        if not rest:
            return cwd
        sub = rest[0]
        if sub not in GIT_KNOWN and "$" not in gcwd:
            alias = git(gcwd, "config", "--get", "alias." + sub)
            if alias:
                if alias.startswith("!"):
                    raise Deny(f"git alias `{sub}` runs a shell command and cannot be checked. Run the commands directly.")
                rest = alias.split() + rest[1:]
                sub = rest[0]
        review_git = "$" in gcwd or in_review(".", gcwd) or (reviewing and gcwd == cwd)
        if review_git:
            ok = review_git_allows(sub, rest)
            if not ok and "$" in gcwd:
                raise Deny(f"`git {sub}` after `cd` to a directory given by an unset variable cannot be checked. Use the literal path.")
            if not ok:
                raise Deny(f"`git {sub}` is not allowed in a review worktree. Reviewers only read, build and test (CLAUDE.md). "
                           "The lead removes a review worktree with `git worktree remove --force` from the main checkout.")
        key = config_write_key(rest[1:]) if sub == "config" else None
        if key and key.startswith("alias."):
            raise Deny("setting git aliases is not allowed. Run git commands directly.")
        if key and GIT_CONFIG_PUSH_KEY.match(key):
            raise Deny(f"setting `{key}` changes where pushes go. Push a step branch by name (CLAUDE.md).")
        if sub in ("send-pack", "http-push"):
            raise Deny(f"`git {sub}` is not allowed. Use `git push` with a step branch by name.")
        if sub in GIT_REF_MOVERS and swaps_guard(gcwd, rest):
            raise Deny(f"`git {sub}` here would replace the live guard (.claude/hooks, .claude/settings.json). "
                       "Do this in a step worktree, or move to origin/main.")
        if sub in ("checkout", "restore", "rm", "mv", "reset", "apply", "am", "stash") and \
                any(guard_file(a, gcwd) for a in rest[1:] if ("/" in a or a.startswith(".")) and not a.startswith("-")):
            raise Deny("the guard (.claude/settings*.json, .claude/hooks/) can only change in a step worktree through a reviewed pull request.")
        if sub == "push":
            check_push(rest[1:], gitdir or gcwd, config, env)
        if sub == "commit":
            results.append(note(
                "Reminder from the repository guard: run `just check` and confirm it passes before this commit "
                "(development guide 2.6). If `just check` does not exist yet, it arrives in step 1.6."))
        return cwd

    if cmd == "gh":
        check_gh(words)
        if touches_review and tuple(args[:2]) not in GH_READ:
            raise Deny("only read-only `gh` commands (view, diff, checks, list, status) are allowed in a review worktree (CLAUDE.md).")
        return cwd

    if touches_review and not review_allows(cmd, words, cwd):
        raise Deny(f"`{cmd}` is not on the read-and-test list for review worktrees. Reviewers report findings and never change files (CLAUDE.md). "
                   "The lead removes a review worktree with `git worktree remove --force` from the main checkout.")

    # Writes outside review worktrees: secrets and the guard itself.
    if cmd in WRITERS or (cmd == "sed" and not review_allows("sed", words, cwd)) or (cmd == "dd"):
        dests = [a[3:] if a.startswith("of=") else a for a in args if not a.startswith("-") or a.startswith("of=")]
        if cmd in ("cp", "install", "ln", "rsync"):
            dests = dests[-1:]  # the sources are only read
        if cmd in ("tar", "unzip"):
            dest = extract_dest(cmd, args)
            dests = [dest] if dest else []
        for d in dests:
            if guard_file(d, cwd):
                raise Deny("the guard (.claude/settings*.json, .claude/hooks/) can only change in a step worktree through a reviewed pull request.")
        if cmd in ("cp", "mv", "install", "ln", "tee", "dd") and any(secret_name(d) for d in (dests if cmd in ("tee", "dd") else dests[-1:])):
            raise Deny("writing a file that looks like a secret or key is not allowed (CLAUDE.md).")
    if cmd in ("openssl", "curl", "wget", "ssh-keygen", "rsync"):
        outs = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-out", "-keyout", "-o", "-O", "--output", "-f")]
        if cmd == "rsync" and args:
            outs.append(args[-1])
        if any(secret_name(o) or guard_file(o, cwd) for o in outs):
            raise Deny("writing a file that looks like a secret or key is not allowed (CLAUDE.md).")
    if cmd in ("python3", "python", "node", "ruby", "perl") and any(a in ("-c", "-e") for a in args):
        code = " ".join(args)
        if re.search(r"\.env\b|\.pem\b|\.key\b|id_rsa|id_ed25519|\.claude/(settings|hooks)", code):
            raise Deny("inline scripts that touch secret files or the guard are not allowed.")
    return cwd


def check_command(command, cwd, env, results, depth=0):
    if depth > 5:
        raise Deny("command nesting is too deep to check.")
    if secret_content(command):
        raise Deny("the command contains what looks like a private key, token or password. Secrets are never handled by agents (CLAUDE.md).")
    bodies, body = substitutions(strip_heredocs(command))
    for sub in bodies:
        check_command(sub, cwd, dict(env), results, depth + 1)
    for words, targets in segments(tokenize(body)):
        cwd = check_words(words, targets, cwd, env, results, depth)


def check_write(tool_input, cwd):
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if path and in_review(path, cwd):
        raise Deny("no file writes in a review worktree. Reviewers report findings and never change files (CLAUDE.md).")
    if path and guard_file(path, cwd):
        raise Deny("the guard (.claude/settings*.json, .claude/hooks/) can only change in a step worktree through a reviewed pull request.")
    if is_fixture(path):
        return
    if path and secret_name(path):
        raise Deny(f"`{os.path.basename(path)}` looks like a secret or key file. Agents never write secrets (CLAUDE.md).")
    texts = [tool_input.get("content", ""), tool_input.get("new_string", ""), tool_input.get("new_source", "")]
    texts += [e.get("new_string", "") for e in tool_input.get("edits", []) or []]
    if any(t and secret_content(t) for t in texts):
        raise Deny("the content contains what looks like a private key, token or password. Secrets are never written to files (CLAUDE.md).")


def decide(payload):
    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {}) or {}
    cwd = payload.get("cwd") or os.getcwd()
    results = []
    try:
        if tool == "Bash":
            check_command(tool_input.get("command", ""), cwd, {}, results)
        elif tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            check_write(tool_input, cwd)
    except Deny as d:
        return deny(str(d))
    return results[0] if results else None


def main():
    try:
        result = decide(json.load(sys.stdin))
    except Exception as exc:  # fail closed
        result = deny(f"internal error ({type(exc).__name__}: {exc}). Fix .claude/hooks/guard.py.")
    if result:
        print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
