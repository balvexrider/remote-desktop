#!/usr/bin/env python3
"""PreToolUse guard for this repository (development guide, step 1.4).

Denies:
  1. git push to main or master, force pushes, and pushes whose target cannot be determined,
     including git config that redirects pushes, git send-pack, and shells reading commands from stdin
  2. every gh command and API write that is not on a short list, which leaves out approving, releasing
     and writing to a branch. The lead may merge with one exact command, on a pull request that the judge
     passed and that leaves the safety files alone (check_merge, ADR 0002). Also reading stored logins,
     and reaching GitHub with curl or wget for anything but plain reads
  3. writing files that look like secrets or keys, and content that contains secrets. Some downloads
     are left out (known limits in ADR 0002)
  4. anything but listed read-and-test commands inside a review worktree (.worktrees/review-*)
  5. changes to the guard itself (.claude/settings*.json, .claude/hooks/) outside a step worktree:
     editing, removing or moving it, and checkout, switch, reset, merge, rebase, pull, cherry-pick,
     revert, read-tree, stash pop, apply, am or patch in the live checkout that would replace it
  6. skipping the pre-commit hook or switching it off, by options of `git commit` and by git config,
     also from the environment
Reminds the agent to run `just check` before every git commit.

It is a safety net for well-meaning agents, backed by server-side branch protection
(step 1.5), not a sandbox. It fails closed: any internal error denies the call,
settings.json denies when this script cannot run at all, and its `onFailure: "block"`
blocks the call when the hook times out. Without that setting Claude Code lets a timed-out
hook's call through. Both were shown live on Claude Code 2.1.345 (see the evidence record).
It needs Python 3.9 and git 2.38 or later. Bash commands over 64 KB are denied so the checks finish well inside the timeout.

Not inspected: the contents of script files, heredoc bodies apart from the substitutions the
shell runs in them, and code fed to an interpreter on standard input. ADR 0002 lists the
known limits. The list in docs/evidence/2026-12-11-step-1.4-hook-demo.md is history, and some of it is closed.

Files under tests/fixtures/, testdata/ or test-vectors/ are exempt from the secret checks so
test-only keys can exist. Never put a real key there.

Run the self-checks with: python3 .claude/hooks/test_guard.py
"""
import fnmatch
import itertools
import json
import os
import re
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
URL_SCHEME = re.compile(r"[a-z][a-z0-9+.-]{0,31}$", re.I)
URL_CREDENTIALS = re.compile(r"[^/\s:@\"']{1,256}:([^/\s@\"']{1,256})@")
MAX_COMMAND = 64 * 1024  # longer commands are denied, so the checks stay well inside the hook timeout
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
GH_ALLOWED = {  # everything else is denied, such as merging, approving, releasing, tokens and settings
    "pr": {"view", "diff", "checks", "list", "status", "create", "edit", "comment", "ready", "close", "reopen"},
    "issue": {"view", "list", "status", "create", "edit", "comment", "close", "reopen"},
    "label": {"list", "create", "edit"}, "run": {"view", "list", "watch", "download", "rerun", "cancel"},
    "workflow": {"view", "list"}, "release": {"view", "list", "download"}, "repo": {"view", "list"},
    "ruleset": {"view", "list", "check"}, "auth": {"status"}, "alias": {"list"}, "cache": {"list"},
}
GH_API_WRITES = re.compile(
    r"repos/[\w.{}-]+/[\w.{}-]+/(issues(/\d+(/(comments|labels(/[\w%-]+)?|assignees))?)?|issues/comments/\d+"
    r"|pulls(/\d+(/(comments(/\d+/replies)?|requested_reviewers))?)?|pulls/comments/\d+|labels(/[\w%-]+)?|milestones(/\d+)?)")
GH_RESOLVE = re.compile(  # the ruleset wants review threads resolved, and only GraphQL can do it. \ue001 is LITERAL, a quoted $
    r"mutation(\(\ue001\w+:ID!\))?\{resolveReviewThread\(input:\{threadId:(\"[\w-]+\"|\ue001\w+)\}\)\{thread\{(id|isResolved)\}\}\}")
GH_API_VALUE_LONG = {"--method", "--header", "--jq", "--template", "--field", "--raw-field", "--input", "--cache",
                     "--preview", "--hostname"}
GH_API_VALUE_SHORT = "XHqtfFp"
MERGE_EMAIL = "291416253+balvexrider@users.noreply.github.com"
MERGE_TEXT = f"gh pr merge N --squash --match-head-commit SHA --author-email {MERGE_EMAIL}"
MERGE_FORM = re.compile(re.escape(MERGE_TEXT).replace("N", r"([1-9][0-9]{0,8})", 1).replace("SHA", r"([0-9a-f]{40})"))
MERGE_ENV = ("GH_REPO", "GH_HOST", "GH_TOKEN", "GITHUB_TOKEN")
OWNER_MERGES = re.compile(  # a pull request that changes one of these is merged by the owner
    r"(^|/)\.claude(/|$)|^\.github/(rulesets|workflows|actions)(/|$)|(^|/)codeowners$"
    r"|(^|/)(claude(\.local)?|agents)\.md$|(^|/)\.mcp\.json$|^docs/(development-guide\.md$|adr(/|$))"
    r"|(^|/)(\.?justfile|\.?deny\.toml|\.gitleaks\.toml|\.gitleaksignore|\.pre-commit-config\.yaml)$"
    r"|(^|/)(rust-toolchain(\.toml)?|\.?(rustfmt|clippy|deny\.exceptions)\.toml|\.gitattributes)$|(^|/)\.(cargo|githooks)(/|$)"
    r"|(^|/)build\.rs$|^tools/((test_)?checks\.py|netem/tests/dependents\.rs)$|^docs/toolchains\.md$", re.I)
VERDICT_HIDDEN = re.compile(  # comments, code blocks
    r"<!--.*?(?:-->|\Z)|<pre\b.*?(?:</pre>|\Z)|^ {0,3}(`{3,}|~{3,}).*?(?:^ {0,3}\1[`~]*[ \t]*$|\Z)", re.S | re.M | re.I)
VERDICT_HEADING = re.compile(r"^ {0,3}#{1,6}[^\n]*verdict|^[^\n]*verdict[^\n]*\n {0,3}(?:=+|-+)[ \t]*$", re.I | re.M)
VERDICT_PASS = re.compile(  # PASS at the hash and perhaps a score, with no other verdict in the same section
    r"^## Judge verdict\s*\nPASS at ([0-9a-f]{7,40})(?:, [0-9]{1,3}/100)?\.?[ \t]*$"
    r"(?!(?:\n(?!#)[^\n]*)*?\n[^\w\n]*(?:FAIL|CONDITIONAL|NOT VERIFIED))", re.M)
LIVE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the .claude folder this guard runs from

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
JUST_READ = {"check", "check-all", "test", "bench", "fuzz", "miri", "lint", "audit", "deny", "unused", "--list", "-l",
             "fmt", "deps", "secrets", "coverage", "tools", "manifests", "geiger", "test-checks", "--only", "--staged"}
WRITERS = {"ed", "ex", "rm", "mv", "cp", "touch", "mkdir", "rmdir", "tee", "truncate", "dd", "install", "ln",
           "chmod", "chown", "patch", "unzip", "tar", "rsync"}
