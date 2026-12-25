#!/usr/bin/env python3
"""The local checks that need more than one command. The justfile runs them.

Run: python3 -B tools/checks.py tools|manifests|geiger|staged|deps [--only deny|audit|unused]|secrets [--staged]

Every check fails closed: what it cannot read or finds empty is a failure.
"""

import contextlib
import glob
import json
import os
import re
import signal
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Name, the command as the recipes call the tool, and the pinned version.
TOOLS = (
    ("rustc", ("rustc", "--version"), "1.101.0"),
    ("just", ("just", "--version"), "1.60.0"),
    ("cargo-deny", ("cargo", "deny", "--version"), "0.22.3"),
    ("cargo-audit", ("cargo", "audit", "--version"), "0.23.0"),
    ("cargo-machete", ("cargo", "machete", "--version"), "0.10.1"),
    ("cargo-llvm-cov", ("cargo", "llvm-cov", "--version"), "0.9.4"),
    ("shfmt", ("shfmt", "--version"), "3.15.0"),
    ("shellcheck", ("shellcheck", "--version"), "0.12.0"),
    ("cargo-geiger", ("cargo", "geiger", "--version"), "0.14.0"),
    ("gitleaks", ("gitleaks", "version"), "8.30.1"),
)

# A whole version number, so that 1.2.3-nightly does not pass for 1.2.3.
VERSION = re.compile(r"(?<![\w.])v?(\d+\.\d+\.\d+)(?![\w.+-])")

# The keys a Cargo.toml of ours may have. A list of forbidden switches is never complete, so
# everything else is refused: a table for a target, `lints`, `metadata` and every `auto` key.
DEPENDENCY_TABLES = ("dependencies", "dev-dependencies", "build-dependencies")
TOP_KEYS = ("package", "workspace", *DEPENDENCY_TABLES, "target", "features", "profile")
KEYS = {
    "package": ("name", "version", "edition", "publish", "license-file", "description"),
    "workspace": ("members", "exclude", "resolver", "dependencies"),
    # The other profiles could switch off the debug assertions and overflow checks of the tests.
    "profile": ("release",),
}


NO_SPIKES = "no spikes/*/Cargo.toml found"
# The recipe `lint` in the justfile skips it too.
MACOS_ONLY = "spikes/stream-spike/Cargo.toml"

# In seconds, for each run of a tool of `deps` or `secrets`. cargo audit retries an unreachable index
# for ever, holding Cargo's lock. A first download of the advisory database took over five minutes on
# a slow line, so the limit is three times that.
TOOL_LIMIT = 15 * 60


# Set for every scan, because gitleaks reads what git prints, and succeeds when it cannot.
GIT_SETTINGS = {
    "color.diff": "false",  # It finds nothing in coloured changes.
    "core.safecrlf": "false",  # It stops at any warning, such as one about line endings.
}
# By itself gitleaks leaves out the changes made in a merge and those from a link to a file. The
# other options overrule settings and attributes of git that hide changes.
HISTORY = "--all --root --diff-merges=first-parent --text --no-textconv --pretty=medium"
GITLEAKS_OPTIONS = (
    "--config", ".gitleaks.toml", "--redact", "--verbose", "--no-banner", "--ignore-gitleaks-allow",
    # So that its words can be found in the output.
    "--no-color",
)
STAGED, UNSTAGED = "the staged changes", "the changes that are not staged"

# What format and lint read, and what sets how they do it.
CODE = re.compile(
    r"\.(rs|sh)$|(^|/)(Cargo\.(toml|lock)|rust-toolchain(\.toml)?|\.?(rustfmt|clippy)\.toml)$"
    r"|(^|/)\.(cargo|githooks)/",
    re.IGNORECASE,
)
# The recipe `pre-commit` looks for this text, and runs everything when it does not find it.
NO_CODE = "no Rust, Cargo or shell file is staged"


def run(*command, timeout=None, **options):
    """The finished command, or None if it cannot be started.

    Its output is captured, unless `stdout` or `stderr` is set to None to show it. At `timeout`, or
    at an interrupt, the command is stopped together with all it has started, because any of those
    may hold a lock of Cargo's.
    """
    options = {"cwd": ROOT, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, **options}
    if os.name != "nt":
        # A process group of its own, which can be stopped as a whole.
        options["process_group"] = 0
    try:
        # Not the system's own encoding, which would garble a path on some systems.
        child = subprocess.Popen(command, encoding="utf-8", errors="replace", **options)
    except OSError:
        return None
    with child:
        try:
            out, err = child.communicate(timeout=timeout)
        except BaseException:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True)
            else:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            raise
    return subprocess.CompletedProcess(command, child.returncode, out, err)


