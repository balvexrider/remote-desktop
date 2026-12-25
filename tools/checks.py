#!/usr/bin/env python3
"""The local checks that need more than one command. The justfile runs them.

Run: python3 -B tools/checks.py tools|manifests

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
}


def run(*command):
    """The finished command, or None if it cannot be started."""
    try:
        # Not the system's own encoding, which would garble a path on some systems.
        return subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    except OSError:
        return None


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

    spikes = {path.replace(os.sep, "/") for path in glob.glob("spikes/*/Cargo.toml", root_dir=ROOT)}

    # Read before Cargo does, so that a manifest it cannot load still gets its problems named.
    paths = tracked | spikes | {"Cargo.toml"}
    found = {path: manifest_problems(path) for path in paths}

    metadata = run("cargo", "metadata", "--format-version", "1", "--no-deps", "--offline")
    members = set()
    failure = []
    if metadata is None or metadata.returncode != 0:
        failure = [f"cargo metadata failed: {metadata.stderr if metadata else 'cargo not found'}"]
    else:
        workspace = json.loads(metadata.stdout)
        members = {
            os.path.relpath(package["manifest_path"], workspace["workspace_root"]).replace(os.sep, "/")
            for package in workspace["packages"]
        }
        if not members:
            failure = ["no workspace members"]
        for path in members - paths:
            found[path] = manifest_problems(path)
        for path in found.keys() - members - spikes - {"Cargo.toml"}:
            found[path].append("not the root, a workspace member or a spike")

    return [f"{path}: {problem}" for path in sorted(found) for problem in found[path]] + failure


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


def main(args):
    if sys.version_info < (3, 11):
        sys.exit(f"Python 3.11 or later is needed, this is {sys.version_info[0]}.{sys.version_info[1]}")
    commands = {"tools": check_tools, "manifests": check_manifests}
    if len(args) != 1 or args[0] not in commands:
        sys.exit(f"usage: checks.py {'|'.join(commands)}")
    problems = commands[args[0]]()
    for problem in problems:
        print(problem)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