KEYWORDS = {"!", "{", "}", "then", "do", "else", "elif", "if", "while", "until"}
WRAPPER_VALUE_OPTS = {  # commands and zsh keywords that run another command, and their options that take a value
    "command": set(), "builtin": set(), "nohup": set(), "noglob": set(), "nocorrect": set(),
    "coproc": set(), "repeat": set(), "always": set(),
    "exec": {"-a"},
    "time": {"-o", "-f"},
    "sudo": {"-u", "-g", "-h", "-C", "-D", "-p", "-r", "-t", "-U", "-T"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"},
    "nice": {"-n"},
    "stdbuf": {"-i", "-o", "-e"},
    "caffeinate": {"-t", "-w"},
    "xcrun": {"--sdk", "--toolchain"},
    "arch": {"-arch", "-e", "-d"},
}
GNU_TOOLS = WRITERS - {"unzip"} | set(WRAPPER_VALUE_OPTS) | {"sed", "find", "xargs", "env", "awk"}  # gunzip is a tool of its own
# Every option of xargs on macOS and GNU. Group 1 is set when the value is the next word, as in -n 1 and -0n 1.
XARGS_OPTION = re.compile(r"-[0oprtx]*(?:([nIPLEdsaJRS])|[nIPLEdsaJRS].+|[eil].*)?|--(?:[a-z-]+=.*|null|no-run-if-empty|interactive|verbose|exit|open-tty|eof|replace|show-limits|help|version)?")
RUNNERS = {"watch", "flock", "ssh", "tmux", "launchctl", "osascript", "parallel"}  # take a command in forms of their own
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?\+?=")
SETS_VARIABLES = {"for", "foreach", "select", "read", "unset", "local", "typeset", "declare", "readonly", "integer", "float", "printf", "print",
                  "mapfile", "readarray", "getopts", "vared"}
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
    return "/.worktrees/review-" in resolve(path, cwd).lower() + "/"


def guard_file(path, cwd):
    """True for the guard's files, and for a directory that holds them (removing it removes the guard)."""
    real = resolve(path, cwd)
    full = real.lower()  # macOS and Windows ignore case
    if "/.worktrees/" in full:
        return False
    if "/.claude/hooks/" in full + "/" or re.search(r"/\.claude/settings(\.local)?\.json$", full):
        return True
    return full.endswith("/.claude") or os.path.isdir(os.path.join(real, ".claude", "hooks")) or glob_reaches_guard(path, cwd)


def above_guard(path, cwd):
    """True for the checkout whose guard is running, and for every folder above it."""
    return (os.path.realpath(os.path.dirname(LIVE)) + "/").lower().startswith(resolve(path, cwd).lower().rstrip("/") + "/")


def beside_guard(cwd):
    """True where a command that finds its own file names could reach the running guard."""
    return live_checkout(cwd) or above_guard(".", cwd)


def glob_reaches_guard(path, cwd):
    """True when a pattern such as .claude/h* or **/*.py can match a guard file or its folder."""
    parts = re.sub(r"\{[^{}]+\}", "*", resolve(path, cwd)).split("/")
    first = next((i for i, part in enumerate(parts) if re.search(r"[*?\[]", part)), None)
    base = "/".join(parts[:first]) or "/"
    if first is None:
        return False
    if live_checkout(base):
        while not os.path.exists(os.path.join(base, ".git")):
            base = os.path.dirname(base)
    elif above_guard(base, cwd):
        base = os.path.realpath(os.path.dirname(LIVE))
    else:
        return False
    above = ["/".join(base.split("/")[:k]).lower() for k in range(2, base.count("/") + 2)]  # the checkout and the folders above it
    names = above + [os.path.join(base, n).lower() for n in (
        ".claude", ".claude/hooks", ".claude/hooks/guard.py", ".claude/settings.json", ".claude/settings.local.json")]
    parts = [part.lower() for part in parts]
    pattern = "/".join(parts)
    return any(fnmatch.fnmatch(n, pattern) if "**" in pattern else
               n.count("/") == len(parts) - 1 and all(map(fnmatch.fnmatch, n.split("/"), parts)) for n in names)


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
    # Find each :// first, then look at a bounded window on each side, so the time stays linear.
    for m in re.finditer("://", text):
        if not URL_SCHEME.search(text, max(0, m.start() - 32), m.start()):
            continue
        cred = URL_CREDENTIALS.match(text, m.end(), m.end() + 600)
        if cred and not PLACEHOLDER.match(cred.group(1)):
            return True
    return False


def run_git(cwd, *args):
    """Runs git without file watchers and without `git replace`, which can show one commit in place of another."""
    return subprocess.run(["git", "--no-replace-objects", "-c", "core.fsmonitor=false", "-C", cwd, *args],
                          capture_output=True, text=True, errors="surrogateescape", timeout=GIT_TIMEOUT)


def git(cwd, *args):
    return run_git(cwd, *args).stdout.strip()


def commit_of(cwd, ref):
    return git(cwd, "rev-parse", "-q", "--verify", ref + "^{commit}")


def current_branch(cwd):
    return git(cwd, "symbolic-ref", "--short", "-q", "HEAD") or None


# ---------- shell parsing ----------

class Op(str):
    """A shell operator or redirect. Quoted, the same characters are part of a plain word."""


class Close(str):
    """An unquoted } or ]]. In zsh a command can follow it directly, or it can be a plain argument."""


SUB = "$__SUB__"  # stands for the output of a substitution
UNKNOWN_FOLDER = "/$UNRESOLVED"  # starts with / so that it is not joined to the folder the guard runs in
LIST = "$__LIST__"  # stands for one of many words from a substitution, as in `for f in $(git ls-files)`
BARE = "\ue000"  # a $ outside quotes: when the variable is empty, the word disappears
LITERAL = "\ue001"  # a $ the shell leaves alone
VARIABLE = re.compile(f"[${BARE}](?:([A-Za-z_][A-Za-z0-9_]*)|\\{{([A-Za-z_][A-Za-z0-9_]*)\\}})")
OPERATOR = re.compile(r"<<<|<<-?|<>|<&|<|>>?&[|!]?|&?>>?[|!]?|&&|\|\||\|&|[;&|()]")
PLAIN = re.compile(r"[^ \t\n\\'\"$`#;&|()<>]+")  # a shell splits words only at a space, tab or new line
DELIMITER = re.compile(r"[ \t]*((?:\\.|'[^'\n]*'|\"[^\"\n]*\"|[^ \t\n;&|()<>'\"\\$`])+)")


def unmatched():
    return Deny("the quotes or brackets in this command do not match up, so it cannot be checked. Fix them, or put the text in a file.")


ZSH_FLAGS = re.compile(r"\$\{\((?:[A-Za-df-z@#%~-]|:[^:()]*:)*\)")  # such as ${(f)x} and ${(s:,:)x}, without the flag e
NUMBER_PATTERN = re.compile(r"<\d*-\d*>")  # in zsh, <1-9> matches file names. It is not two redirects.


def expansion(text, i, bodies, mark):
    """Reads what starts with the $ or backtick at `i`. Returns the word text for it and where it ends."""
    if text[i] == "`":
        j = i + 1
        while text[j:j + 1] != "`":
            if j >= len(text):
                raise unmatched()
            j += 2 if text[j] == "\\" else 1
        bodies.append(re.sub(r"\\([`\\$])" if mark == BARE else r"\\([`\\$\"])", r"\1", text[i + 1:j]))
        return SUB, j + 1
    if text.startswith("$(", i):
        tokens, inner, j = read_shell(text, i + 2, True)
        opened = list(itertools.accumulate((t == "(") - (t == ")") if isinstance(t, Op) else 0 for t in tokens))
        if (text.startswith("$((", i) and text[j - 2:j] == "))" and 0 not in opened[:-1]  # one pair of brackets around it all
                and not re.search(r"[#'\"\\\n;]", text[i:j])):  # and nothing that shells read differently: a sum
            bodies += inner
        else:
            bodies.append(text[i + 2:j - 1])
        return SUB, j
    if text.startswith("$[", i):
        raise Deny("`$[` cannot be checked. Write the sum as `$((...))`.")
    if not text.startswith("${", i):
        return mark, i + 1
    if text.startswith("${(", i) and not ZSH_FLAGS.match(text, i):
        raise Deny("these `${(...)}` flags cannot be checked, because `(e)` runs commands found in a value. Write the command out.")
    j = i + 2
    while text[j:j + 1] != "}":
        if j >= len(text):
            raise unmatched()
        if text[j] == "\\":
            j += 2
        elif text[j] == '"':
            j = double_quoted(text, j + 1, bodies)[1]
        elif text[j] == "'":
            if mark != BARE:
                raise Deny("a single quote inside a quoted `${...}` means different things to different shells. Put it in a variable first.")
            j = text.find("'", j + 1) + 1
            if not j:
                raise unmatched()
        else:
            j = expansion(text, j, bodies, mark)[1] if text[j] in "$`" else j + 1
    return mark + text[i + 1:j + 1], j + 1


def double_quoted(text, i, bodies):
    """Reads a double-quoted string from just after its opening quote."""
    out = []
    while text[i:i + 1] != '"':
        if i >= len(text):
            raise unmatched()
        c, n = text[i], text[i + 1:i + 2]
        if c == "\\":
            out.append("" if n == "\n" else LITERAL if n == "$" else n if n in ('"', "`", "\\") else c + n)
            i += 2
        elif c in "$`":
            piece, i = expansion(text, i, bodies, "$")
            out.append(piece)
        else:
            out.append(c)
            i += 1
    return "".join(out), i + 1


def single_quoted(text, i):
    """Reads '...' or $'...' from its first character. In $'\\x67it' push the escapes spell git."""
    escapes = text[i] == "$"
    start = j = i + (2 if escapes else 1)
    while text[j:j + 1] != "'":
        if j >= len(text):
            raise unmatched()
        j += 2 if escapes and text[j] == "\\" else 1
    piece = text[start:j]
    if escapes:
        piece = piece.encode("ascii", "backslashreplace").decode("unicode_escape")
        if "\0" in piece:
            raise unmatched()
    return piece.replace("$", LITERAL), j + 1


def open_case(tokens):
    """True for a `case` without its `esac`, as in $(case x in x) ls ;; esac): the first `)` ends a
    pattern there, not the substitution."""
    return "esac" not in tokens and any(
        t == "case" and (not k or isinstance(tokens[k - 1], Op) or tokens[k - 1] in KEYWORDS) for k, t in enumerate(tokens))


def read_heredoc(text, i, name, tabs, quoted, bodies):
    """Reads a heredoc body from the start of its first line. Returns where the end line ends."""
    start, before = i, ""
    while i < len(text):
        stop = text.find("\n", i)
        stop = len(text) if stop < 0 else stop
        line = text[i:stop].lstrip("\t") if tabs else text[i:stop]
        if not quoted and (before.endswith("\\") and name.endswith(line) and line or line == name + "\\"):
            break  # a backslash joins this line to another, so the end line is not certain
        if line == name:
            while not quoted and start < i:  # the shell runs substitutions in the body
                if text[start] in "$`":
                    start = expansion(text, start, bodies, "$")[1]
                else:
                    start += 2 if text[start] == "\\" else 1
            return stop + 1
        i, before = stop + 1, line
    raise Deny(f"the end line `{name}` of the heredoc is missing or unclear, so what follows cannot be checked.")


def read_shell(text, i=0, inside=False):
    """Reads a command the way a shell does, in one pass, so that quotes, comments, heredocs and
    substitutions cannot be mistaken for each other. Returns the words and operators, the bodies of all
    substitutions, and the position after the closing bracket when reading `inside` a $( )."""
    tokens, bodies, heredocs, word = [], [], [], None
    start, in_sum = i, []  # for each open bracket, whether it is part of a sum such as ((1<<2)), where << starts no heredoc

    def end_word():
        nonlocal word
        if word is not None:
            tokens.append("".join(word))
        word = None

    while i < len(text):
        c, piece = text[i], None
        run = PLAIN.match(text, i)
        if run:
            piece, i = run.group(), run.end()
            if word is None and piece in ("}", "]]") and text[i:i + 1] in ("", *" \t\n;&|()<>"):
                tokens.append(Close(piece))
                continue
        elif c == "\\":
            n = text[i + 1:i + 2]
            i += 2
            if n == "\n":
                continue
            piece = LITERAL if n == "$" else n
        elif c == "'" or text.startswith("$'", i):
            piece, i = single_quoted(text, i)
        elif c == '"' or text.startswith('$"', i):
            piece, i = double_quoted(text, i + (1 if c == '"' else 2), bodies)
        elif c in "$`":
            piece, i = expansion(text, i, bodies, BARE)
        elif text.startswith(("<(", ">("), i):
            j = read_shell(text, i + 2, True)[2]
            bodies.append(text[i + 2:j - 1])
            piece, i = SUB, j
        elif c == "#" and word is not None:
            piece, i = c, i + 1
        elif c == "#":
            if text[i - 1:i] == "(":  # a comment, or a zsh pattern such as *(#q)
                raise Deny("`(#` cannot be checked. Put a space or a new line between them, or quote the pattern.")
            while i < len(text) and text[i] != "\n":
                i += 1
            continue
        if piece is not None:
            word = word or []
            word.append(piece)
            continue
        if c == "\n":
            end_word()
            tokens.append(Op(";"))
            i += 1
            for heredoc in heredocs:
                i = read_heredoc(text, i, *heredoc, bodies)
            heredocs = []
            continue
        if c in " \t":
            end_word()
            i += 1
            continue
        if NUMBER_PATTERN.match(text, i):
            raise Deny("a number pattern such as `<1-9>` cannot be checked. Write the names out.")
        op = OPERATOR.match(text, i).group()
        i += len(op)
        if op[0] in "<>" and word and "".join(word).isdigit():
            word = None  # the number in 2>file
        index = op.startswith("<<") and word and "[" in "".join(word)  # a sum, as in a[1<<2]=3
        if op == "(" and word and "".join(word).endswith("="):
            word.append(SUB)  # an array: its value is not followed
        end_word()
        if op in ("<<", "<<-"):
            name = DELIMITER.match(text, i)
            if not name or any(in_sum) or index or text[name.end():name.end() + 1] in ("$", "`", "("):
                raise Deny("this `<<` cannot be told apart from a heredoc. Write the heredoc or the sum in its plain form.")
            i = name.end()
            heredocs.append((re.sub(r"\\(.)|'([^']*)'|\"([^\"]*)\"", lambda m: m.group(1) or m.group(2) or m.group(3) or "",
                                    name.group(1)), op == "<<-", bool(re.search(r"[\\'\"]", name.group(1)))))
            continue
        if op == "(":
            in_sum.append(text[i:i + 1] == "(" or inside and i == start + 1)
        elif op == ")" and in_sum:
            in_sum.pop()
        elif op == ")" and inside:
            if heredocs:
                raise unmatched()
            if open_case(tokens):
                raise Deny("a `case` inside a substitution cannot be checked. Put it in a script file.")
            return tokens, bodies, i
        tokens.append(Op(op))
    if inside or heredocs:
        raise unmatched()
    end_word()
    return tokens, bodies, i


def segments(tokens):
    """Split into simple commands. Returns (words, redirect_targets) pairs."""
    seg, targets, out, i = [], [], [], 0
    while i < len(tokens):
        t = tokens[i]
        if not isinstance(t, Op):
            seg.append(t)
        elif "<" in t or ">" in t:
            if i + 1 < len(tokens) and not isinstance(tokens[i + 1], Op):
                i += 1
                if ">" in t and not (t.endswith("&") and (tokens[i].isdigit() or tokens[i] == "-")):
                    targets.append(tokens[i])
        else:
            out.append((seg, targets))
            seg, targets = [], []
        i += 1
    out.append((seg, targets))
    if sum(isinstance(t, Close) for t in tokens) > 100:
        raise Deny("this command has too many closing brackets to check. Put it in a script file.")
    out += [(s[k + 1:], []) for s, _ in out for k, w in enumerate(s) if isinstance(w, Close)]  # check both readings
    return [(s, r) for s, r in out if s or r]


def expand(word, env):
    """The words the shell makes of one word, using variables from the same command and the session.
    Unknown variables stay as written."""
    def value(m):
        name = m.group(1) or m.group(2)
        return env.get(name, os.environ.get(name, m.group(0)))
    out = VARIABLE.sub(value, word)
    if BARE in word and (not out or VARIABLE.fullmatch(word)):
        return [w.replace(BARE, "$") for w in out.split()]
    return [out.replace(BARE, "$")]


# ---------- checks ----------

PUSH_ENV_BANNED = {"GIT_DIR", "GIT_WORK_TREE", "HOME", "XDG_CONFIG_HOME"}
PUSH_BANNED = ("force", "force-with-lease", "force-if-includes", "mirror", "all", "prune")


def long_option(a, names):
    """True when `a` is --name, --name=..., or a prefix git accepts as an abbreviation of one of `names`."""
    name = a[2:].split("=", 1)[0]
    return a.startswith("--") and len(name) >= 2 and any(n.startswith(name) for n in names)


def push_remote(cwd):
    """The remote a push without one goes to: branch.<b>.pushRemote, then remote.pushDefault, then origin."""
    if "$" in cwd:
        return "origin"
    branch = current_branch(cwd)
    by_branch = git(cwd, "config", "--get", f"branch.{branch}.pushRemote") if branch else ""
    return by_branch or git(cwd, "config", "--get", "remote.pushDefault") or "origin"


def check_push(args, cwd, env_config, env):
    if any(k.startswith(("remote.", "push.", "branch.")) for k in env_config):
        raise Deny("`git -c remote.*`, `push.*` or `branch.*` with push is not allowed. Push a step branch by name.")
    if any(k.startswith("GIT_CONFIG") or k in PUSH_ENV_BANNED for k in env):
        raise Deny("`GIT_CONFIG_*`, `GIT_DIR`, `GIT_WORK_TREE`, `HOME` or `XDG_CONFIG_HOME` with push is not allowed. "
                   "Push a step branch by name.")
    positional, i, deleting, repo = [], 0, False, None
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
        if a == "--repo" or a.startswith("--repo="):
            repo = a.split("=", 1)[1] if "=" in a else (args[i + 1] if i + 1 < len(args) else "")
            i += 1 if "=" in a else 2
            continue
        if a in ("-o", "--push-option", "--receive-pack", "--exec"):
            i += 2
            continue
        if not a.startswith("-"):
            positional.append(a)
        i += 1
    # With --repo every positional word may be a refspec, so check them all.
    refspecs = positional if repo else positional[1:]
    remote = repo or (positional[0] if positional else push_remote(cwd))
    if "$" not in cwd and git(cwd, "config", "--get-all", f"remote.{remote}.push"):
        raise Deny(f"`remote.{remote}.push` is set in this repository, so git decides the target branch. "
                   "Remove it, then push a step branch by name.")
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
            raise Deny(f"pushing to or deleting `{target}` is not allowed. Changes reach main only through a merged pull request (CLAUDE.md).")
    if not refspecs:
        if deleting:
            raise Deny("`git push --delete` needs an explicit branch.")
        branch = current_branch(cwd)
        if branch is None or branch in PROTECTED:
            raise Deny(f"`git push` from branch `{branch or 'unknown'}` would push to a protected branch. Push a step branch by name (CLAUDE.md).")
        upstream = re.sub(r"^refs/heads/", "", git(cwd, "config", "--get", f"branch.{branch}.merge"))
        if upstream in PROTECTED or git(cwd, "config", "--get", "push.default") == "matching":
            raise Deny(f"`git push` from `{branch}` could reach a protected branch through its upstream or push.default. "
                       "Push a step branch by name.")


def ask_github(number):
    """The commit on main now, and what GitHub says about the pull request."""
    query = ('{repository(owner:"balvexrider",name:"remote-desktop"){ref(qualifiedName:"refs/heads/main"){target{oid}}'
             'pullRequest(number:%s){state isDraft isCrossRepository baseRefName headRefOid body '
             'commits(last:1){nodes{commit{statusCheckRollup{state}}}}}}}' % number)
    why = "gh could not run or took too long"
    try:
        r = subprocess.run(["gh", "api", "graphql", "-f", "query=" + query], capture_output=True, text=True, timeout=8)
        why = (r.stderr.strip().splitlines() or ["no usable answer"])[0]
        if r.returncode:
            raise ValueError
        repo = json.loads(r.stdout)["data"]["repository"]
        return repo["ref"]["target"]["oid"], dict(repo["pullRequest"])
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        raise Deny(f"pull request {number} could not be read from GitHub ({ascii(why)[:200]}). Check the number, the connection, "
                   "the login and the rate limit, then try again.")


def same_as_main(cwd, main, name):
    """True when the running guard file `name` is the one in commit `main`."""
    live = git(cwd, "hash-object", "--no-filters", os.path.join(LIVE, name))
    return bool(live) and live == git(cwd, "rev-parse", "-q", "--verify", f"{main}:.claude/{name}")


def check_merge(number, sha, cwd, helper):
    """The lead's squash merge of a judged commit that changes no safety file (ADR 0002)."""
    if helper:
        raise Deny("helper agents never merge. Only the lead session does (ADR 0002).")
    changed = [k for k in MERGE_ENV if os.environ.get(k)]
    if changed:
        raise Deny(f"a merge with {changed[0]} set in the session cannot be checked.")
    if in_review(".", cwd):
        raise Deny("merges do not run from a review worktree.")
    main, pr = ask_github(number)
    if not commit_of(cwd, main):
        raise Deny("the local copy of main is out of date. Run `git fetch origin`, then try again.")
    if not (same_as_main(cwd, main, "hooks/guard.py") and same_as_main(cwd, main, "settings.json")):
        raise Deny("the running guard or its settings differ from main. Merge from a session in the main checkout, brought up to date.")
    body = VERDICT_HIDDEN.sub("", (pr["body"] or "").replace("\r", ""))
    verdict = len(VERDICT_HEADING.findall(body)) == 1 and VERDICT_PASS.search(body)
    checks = pr["commits"]["nodes"][-1]["commit"]["statusCheckRollup"]
    for ok, why in (
        (pr["state"] == "OPEN", "it is not open"),
        (not pr["isDraft"], "it is still a draft"),
        (not pr["isCrossRepository"], "it comes from a fork"),
        (pr["baseRefName"] == "main", "it does not target `main`"),
        (pr["headRefOid"] == sha, "its head is another commit"),
        (verdict and sha.startswith(verdict.group(1)),
         f"its description must have one `## Judge verdict` heading, and the first line under it must be `PASS at {sha[:7]}`"),
        (checks is None or checks["state"] == "SUCCESS", "its checks are not green"),
    ):
        if not ok:
            raise Deny(f"pull request {number} cannot be merged: {why} (ADR 0002).")
    # What the branch changes, and what the merge changes on main. They differ when main has moved a file.
    result = git(cwd, "merge-tree", "--write-tree", main, sha).split("\n")
    # merge-tree prints the hash of the merged tree. More lines after it mean a conflict.
    for revs in ((f"{main}...{sha}",), (main, result[0])):
        diff = run_git(cwd, "diff", "--name-only", "--no-renames", "--no-relative", "--ignore-submodules=none", "-z", *revs)
        paths = [p for p in diff.stdout.split("\0") if p]
        locked = [p for p in paths if OWNER_MERGES.search(p)]
        if diff.returncode or not paths or len(result) > 1 and not locked:
            raise Deny("the changes in this commit cannot be read, or they conflict with main. Run `git fetch origin` and check the hash.")
        if locked:
            raise Deny(f"this pull request changes {ascii(locked[0])}. The owner merges changes to the files that "
                       "define the guard, the rules and the checks (ADR 0002).")


def check_text(command):
    """A second barrier that does not depend on parsing: a command that mentions a merge, or the file with the login of gh."""
    text = re.sub(r"[\"'\\]", "", command.replace("\\\n", " "))
    if re.search(r"github\.com\S*/pulls/[^/\s]+/merge\b", text, re.I):
        raise Deny("merging through the API is not allowed (ADR 0002).")
    if re.search(r"\bgh[\w.-]*\}?/hosts\.yml", text, re.I):
        raise Deny("the file that holds the login of `gh` is never read, copied or sent (ADR 0002).")
    if not re.search(r"\bgh\b", text, re.I):
        return
    if re.search(r"mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest|mergeBranch|pulls/[^/\s]+/merge\b", text, re.I):
        raise Deny("merging through the API is not allowed (ADR 0002).")
    if re.search(r"\bpr([ \t]+-\S+([ \t]+[^\s-]\S*)?){0,8}[ \t]+merge\b", text, re.I):
        raise Deny(f"a merge must be exactly `{MERGE_TEXT}`, with the pull request number and the full hash of the judged "
                   "commit, and nothing before or after it. To write about merging, put the text in a file. To search for it, "
                   "leave out `gh`.")


def gh_api(args):
    """The method, endpoint and body fields of a `gh api` call."""
    method, endpoint, fields, i = "", None, False, 0
    while i < len(args):
        a, name, value = args[i], None, None
        if a.startswith("--"):
            name, eq, value = a.partition("=")
            if name in GH_API_VALUE_LONG and not eq:
                i += 1
                value = args[i] if i < len(args) else ""
        elif a.startswith("-") and len(a) > 1:
            at = next((j for j, c in enumerate(a[1:], 1) if c in GH_API_VALUE_SHORT), None)
            if at:
                name, value = "-" + a[at], a[at + 1:].removeprefix("=")
                if not value:
                    i += 1
                    value = args[i] if i < len(args) else ""
        elif a.startswith("$"):
            raise Deny("a `gh api` call with a word from a variable or substitution cannot be checked. Write it out.")
        elif endpoint is None:
            endpoint = a
        if name in ("-H", "--header") and "override" in value.lower():
            raise Deny("a `gh api` call that overrides its method cannot be checked (ADR 0002).")
        if name in ("-X", "--method"):
            method = value.upper()
        fields = fields or name in ("-f", "-F", "--field", "--raw-field", "--input")
        i += 1
    endpoint = re.sub(r"^(https?://[^/]+)?/*", "", endpoint or "").split("?")[0]
    if re.search(r"(^|/)\.\.(/|$)|%2e", endpoint, re.I):
        raise Deny("a `gh api` path with `..` cannot be checked. Write the real path.")
    return method or ("POST" if fields else "GET"), endpoint


def check_gh(words):
    rest, i = [], 1
    while i < len(words):
        if words[i] in ("-R", "--repo", "--hostname"):
            i += 2
            continue
        if not words[i].startswith(("--repo=", "--hostname=")) and not (words[i].startswith("-R") and "api" not in rest[:1]):
            rest.append(words[i])
        i += 1
    if not rest or rest[0] in ("--version", "version", "--help", "help", "status", "search"):
        return
    if any("$" in w for w in rest[:2]) and rest[0] != "api":
        raise Deny("a `gh` subcommand given by a variable or substitution cannot be checked. Write it out.")
    if rest[0] != "api":
        if rest[0] not in GH_ALLOWED or len(rest) > 1 and rest[1] not in GH_ALLOWED[rest[0]] | {"--help", "-h"}:
            raise Deny(f"`gh {' '.join(rest[:2])}` is not on the guard's list. Only the owner approves, releases and changes "
                       "settings, and the lead merges only with the exact command in ADR 0002.")
        if any(w.startswith("--delete-last") for w in rest):
            raise Deny("comments are not deleted, because they are evidence (ADR 0002).")
        if rest[0] == "auth" and not set(rest[2:]) <= {"--active", "-a"}:
            raise Deny("`gh auth status` takes only `--active` here, because other options can print the token (CLAUDE.md).")
        return
    method, endpoint = gh_api(rest[1:])
    body = " ".join(rest)
    if endpoint == "graphql":
        if any("=@" in w or w == "--input" or w.startswith("--input=") for w in rest) or "$" in body:
            raise Deny("GraphQL queries from a file, a variable or a substitution cannot be checked. Pass the query inline.")
        if re.search(r"\bmutation\b", GH_RESOLVE.sub("", body), re.I):
            raise Deny("GraphQL mutations are not allowed, except resolving one review thread. Use a listed `gh` command.")
    elif method != "GET" and (not GH_API_WRITES.fullmatch(endpoint) or method == "DELETE" and "/comments/" in endpoint):
        raise Deny(f"`gh api {method} {endpoint}` is not on the guard's list. Agents write only to issues, pull requests, labels "
                   "and milestones through the API, and delete no comments (ADR 0002).")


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
        return all(a in JUST_READ for a in args) and bool(args)  # options too, such as --fmt and --justfile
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
GIT_CONFIG_INCLUDE_KEY = re.compile(r"^include(if)?\.")
GIT_CONFIG_VALUE_OPTS = {"-f", "--file", "--blob", "--type", "--default", "--comment"}
COMMIT_VALUE_OPTS = {"--message", "--file", "--reuse-message", "--reedit-message", "--fixup", "--squash", "--author", "--date",
                     "--template", "--cleanup", "--trailer", "--pathspec-from-file"}
GIT_REF_MOVERS = {"checkout", "switch", "reset", "merge", "rebase", "read-tree", "cherry-pick", "revert", "pull"}
PULL_VALUE_OPTS = {"--depth", "--deepen", "--shallow-since", "--shallow-exclude", "-X", "--strategy-option", "-s",
                   "--strategy", "-o", "--server-option", "--upload-pack", "-j", "--jobs", "--negotiation-tip"}
GIT_PATCH_READ = {"--check", "--stat", "--numstat", "--summary", "--abort", "--skip", "--quit", "--show-current-patch"}
GUARD_PATHSPECS = (":/.claude/hooks", ":/.claude/settings.json")
GUARD_REL = (".claude", ".claude/hooks/guard.py", ".claude/settings.json")
GIT_CONFIG_FILE = re.compile(r"/\.git/(worktrees/[^/]+/)?config(\.[^/]*)?$", re.I)
GIT_FOLDER = re.compile(r"/\.git(/worktrees/[^/]+)?$", re.I)  # a file put into it can be the config
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "source", "."}
SHELL_PIPE = re.compile(r"\|\s*\"\s*(ba|z|da|k)?sh\b")