def tool_problems(tool, *command, unchecked=(), **options):
    """Runs a tool of `deps` or `secrets` with its output on the screen, and says why it did not pass.

    `unchecked` holds what the tool prints when it has left something out, and may still succeed. To
    look for that, the output is kept in a file and shown when the tool has ended or was stopped.
    """
    problems = []
    if unchecked:
        # Or a slow run, such as a first download, would look like a hang.
        print(f"The output of {tool} is shown when it ends, so it may be silent for minutes.", flush=True)
    with tempfile.TemporaryFile() if unchecked else contextlib.nullcontext() as kept:
        try:
            done = run(*command, stdout=kept, stderr=kept, timeout=TOOL_LIMIT, **options)
            if done is None or done.returncode != 0:
                problems.append(f"{tool} failed")
        except subprocess.TimeoutExpired:
            problems.append(f"{tool} did not finish within {TOOL_LIMIT} seconds and was stopped")
        if kept is not None:
            kept.seek(0)
            output = kept.read().decode("utf-8", "replace")
            print(output, end="", flush=True)
            problems += [
                f"{tool} has not checked everything, its output has: {text.strip()}"
                for text in unchecked
                if text in output
            ]
    return problems


def spike_manifests():
    return sorted(path.replace(os.sep, "/") for path in glob.glob("spikes/*/Cargo.toml", root_dir=ROOT))


def workspace_members(manifest="Cargo.toml"):
    """The packages of a workspace by the path of their Cargo.toml in it, and why there are none."""
    done = run(
        "cargo", "metadata", "--format-version", "1", "--no-deps", "--offline", "--manifest-path", manifest,
    )
    if done is None or done.returncode != 0:
        return {}, f"cargo metadata failed: {done.stderr if done else 'cargo not found'}"
    workspace = json.loads(done.stdout)
    members = {
        os.path.relpath(package["manifest_path"], workspace["workspace_root"]).replace(os.sep, "/"): package
        for package in workspace["packages"]
    }
    return members, None if members else "no workspace members"


def check_tools():
    # The folder shows which checkout is being checked: just also finds a justfile further up.
    print(f"== tools in {ROOT}", flush=True)
    problems = []
    for name, command, wanted in TOOLS:
        done = run(*command)
        if done is None or done.returncode != 0:
            problems.append(f"not found or does not run: {name} (wanted {wanted})")
            continue
        found = VERSION.search(done.stdout)
        if not found or found[1] != wanted:
            problems.append(f"wrong version: {name} is {found[1] if found else 'unknown'}, wanted {wanted}")
    return problems


def check_manifests():
    """Cargo.toml files are not locked, so this refuses what would switch a check off."""
    print("== manifests", flush=True)
    listed = run("git", "ls-files", "-z", "--", "Cargo.toml", "*/Cargo.toml")
    if listed is None or listed.returncode != 0:
        return ["cannot list the tracked files with git"]
    tracked = set(filter(None, listed.stdout.split("\0")))
    if not tracked:
        return ["no tracked Cargo.toml"]

    spikes = set(spike_manifests())

    # Read before Cargo does, so that a manifest it cannot load still gets its problems named.
    paths = tracked | spikes | {"Cargo.toml"}
    found = {path: manifest_problems(path) for path in paths}

    members, failure = workspace_members()
    failures = [failure] if failure else []
    if not failure:
        for path in members.keys() - paths:
            found[path] = manifest_problems(path)
        for path in found.keys() - members.keys() - spikes - {"Cargo.toml"}:
            found[path].append("not the root, a workspace member or a spike")

    # A dependency on a folder of ours, or anywhere on this disk, is code whose licence cargo-deny
    # takes on trust. So its manifest has to be one of those read above.
    checked = {os.path.realpath(os.path.join(ROOT, path)) for path in found}
    workspaces = {"Cargo.toml": members}
    for spike in sorted(spikes):
        workspaces[spike], failure = workspace_members(spike)
        if failure:
            failures.append(f"{spike}: {failure}")
    for manifest, packages in workspaces.items():
        for path, package in packages.items():
            label = os.path.join(os.path.dirname(manifest), path).replace(os.sep, "/")
            for dependency in package["dependencies"]:
                if "path" not in dependency:
                    continue
                if os.path.realpath(os.path.join(dependency["path"], "Cargo.toml")) not in checked:
                    found.setdefault(label, []).append(
                        f"depends on {dependency['name']}, whose Cargo.toml is not checked"
                    )

    problems = [f"{path}: {problem}" for path in sorted(found) for problem in found[path]]
    return problems + failures


