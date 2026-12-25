#!/usr/bin/env python3
"""The local checks that need more than one command. The justfile runs them.

Run: python3 -B tools/checks.py tools|manifests|geiger|deps [--only deny|audit|unused]

Every check fails closed: what it cannot read or finds empty is a failure.
"""

import glob
import json
import os
import re
import subprocess
import sys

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

# In seconds, for each run of a tool of `deps`. cargo audit retries an unreachable index for ever,
# holding Cargo's lock. A first download of the advisory database took over five minutes on a slow
# line, so the limit is three times that.
TOOL_LIMIT = 15 * 60


def run(*command, **options):
    """The finished command, or None if it cannot be started.

    Its output is captured, unless `stdout` or `stderr` is set to None to show it. With `timeout`, a
    command that takes longer is killed and subprocess.TimeoutExpired is raised.
    """
    options = {"cwd": ROOT, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, **options}
    try:
        # Not the system's own encoding, which would garble a path on some systems.
        return subprocess.run(command, encoding="utf-8", errors="replace", **options)
    except OSError:
        return None


def stopped(tool):
    return f"{tool} did not finish within {TOOL_LIMIT} seconds and was stopped"


def tool_problems(tool, *command):
    """Runs a tool of `deps` with its output on the screen, and says why it did not pass."""
    try:
        done = run(*command, stdout=None, stderr=None, timeout=TOOL_LIMIT)
    except subprocess.TimeoutExpired:
        return [stopped(tool)]
    return [] if done is not None and done.returncode == 0 else [f"{tool} failed"]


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
    if not failure:
        for path in members.keys() - paths:
            found[path] = manifest_problems(path)
        for path in found.keys() - members.keys() - spikes - {"Cargo.toml"}:
            found[path].append("not the root, a workspace member or a spike")

    problems = [f"{path}: {problem}" for path in sorted(found) for problem in found[path]]
    return problems + ([failure] if failure else [])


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
        )
    return problems


def deps_audit():
    problems = []
    for manifest in ["Cargo.toml", *spike_manifests()]:
        lock = manifest.removesuffix("toml") + "lock"
        print(f"== cargo audit, {lock}", flush=True)
        problems += tool_problems(f"cargo audit for {lock}", "cargo", "audit", "--file", lock)
    return problems


def deps_unused():
    print("== cargo machete", flush=True)
    members, failure = workspace_members()
    if failure:
        return [failure]
    # An ignore file must not hide a member from it.
    folders = sorted(os.path.dirname(path) or "." for path in members)
    try:
        done = run("cargo", "machete", "--no-ignore", *folders, timeout=TOOL_LIMIT)
    except subprocess.TimeoutExpired:
        return [stopped("cargo machete")]
    if done is None:
        return ["cargo machete cannot be started"]
    print(done.stdout + done.stderr, end="")
    problems = []
    # The tool goes on past a file it cannot read, and can still succeed.
    if "error when handling" in done.stdout + done.stderr:
        problems.append("cargo machete could not read a file, so it has not checked everything")
    if done.returncode != 0:
        problems.append("cargo machete failed")
    return problems


DEPS = {"deny": deps_deny, "audit": deps_audit, "unused": deps_unused}


def check_deps(parts=tuple(DEPS)):
    """Every part runs, so that one failure does not hide the next."""
    problems = [] if spike_manifests() else [NO_SPIKES]
    for part in parts:
        problems += DEPS[part]()
    return problems


def check_geiger():
    """A report of the unsafe code. What it finds is never a failure, a missing report is."""
    problems = [] if spike_manifests() else [NO_SPIKES]
    # cargo geiger cleans the build folder it uses, so it gets one of its own.
    env = dict(os.environ, CARGO_TARGET_DIR=os.path.join(ROOT, "target", "geiger"))
    # One package at a time, because it refuses a workspace without a package of its own.
    for manifest in ["Cargo.toml", *spike_manifests()]:
        members, failure = workspace_members(manifest)
        if failure:
            problems.append(f"{manifest}: {failure}")
        for path, package in members.items():
            label = os.path.join(os.path.dirname(manifest), path).replace(os.sep, "/")
            print(f"== cargo geiger, {label}", flush=True)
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
    commands = {
        "tools": check_tools, "manifests": check_manifests, "deps": check_deps, "geiger": check_geiger,
    }
    if len(args) == 3 and args[:2] == ["deps", "--only"] and args[2] in DEPS:
        problems = check_deps([args[2]])
    elif len(args) == 1 and args[0] in commands:
        problems = commands[args[0]]()
    else:
        sys.exit(f"usage: checks.py {'|'.join(commands)}, or deps --only {'|'.join(DEPS)}")
    for problem in problems:
        print(problem)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