def inline_git_or_gh(code):
    """True when inline code names git then push, or gh then merge, review, release or api, or pipes into a shell.
    One pass over the words, so the time stays linear."""
    words = re.findall(r"[A-Za-z]+", code)
    def later(first, seconds):
        i = next((k for k, w in enumerate(words) if w == first), None)
        return i is not None and any(w in seconds for w in words[i + 1:])
    return later("git", {"push"}) or later("gh", {"merge", "review", "release", "releases", "api"}) or bool(SHELL_PIPE.search(code))


HTTP_READ = re.compile(  # options of curl that only read, and take no value
    r"-[#46fgIikLNOqsSv]+|--(compressed|fail|globoff|head|include|location|progress-bar|remote-name|show-error|silent|tlsv1\.[0-3]|verbose|version|help)")
HTTP_READ_VALUE = re.compile(  # the same, with a value in the next word
    r"-[#46fgIikLNOqsSv]*[Amow]|--(connect-timeout|max-time|output|proto|retry|retry-delay|user-agent|write-out)")
HTTP_READ_HEADER = re.compile(r"(accept|user-agent|x-github-api-version):", re.I)


def http_reads(args):
    """True when a curl call has only options that are known to read, and carries no login."""
    left = iter(args)
    for a in left:
        if HTTP_READ_VALUE.fullmatch(a):
            next(left, None)
        elif a in ("-H", "--header"):
            if not HTTP_READ_HEADER.match(next(left, "")):
                return False
        elif not HTTP_READ.fullmatch(a) and (a.startswith(("-", "$")) or "@" in a):
            return False
    return True