def manifest_problems(path):
    import tomllib  # Only in Python 3.11 or later, which main() has checked by now.

    try:
        with open(os.path.join(ROOT, path), "rb") as file:
            data = tomllib.load(file)
    except (OSError, ValueError) as error:
        return [f"cannot be read: {error}"]

    problems = []

    def table(name, value, allowed=None):
        """`value` if it is a table, with a note of each key that is not allowed."""
        if not isinstance(value, dict):
            problems.append(f"`{name}` is not a table")
            return {}
        for key in value:
            if allowed is not None and key not in allowed:
                problems.append(f"has `{name}{'.' if name else ''}{key}`, which is not an allowed key")
        return value

    top = table("", data, TOP_KEYS)
    tables = {key: table(key, top[key], KEYS.get(key)) for key in TOP_KEYS if key in top}
    for platform, value in tables.get("target", {}).items():
        for key, dependencies in table(f"target.{platform}", value, DEPENDENCY_TABLES).items():
            table(f"target.{platform}.{key}", dependencies)
    if "dependencies" in tables.get("workspace", {}):
        table("workspace.dependencies", tables["workspace"]["dependencies"])

    if "package" in tables:
        package = tables["package"]
        # An older edition finds fewer tests by itself.
        if package.get("edition") != "2024":
            problems.append('needs `package.edition = "2024"`')
        # cargo-deny does not look at the licence of an unpublished crate, so a copied crate
        # with a licence of its own would get through.
        if package.get("publish") is not False:
            problems.append("needs `publish = false`")
        if "license-file" in package:
            named = package["license-file"]
            ours = os.path.realpath(os.path.join(ROOT, "LICENSE"))
            folder = os.path.join(ROOT, os.path.dirname(path))
            if not isinstance(named, str) or os.path.realpath(os.path.join(folder, named)) != ours:
                problems.append("has a `license-file` other than the root LICENSE")
    return problems


def exception_files(manifests):
    """The files from which cargo-deny takes licence exceptions, even when it is given --config.

    It looks beside each manifest and in every folder above it.
    """
    found = set()
    for manifest in manifests:
        folder = os.path.dirname(os.path.join(ROOT, manifest))
        while True:
            for inner in ("", ".cargo", ".config"):
                for name in ("deny.exceptions.toml", ".deny.exceptions.toml"):
                    path = os.path.join(folder, inner, name)
                    if os.path.exists(path):
                        found.add(os.path.relpath(path, ROOT).replace(os.sep, "/"))
            if os.path.dirname(folder) == folder:
                break
            folder = os.path.dirname(folder)
    return sorted(found)


def deps_deny():
    manifests = ["Cargo.toml", *spike_manifests()]
    problems = [
        f"{path}: cargo-deny reads this file, so it could allow a banned licence. Remove it."
        for path in exception_files(manifests)
    ]
    for manifest in manifests:
        print(f"== cargo deny, {manifest}", flush=True)
        lock = manifest.removesuffix("toml") + "lock"
        problems += tool_problems(
            f"cargo deny for {lock}",
            "cargo", "deny", "--manifest-path", manifest, "--locked", "--config", "deny.toml", "check",
            # Otherwise a crate that cannot be looked up counts as not withdrawn.
            "-D", "index-failure",
        )
    return problems


def audit_files():
    """The settings files that cargo audit obeys. With one it can skip an advisory or the network."""
    home = os.environ.get("CARGO_HOME") or os.path.join(os.path.expanduser("~"), ".cargo")
    paths = (".cargo/audit.toml", os.path.join(home, "audit.toml"))
    return [path for path in paths if os.path.exists(os.path.join(ROOT, path))]


def deps_audit():
    problems = [f"{path}: cargo audit obeys this file. Remove it." for path in audit_files()]
    if problems:
        return problems
    for manifest in ["Cargo.toml", *spike_manifests()]:
        lock = manifest.removesuffix("toml") + "lock"
        print(f"== cargo audit, {lock}", flush=True)
        problems += tool_problems(
            f"cargo audit for {lock}", "cargo", "audit", "--deny", "yanked", "--file", lock,
            # It only warns, even when told to deny yanked crates. It says "couldn't" of each check,
            # update, opening or download it gave up on, and the other means old data. One that is
            # in the title of an advisory fails too, which is the safe side.
            unchecked=("couldn't ", "Failed to download crates.io index"),
        )
    return problems


def deps_unused():
    print("== cargo machete", flush=True)
    members, failure = workspace_members()
    if failure:
        return [failure]
    # An ignore file must not hide a member from it.
    folders = sorted(os.path.dirname(path) or "." for path in members)
    # The tool goes on past a file it cannot read, and can still succeed.
    return tool_problems(
        "cargo machete", "cargo", "machete", "--no-ignore", *folders, unchecked=("error when handling",),
    )


DEPS = {"deny": deps_deny, "audit": deps_audit, "unused": deps_unused}


def check_deps(parts=tuple(DEPS)):
    """Every part runs, so that one failure does not hide the next."""
    problems = [] if spike_manifests() else [NO_SPIKES]
    for part in parts:
        problems += DEPS[part]()
    return problems


def git_environment(staged_only):
    """The environment without what points git at another repository, or changes what it shows.

    Git gives a hook the index that it is about to commit, which `git commit -a` makes for itself.
    """
    kept = ["GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM"]
    if staged_only:
        kept.append("GIT_INDEX_FILE")
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_") or name in kept}
    # A replaced commit would be scanned as what replaces it.
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    env["GIT_CONFIG_COUNT"] = str(len(GIT_SETTINGS))
    for number, (key, value) in enumerate(GIT_SETTINGS.items()):
        env[f"GIT_CONFIG_KEY_{number}"] = key
        env[f"GIT_CONFIG_VALUE_{number}"] = value
    return env


def git(*args, env, given=b""):
    """What git prints, or None if it fails. In bytes, because a path or a change can be any."""
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as output:
        source.write(given)
        source.seek(0)
        done = run("git", *args, env=env, stdin=source, stdout=output, stderr=None)
        if done is None or done.returncode != 0:
            return None
        output.seek(0)
        return output.read()


def check_staged():
    """Format and lint read the working copy, so for a staged file it has to be what is committed."""
    print("== staged files", flush=True)
    env = git_environment(staged_only=True)
    found = []
    for option in ("--staged",), ():
        listed = git("diff", *option, "--name-only", "-z", "--no-renames", env=env)
        if listed is None:
            return ["cannot list the changed files with git"]
        found.append({path for path in map(os.fsdecode, listed.split(b"\0")) if CODE.search(path)})
    staged, unstaged = found
    if not staged:
        print(NO_CODE)
    return [
        f"{path}: has changes that are not staged, so the checks would not see what is committed"
        for path in sorted(staged & unstaged)
    ]


def hidden_files(option, env):
    """The changed files of which git does not show the changes as they are, or None if it fails.

    It takes them for binary, because of a NUL byte, their size or an attribute, or an attribute
    names a program that converts them first.
    """
    counted = git("diff", *option, "--numstat", "-z", "--no-renames", "--diff-filter=d", env=env)
    if counted is None:
        return None
    lines = [entry.split(b"\t", 2) for entry in counted.split(b"\0") if entry]
    paths = b"".join(path + b"\0" for _, _, path in lines)
    listed = git("check-attr", "-z", "--stdin", "diff", env=env, given=paths)
    if listed is None:
        return None
    # Git uses this one for every file that has no attribute.
    all_converted = git("config", "--get", "diff.default.textconv", env=env) is not None
    fields = listed.split(b"\0")
    attributes = dict(zip(fields[::3], fields[2::3]))
    return [
        os.fsdecode(path) for added, _, path in lines
        if all_converted or added == b"-" or attributes.get(path) not in (b"unspecified", b"set")
    ]


def scan_changes(name, option, env):
    print(f"== gitleaks, {name}", flush=True)
    problems = tool_problems(
        f"gitleaks for {name}", "gitleaks", "git", "--pre-commit", *option, *GITLEAKS_OPTIONS,
        env=env, unchecked=(" ERR ",),
    )
    hidden = hidden_files(option, env)
    if hidden is None:
        return [*problems, f"git cannot list the files of {name}"]
    if not hidden:
        return problems
    # gitleaks says nothing of these, so it gets their new lines from here.
    print(f"== gitleaks, {name}, files that git does not show as text: {', '.join(hidden)}", flush=True)
    changes = git(
        "--literal-pathspecs", "diff", *option, "--text", "--no-textconv", "--no-ext-diff",
        "--no-renames", "-U0", "--", *hidden, env=env,
    )
    if changes is None:
        return [*problems, f"git cannot show the changes of {', '.join(hidden)}"]
    with tempfile.TemporaryFile() as added:
        added.writelines(line[1:] + b"\n" for line in changes.split(b"\n") if line.startswith(b"+"))
        added.seek(0)
        problems += tool_problems(
            f"gitleaks for {name}", "gitleaks", "stdin", *GITLEAKS_OPTIONS,
            env=env, stdin=added, unchecked=(" ERR ",),
        )
    return problems