OUTPUT_OPTION = {"curl": re.compile(r"(?:--output(?:-dir)?=?|-[a-zA-Z0-9#]*?o)(.*)"),
                 "wget": re.compile(r"(?:--output-document=?|--directory-prefix=?|-[a-zA-Z0-9]*?[OP])(.*)")}
OWN_NAME = re.compile(r"--remote-n|--output-doc|-[a-zA-Z0-9#]*O")  # curl saves under the name in the address with -O, wget without it
TARGET_OPTION = re.compile(r"(?:--t[a-z-]*(?:=|$)|-[A-Za-z]*?t)(.*)")  # -t DIR, -rt DIR, -tDIR and --target-dir=DIR
INLINE_FLAGS = {"python3": "c", "python": "c", "node": "e", "ruby": "e", "perl": "eE"}


def inline_code(cmd, args):
    """True when an interpreter gets its code on the command line: -c, -Bc, -c'...', --eval and the like."""
    letters = INLINE_FLAGS.get(cmd, "")
    if cmd == "node" and any(a in ("--eval", "--print", "-p") or a.startswith(("--eval=", "--print=")) for a in args):
        return True
    return bool(letters) and any(a.startswith("-") and not a.startswith("--") and any(c in a[1:] for c in letters)
                                 for a in args)