def check_secrets(staged_only=False):
    """A file that git does not track is not scanned until it is staged. That is a stated limit."""
    env = git_environment(staged_only)
    # Git also looks for a repository further up, whose history is not ours.
    answer = git("rev-parse", "--show-prefix", "--is-shallow-repository", env=env)
    if answer is None or not answer.startswith(b"\n"):
        return [f"not a git repository: {ROOT}"]
    if answer != b"\nfalse\n":
        return ["this is a shallow clone, so most of the history cannot be scanned"]
    if git("rev-parse", "--verify", "--quiet", "HEAD^{commit}", env=env) is None:
        return ["no commit, so there is no history to scan"]
    if os.path.lexists(os.path.join(ROOT, ".gitleaksignore")):
        return [".gitleaksignore: gitleaks obeys this file. Remove it."]
    conflicts = git("ls-files", "--unmerged", "-z", env=env)
    if conflicts is None:
        return ["cannot list the merge conflicts with git"]
    # Each version of a file has an entry, which ends with a tab and the path.
    paths = {entry.split(b"\t", 1)[1] for entry in conflicts.split(b"\0") if entry}
    problems = [
        f"{os.fsdecode(path)}: has a merge conflict, so its changes cannot be scanned" for path in sorted(paths)
    ]
    if not staged_only:
        print("== gitleaks, the history", flush=True)
        problems += tool_problems(
            "gitleaks for the history", "gitleaks", "git", f"--log-opts={HISTORY}", *GITLEAKS_OPTIONS,
            env=env, unchecked=(" ERR ", " 0 commits scanned"),
        )
    problems += scan_changes(STAGED, ("--staged",), env)
    if not staged_only:
        problems += scan_changes(UNSTAGED, (), env)
    return problems


def check_geiger():
    """A report of the unsafe code. What it finds is never a failure, a missing report is."""
    problems = [] if spike_manifests() else [NO_SPIKES]
    # One package at a time, because it refuses a workspace without a package of its own.
    for manifest in ["Cargo.toml", *spike_manifests()]:
        if manifest == MACOS_ONLY and sys.platform != "darwin":
            print(f"== cargo geiger, {manifest}: skipped, it builds only on macOS", flush=True)
            continue
        members, failure = workspace_members(manifest)
        if failure:
            problems.append(f"{manifest}: {failure}")
        for path, package in members.items():
            label = os.path.join(os.path.dirname(manifest), path).replace(os.sep, "/")
            print(f"== cargo geiger, {label}", flush=True)
            # cargo geiger cleans the build folder it uses, so it gets one of its own. It also reads
            # what another package has left there and then fails, so each package has its own.
            folder = os.path.join(ROOT, "target", "geiger", os.path.dirname(label))
            env = dict(os.environ, CARGO_TARGET_DIR=folder)
            done = run(
                "cargo", "geiger", "--all-features", "--locked",
                cwd=os.path.dirname(package["manifest_path"]), env=env, stderr=None,
            )
            report = done.stdout if done else ""
            print(report, end="", flush=True)
            # The exit code is not 0 for mere warnings too, so the report itself is what counts.
            ours = f" {package['name']} {package['version']}"
            if not any(line.endswith(ours) for line in report.splitlines()):
                problems.append(f"{label}: cargo geiger printed no report")
    return problems


def main(args):
    # A path that the output encoding cannot show is still named, with escapes.
    sys.stdout.reconfigure(errors="backslashreplace")
    if sys.version_info < (3, 11):
        sys.exit(f"Python 3.11 or later is needed, this is {sys.version_info[0]}.{sys.version_info[1]}")
    if os.name != "nt":
        # Each tool has a process group of its own, so the end of this one has to be passed on. A
        # signal that was set to be ignored stays ignored.
        for number in (signal.SIGTERM, signal.SIGHUP):
            if signal.getsignal(number) == signal.SIG_DFL:
                signal.signal(number, signal.default_int_handler)
    commands = {
        "tools": check_tools, "manifests": check_manifests, "deps": check_deps, "geiger": check_geiger,
        "secrets": check_secrets, "staged": check_staged,
    }
    if len(args) == 3 and args[:2] == ["deps", "--only"] and args[2] in DEPS:
        problems = check_deps([args[2]])
    elif args == ["secrets", "--staged"]:
        problems = check_secrets(staged_only=True)
    elif len(args) == 1 and args[0] in commands:
        problems = commands[args[0]]()
    else:
        sys.exit(f"usage: checks.py {'|'.join(commands)}, deps --only {'|'.join(DEPS)} or secrets --staged")
    for problem in problems:
        print(problem)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