def awk_code(args):
    """The text to scan for an awk call: only the program, unless it runs commands from its
    arguments (system, pipes, getline) or takes program text from --source, --exec or -e."""
    program = awk_program(args)
    if re.search(r"system|\||getline", program) or any(a.startswith(("--source", "--exec", "-e")) for a in args):
        return " ".join(args)
    return program


def awk_program(args):
    """The program text of an awk call (not its input files), or "" when it comes from -f."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-f" or a.startswith("-f"):
            return ""
        if a in ("-F", "-v"):
            i += 2
            continue
        if not a.startswith("-"):
            return a
        i += 1
    return ""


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
    positional, i = [], 0
    while i < len(opts):
        if opts[i] in GIT_CONFIG_VALUE_OPTS:
            i += 2
            continue
        if not opts[i].startswith("-"):
            positional.append(opts[i].lower())
        i += 1
    if positional[:1] in (["get"], ["list"]) or any(a in GIT_CONFIG_READ for a in opts):
        return None
    if positional[:1] in (["set"], ["unset"]):
        return positional[1] if len(positional) > 1 else None
    if "--unset" in opts or "--unset-all" in opts:
        return positional[0] if positional else None
    return positional[0] if len(positional) > 1 else None


def skips_hook(args):
    """True when these options of `git commit` leave out the pre-commit hook. Git accepts --no-ver for --no-verify."""
    i = 0
    while i < len(args) and args[i] != "--":
        if re.match(r"-[^-mFCctSu]*n|--no-v(?!erb)", args[i]):
            return True
        # The next word is the value, as in -am "-n".
        i += 2 if re.fullmatch(r"-[^-mFCctSu]*[mFCct]", args[i]) or args[i] in COMMIT_VALUE_OPTS else 1
    return False


def turns_hook_off(opts):
    """True when this `git config` call may change core.hooksPath. Only `just setup` sets it, to the main checkout's hook."""
    words = [a.lower() for a in opts]
    if words[:1] == ["edit"] or any(a == "-e" or long_option(a, ("edit",)) for a in words):
        return True
    if any(long_option(a, ("remove-section", "rename-section")) for a in words) or words[:1] in (["remove-section"], ["rename-section"]):
        return "core" in words
    if "core.hookspath" not in words:
        return False
    value = words[words.index("core.hookspath") + 1:]
    removes = "unset" in words or any(long_option(a, ("unset", "unset-all")) for a in words)
    return removes or bool(value)


def live_checkout(path):
    """True when `path` is inside a checkout whose guard is the one that runs (not a worktree under .worktrees/)."""
    if "/.worktrees/" in path + "/" or "$" in path:
        return False
    while True:
        if os.path.exists(os.path.join(path, ".git")):
            return os.path.isdir(os.path.join(path, ".claude", "hooks"))
        parent = os.path.dirname(path)
        if parent == path:
            return False
        path = parent


def guard_differs(gcwd, *revs):
    return run_git(gcwd, "diff", "--quiet", "--no-ext-diff", *revs, "--", *GUARD_PATHSPECS).returncode != 0


def pull_is_safe(gcwd, args):
    """Only `git pull [origin [main]]` while on main: it brings in what was merged."""
    positional, i = [], 0
    while i < len(args):
        if args[i] in PULL_VALUE_OPTS:
            i += 2
            continue
        if not args[i].startswith("-"):
            positional.append(args[i])
        i += 1
    if positional == ["origin", "main"]:
        return True
    return positional in ([], ["origin"]) and current_branch(gcwd) in PROTECTED


def swaps_guard(gcwd, rest):
    """True when a git command in a live checkout would change the guard.
    The commit at origin/main is exempt: check_merge refuses changes to the guard,
    so only the owner's merges change it there."""
    if not live_checkout(gcwd):
        return False
    sub = rest[0]
    args = rest[1:rest.index("--")] if "--" in rest else rest[1:]
    if sub == "pull":
        return not pull_is_safe(gcwd, args)
    upstream = commit_of(gcwd, "refs/remotes/origin/main")
    refs = [a.split("=", 1)[1] if a.startswith(("--onto=", "--source=")) else a for a in args]
    refs = ["@{-1}" if r == "-" else r for r in refs if r == "-" or not r.startswith("-")]
    if len(refs) > 8:
        return True  # more refs than the guard checks in time: deny rather than skip
    for ref in refs:
        if sub in ("cherry-pick", "revert"):
            lo, dots, hi = ref.partition("..")
            hi = commit_of(gcwd, hi.lstrip(".") or "HEAD") if dots else commit_of(gcwd, ref)
            if hi and guard_differs(gcwd, (commit_of(gcwd, lo or "HEAD") if dots else hi + "^"), hi):
                return True
            continue
        sha = commit_of(gcwd, ref)
        if sha and sha != upstream and guard_differs(gcwd, sha):
            return True
    return False


def covers_guard(arg):
    """True for a pathspec that reaches the guard from the top of the checkout: magic such as :/ or a glob."""
    if arg.startswith(":"):
        return True
    return any(c in arg for c in "*?[") and any(fnmatch.fnmatch(g, arg) for g in GUARD_REL)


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


class Changed(str):
    """The value of a variable that changes within one command. It reads as unknown, because which value
    counts is not certain, and it remembers the `last` one, which check_words tries as well. decide() then
    reads the whole command again with `plain` set, where each variable simply has its last assigned value."""
    plain = used = False

    def __new__(cls, last):
        cls.used = True
        if len(last) > MAX_COMMAND:  # such as X+=$X many times over
            raise Deny("a variable in this command grows too long to be checked.")
        if cls.plain:
            return str(last)
        value = super().__new__(cls, SUB)
        value.last = last
        return value


def take_assignments(words, env):
    while words and ASSIGNMENT.match(words[0]):
        k, v = words[0].split("=", 1)
        name = re.match(r"\w+", k).group()
        old = env.get(name, "")
        if k.endswith("+"):
            v = Changed(getattr(old, "last", old) + v)
        elif env.get(name, v) != v:
            v = Changed(v)
        env[name] = v
        words = words[1:]
    return words


EDIT_OPTIONS = {"--fix", "--write", "--in-place", "--inplace"}


def command_name(word):
    """The command a word runs. Homebrew installs the GNU tools with a g in front, such as gsed."""
    name = os.path.basename(word).lower()  # this file system ignores case, so GH runs gh
    return name[1:] if name[:1] == "g" and name[1:] in GNU_TOOLS else name


def can_change_files(words, cwd):
    """True for a command that writes, moves or removes files, or edits the files it is given."""
    cmd, args = command_name(words[0]), words[1:]
    if cmd in ("perl", "ruby"):  # -i, -pi or -i.bak, but not -MList::Util
        return any(re.match(r"-[0-9acln-psuwWXx]*i", a) for a in args)
    return (cmd in WRITERS or bool(EDIT_OPTIONS & set(args)) or cmd == "yq" and "-i" in args
            or cmd == "sed" and not review_allows("sed", words, cwd))


def set_variables(cmd, args, cwd, env):
    """Follows commands that set variables, such as `read X`, `local X=a`, `printf -v X a` and `for X in a b`."""
    if cmd in ("for", "foreach", "select"):
        values = args[2:]
        risky = (v for v in values if guard_file(v, cwd) or secret_name(v))
        if args:  # one risky value is enough to refuse the loop
            env[args[0]] = Changed(next(risky, " ".join(values).replace(SUB, LIST)))
        return
    if cmd in ("printf", "print"):  # only the name after -v
        args = [a[2:] or b for a, b in zip(args, args[1:] + [""]) if a.startswith("-v")]
    for a in args:
        name, _, value = a.partition("=")
        old = env.get(name, os.environ.get(name))
        if old is not None:
            env[name] = Changed(value or getattr(old, "last", old))
        elif value:
            env[name] = value


def env_split_string(words):
    """For `env -S value`, `-Svalue` or `--split-string=value`: (value, words used). Otherwise None."""
    a = words[0]
    if a.startswith("--split-string="):
        return a.split("=", 1)[1], 1
    if a in ("-S", "--split-string"):
        return (words[1] if len(words) > 1 else ""), 2
    if a.startswith("-S"):
        return a[2:], 1
    return None


def unwrap(words, cwd, env, results, depth):
    """Strip shell keywords and commands that run another command, with their options,
    so the command that really runs is the one checked."""
    while words:
        w = command_name(words[0])
        if w == "function":
            words = words[words.index("{") + 1:] if "{" in words else words[2:]
        elif w in KEYWORDS or w == "export":
            words = take_assignments(words[1:], env)
        elif w == "env":
            words = words[1:]
            while words and (words[0].startswith("-") or ASSIGNMENT.match(words[0])):
                a = words[0]
                split = env_split_string(words)
                if split:
                    value, used = split  # env -S runs its value as a command line: check it as one
                    check_command(value, cwd, dict(env), results, depth + 1)
                    words = words[used:]
                    continue
                if ASSIGNMENT.match(a):
                    words = take_assignments(words, env)
                    continue
                words = words[2:] if a in ("-u", "-C", "--unset", "--chdir") else words[1:]
        elif w in WRAPPER_VALUE_OPTS:
            takes = WRAPPER_VALUE_OPTS[w]
            words = take_assignments(words[1:], env)
            while words and (words[0].startswith("-") or re.match(r"^\d", words[0])):
                words = words[2:] if words[0] in takes else words[1:]
            words = take_assignments(words, env)
        elif w == "script":
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[2:] if words[0] in ("-t", "-T", "-F") else words[1:]
            words = words[1:]  # the typescript file
        elif w == "xargs":
            words = words[1:]
            while words and words[0].startswith("-"):
                option = XARGS_OPTION.fullmatch(words[0])
                if not option:
                    raise Deny(f"`xargs {words[0]}` is not an option the guard knows, so the command cannot be checked. Use the short options.")
                words = words[2:] if option.group(1) else words[1:]
            words = unwrap(words, cwd, env, results, depth)
            if words and command_name(words[0]) == "git" and "push" in words:
                raise Deny("`xargs git push` is not allowed: the target branch cannot be checked.")
            if words and command_name(words[0]) == "gh" and {"api", "comment"} & set(words[1:3]):
                raise Deny("`xargs` adds options to this `gh` call, so it cannot be checked. Write each call out.")
            fixed = {"git": 1, "gh": 2}.get(command_name(words[0]), 0) if words else 0
            if fixed and (len(words) <= fixed or any(w.startswith("-") for w in words[1:fixed + 1])):
                raise Deny("`xargs` would choose the subcommand, so it cannot be checked. Write the subcommand out.")
            if words and beside_guard(cwd) and can_change_files(words, cwd):
                raise Deny("`xargs` with a command that changes files could reach the live guard. Do this in a step worktree.")
            if words and command_name(words[0]) in SHELLS | {"eval"}:
                raise Deny("`xargs` into a shell cannot be checked. Run the commands directly.")
        else:
            break
    return words


def check_words(words, targets, cwd, env, results, depth):
    changed = {k: v.last for k, v in env.items() if isinstance(v, Changed)}
    if changed and any(BARE in w or "$" in w for w in words + targets):
        check_words(words, targets, cwd, {**env, **changed}, [], depth)
    listed = any(w.startswith(SUB) for w in words)
    words = [w for word in words for w in expand(word, env)]
    targets = [t.replace(LITERAL, "$") for target in targets for t in expand(target, env)]
    marked = unwrap(take_assignments(words, env), cwd, env, results, depth)
    words = [w.replace(LITERAL, "$") for w in marked]

    reviewing = in_review(".", cwd) or "$" in cwd
    for t in targets:
        if secret_name(t):
            raise Deny(f"writing to `{t}` looks like a secret or key file. Agents never write secrets (CLAUDE.md).")
        if guard_file(t, cwd):
            raise Deny("the guard (.claude/settings*.json, .claude/hooks/) can only change in a step worktree through a reviewed pull request.")
        if GIT_CONFIG_FILE.search(resolve(t, cwd)):
            raise Deny("writing git config files directly is not allowed. They can redirect pushes.")
        if (reviewing or in_review(t, cwd)) and (in_review(t, cwd) or not resolve(t, cwd).startswith(SAFE_REDIRECT)):
            raise Deny("no file writes in a review worktree. Reviewers report findings and never change files (CLAUDE.md).")
    if not words:
        return cwd

    cmd = command_name(words[0])
    args = words[1:]
    if "$" in words[0]:
        raise Deny(f"the command `{words[0]}` is given by a variable or substitution and cannot be checked. Write it out.")
    if cmd.startswith("-"):
        raise Deny(f"`{words[0]}` is an option, not a command, so the command cannot be checked. Write the command out.")

    # Such as =gh, {gh,release} and g[h]. The two lengths spare `[ ... ]`, `[[ ... ]]` and case patterns such as *.md).
    if len(words[0]) > 2 and (words[0][0] == "=" or "{" in words[0] or len(words) > 1 and re.search(r"[\[*?]", words[0])):
        raise Deny(f"the shell turns `{words[0]}` into another command, so it cannot be checked. Write the command out.")

    if cmd in ("cd", "pushd"):
        dest = args[0] if args else os.path.expanduser("~")
        return UNKNOWN_FOLDER if "$" in dest else resolve(dest, cwd)

    if cmd in SHELLS:
        i = next((k for k, a in enumerate(args) if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", a)), None)
        if i is not None:
            script = next((a for a in args[i + 1:] if not a.startswith("-")), None)
            if script is not None:
                check_command(script, cwd, dict(env), results, depth + 1)
            return cwd
        script = next((a for a in args if not a.startswith(("-", "+"))), None)
        if script is not None and (script in ("/dev/stdin", "-") or "$" in script):
            raise Deny(f"`{cmd} {script}` reads commands that cannot be checked. Use a script file.")
        has_script = script is not None
        stdin_flag = any(short_flag(a, "s") or short_flag(a, "i") for a in args)
        info_only = any(a in ("--version", "--help") for a in args)
        if (stdin_flag or not has_script) and not info_only:
            raise Deny(f"`{cmd}` reading commands from standard input or a heredoc cannot be checked. Use `{cmd} -c '...'` or a script file.")
    if cmd == "find":
        leading = itertools.takewhile(lambda w: not w.startswith("-") or re.fullmatch(r"-[DEHLPXdfsx]+|-O\d|--", w), args)
        roots = [w for w in leading if not w.startswith("-")] or ["."]  # options can stand before and between the folders
        reaches = any(guard_file(r, cwd) or above_guard(r, cwd) or "$" in r and beside_guard(cwd) for r in roots)
        changes = "-delete" in args
        for k, a in enumerate(args):
            if a in ("-exec", "-execdir", "-ok", "-okdir"):
                inner = list(itertools.takewhile(lambda w: w not in (";", "\\;", "+"), args[k + 1:]))
                if inner:
                    check_words(inner, [], cwd, dict(env), results, depth + 1)
                    real = unwrap(inner, cwd, dict(env), [], depth)
                    changes = changes or bool(real) and (command_name(real[0]) in SHELLS or can_change_files(real, cwd))
        if changes and reaches:
            raise Deny("`find` with a command that changes files could reach the live guard. Do this in a step worktree.")
    if cmd in SETS_VARIABLES and not Changed.plain:
        set_variables(cmd, args, cwd, env)
    if cmd == "trap":
        check_command(next((a for a in args if not a.startswith("-")), ""), cwd, dict(env), results, depth + 1)
    if cmd == "eval":
        if any("$" in a for a in args):
            raise Deny("`eval` of a variable or substitution cannot be checked. Run the command directly.")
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
                    gcwd = UNKNOWN_FOLDER if "$" in val else resolve(val, gcwd)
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
        if sub == "replace" or sub.startswith("credential"):
            raise Deny(f"`git {sub}` is not allowed. It hides commits or reads the stored login.")
        if "$" in sub or "{" in sub:
            raise Deny("a git subcommand given by a variable, substitution or braces cannot be checked. Write it out.")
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
        if key and GIT_CONFIG_INCLUDE_KEY.match(key):
            raise Deny(f"setting `{key}` pulls in config that cannot be checked. Set the keys directly.")
        if key and GIT_CONFIG_PUSH_KEY.match(key):
            raise Deny(f"setting `{key}` changes where pushes go. Push a step branch by name (CLAUDE.md).")
        if "core.hookspath" in config or sub == "config" and turns_hook_off(rest[1:]) \
                or sub == "commit" and (skips_hook(rest[1:]) or any(k.startswith("GIT_CONFIG") for k in env)
                                        or any(GIT_CONFIG_INCLUDE_KEY.match(k) for k in config)):
            raise Deny("this would switch off or skip the pre-commit hook, which checks format, lint and secrets. "
                       "Fix what it reports, or tell the owner when the hook itself is wrong. `just setup` turns it on.")
        if sub in ("send-pack", "http-push"):
            raise Deny(f"`git {sub}` is not allowed. Use `git push` with a step branch by name.")
        if sub in GIT_REF_MOVERS and swaps_guard(gcwd, rest):
            raise Deny(f"`git {sub}` here would replace the live guard (.claude/hooks, .claude/settings.json). "
                       "Do this in a step worktree, or move to origin/main.")
        if sub in ("apply", "am") and live_checkout(gcwd) and not any(a in GIT_PATCH_READ for a in rest[1:]):
            raise Deny(f"`git {sub}` in the main checkout can change the live guard. Apply patches in a step worktree.")
        if sub == "stash" and {"pop", "apply", "branch"} & set(rest[1:2]) and live_checkout(gcwd):
            raise Deny("worktrees share one stash, so this could bring an unreviewed guard into the main checkout. Do it in a step worktree.")
        paths = [a for a in rest[1:] if not a.startswith("-")]
        if sub in ("checkout", "restore", "rm", "mv", "reset", "apply", "am", "stash") and (
                any(guard_file(a, gcwd) for a in paths if "/" in a or a.startswith("."))
                or (live_checkout(gcwd) and any(covers_guard(a) for a in paths))):
            raise Deny("the guard (.claude/settings*.json, .claude/hooks/) can only change in a step worktree through a reviewed pull request.")
        if sub == "push":
            check_push(rest[1:], gitdir or gcwd, config, env)
        if sub == "commit":
            results.append(note(
                "Reminder from the repository guard: run `just check` and confirm it passes before this commit "
                "(development guide 2.6)."))
        return cwd

    if cmd == "gh":
        check_gh(marked)
        if "download" in args:
            options = [(i, a, re.match(r"(--dir|--output)(=|$)|-[DO]", a)) for i, a in enumerate(args)]
            dests = [a[option.end():].removeprefix("=") or "".join(args[i + 1:i + 2]) for i, a, option in options if option]
            for dest in dests or ["."]:
                if guard_file(dest, cwd) or secret_name(dest) or "$" in dest and live_checkout(cwd):
                    raise Deny(f"downloading to `{dest}` could replace the guard or write a secret. Give a folder under /tmp.")
        if touches_review and tuple(args[:2]) not in GH_READ:
            raise Deny("only read-only `gh` commands (view, diff, checks, list, status) are allowed in a review worktree (CLAUDE.md).")
        return cwd

    if touches_review and not review_allows(cmd, words, cwd):
        raise Deny(f"`{cmd}` is not on the read-and-test list for review worktrees. Reviewers report findings and never change files (CLAUDE.md). "
                   "The lead removes a review worktree with `git worktree remove --force` from the main checkout.")

    if cmd == "just" and touches_review and any(k.startswith("JUST_") for k in env):
        raise Deny("variables of `just` can name another justfile or skip a check, so they are not allowed in a review worktree.")
    if cmd == "security" and any(re.fullmatch(r"find-.*-password|dump-keychain|export", a) for a in args):
        raise Deny("agents never read stored passwords or logins (ADR 0002).")
    if cmd in ("curl", "wget") and "github.com" in " ".join(args).lower() and (cmd == "wget" or not http_reads(marked[1:])):
        raise Deny("only plain reads from GitHub go through `curl`, and none through `wget`. Everything else goes through `gh` (ADR 0002).")
    # Writes outside review worktrees: secrets and the guard itself.
    if can_change_files(words, cwd):
        edits = cmd not in WRITERS
        if beside_guard(cwd) and (edits and any("$" in a for a in marked[1:]) or cmd in ("rm", "mv") and (listed or LIST in args)):
            raise Deny(f"`{cmd}` with names from a variable or substitution could reach the live guard. Do this in a step worktree.")
        dests = [a.removeprefix("of=") for a in args if a and (not a.startswith("-") or a.startswith("of="))]
        to = [m.group(1) for m in map(TARGET_OPTION.match, args) if m]
        if cmd == "mv" or to and cmd in ("cp", "install", "ln"):  # without -t, only the last name is written to
            dests += filter(None, to)
        elif cmd in ("cp", "install", "ln", "rsync"):
            dests = dests[-1:]
        if cmd in ("tar", "unzip"):
            dest = extract_dest(cmd, args)
            dests = [dest] if dest else []
        for d in dests:  # `cp a.md ..` stays allowed: only edits and rm reach down into a folder
            known = d.partition("$")[0]  # the part before a value that is not known
            if guard_file(d, cwd) or ".claude/" in known and guard_file(known, cwd) or (edits or cmd == "rm") and above_guard(d, cwd):
                raise Deny("the guard (.claude/settings*.json, .claude/hooks/) can only change in a step worktree through a reviewed pull request.")
            real = resolve(d, cwd)
            if GIT_CONFIG_FILE.search(real) or cmd in ("cp", "mv", "install", "ln", "rsync", "tar", "unzip") and GIT_FOLDER.search(real):
                raise Deny("writing git config files directly is not allowed. They can redirect pushes and turn the pre-commit hook off.")
        if (edits or cmd in ("cp", "mv", "install", "ln", "tee", "dd")) and any(
                secret_name(d) for d in (dests if edits or cmd in ("tee", "dd") else dests[-1:])):
            raise Deny("writing a file that looks like a secret or key is not allowed (CLAUDE.md).")
    if cmd in ("openssl", "curl", "wget", "ssh-keygen", "rsync"):
        # After -O of curl usually comes the address. Other forms are not read, on purpose (known limits in ADR 0002).
        outs = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-out", "-keyout", "-o", "-O", "--output", "-f")]
        if cmd == "rsync" and args:
            outs.append(args[-1])
        if cmd in OUTPUT_OPTION:  # also -so FILE, -oFILE and --output=FILE
            found = [(OUTPUT_OPTION[cmd].match(a), after) for a, after in zip(args, args[1:] + [""])]
            outs += [m.group(1) or after for m, after in found if m]
            own_name = any(OWN_NAME.match(a) for a in args) == (cmd == "curl")
            if own_name and guard_file("settings.json", cwd):
                raise Deny("a download that chooses its own file name could replace the guard here. Save it under /tmp.")
        if any(secret_name(o) or guard_file(o, cwd) or GIT_CONFIG_FILE.search(resolve(o, cwd)) for o in outs):
            raise Deny("writing a secret, a key, a guard file or a git config file is not allowed (CLAUDE.md).")
    if cmd == "patch" and beside_guard(cwd) and not any(a in ("--dry-run", "-C", "--check") for a in args):
        raise Deny("`patch` can change the live guard from here. Apply patches in a step worktree.")
    inline = inline_code(cmd, args)
    if inline or cmd == "awk":
        code = awk_code(args) if cmd == "awk" else " ".join(args)
        if inline and re.search(r"\.env\b|\.pem\b|\.key\b|id_rsa|id_ed25519|\.claude/(settings|hooks)", code):
            raise Deny("inline scripts that touch secret files or the guard are not allowed.")
        if inline_git_or_gh(code):
            raise Deny("inline code that runs git push, gh api, merge, review or release, or a shell, cannot be checked. "
                       "Run the command directly.")
    if cmd == "parallel" and beside_guard(cwd):  # it fills in the file names itself
        words = " ".join(args).split()
        if any(command_name(w) in SHELLS or can_change_files(words[k:], cwd) for k, w in enumerate(words)):
            raise Deny("`parallel` with a command that changes files could reach the live guard. Do this in a step worktree.")
    if cmd in RUNNERS:  # the command may start at any word
        for k, a in enumerate(args):
            if cmd in ("watch", "flock", "parallel", "tmux") and re.search(r"[^\w./:=@%+,-]", a):  # they give such text to a shell
                check_command(" ".join(args[k:]), cwd, dict(env), results, depth + 1)
            if command_name(a) in WRITERS | SHELLS | {"git", "gh", "sed"} and cmd != "ssh":
                check_words(args[k:], [], cwd, dict(env), results, depth + 1)
    if cmd in RUNNERS and inline_git_or_gh(" ".join(args)):
        raise Deny(f"`{cmd}` with git push, or gh api, merge, review or release, cannot be checked. Run the command directly.")
    return cwd


def check_command(command, cwd, env, results, depth=0):
    command = command.replace(LITERAL, "$")
    if depth > 5:
        raise Deny("command nesting is too deep to check.")
    if secret_content(command):
        raise Deny("the command contains what looks like a private key, token or password. Secrets are never handled by agents (CLAUDE.md).")
    try:
        tokens, bodies, _ = read_shell(command)
    except (UnicodeDecodeError, RecursionError):
        raise unmatched()
    for sub in bodies:
        check_command(sub, cwd, dict(env), results, depth + 1)
    for words, targets in segments(tokens):
        cwd = check_words(words, targets, cwd, env, results, depth)


def check_write(tool_input, cwd):
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if path and in_review(path, cwd):
        raise Deny("no file writes in a review worktree. Reviewers report findings and never change files (CLAUDE.md).")
    if path and guard_file(path, cwd):
        raise Deny("the guard (.claude/settings*.json, .claude/hooks/) can only change in a step worktree through a reviewed pull request.")
    if path and GIT_CONFIG_FILE.search(resolve(path, cwd)):
        raise Deny("writing git config files directly is not allowed. They can redirect pushes.")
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
        if tool == "PowerShell":  # settings.json does not send it here yet (ADR 0002, known limits)
            raise Deny("PowerShell commands cannot be checked yet. Use the Bash tool.")
        if tool == "Bash" or isinstance(tool_input.get("command"), str):  # any tool that runs a shell command
            command = tool_input.get("command", "")
            if len(command) > MAX_COMMAND:
                raise Deny("commands over 64 KB cannot be checked in time. Put the content in a file and run a short command.")
            exact = MERGE_FORM.fullmatch(command.strip())
            if exact:
                check_merge(*exact.groups(), cwd, bool(payload.get("agent_id") or payload.get("agent_type")))
                return None
            check_text(command)
            Changed.plain = Changed.used = False
            check_command(command, cwd, {}, results)
            if Changed.used:
                Changed.plain = True
                check_command(command, cwd, {}, [])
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
