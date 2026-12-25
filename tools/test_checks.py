#!/usr/bin/env python3
"""Plants one fault in a copy of the repository and shows that the right check fails for it.

Run: just test-checks, or python3 -B tools/test_checks.py NAME... for some of the cases.

A case that only proves a failure could pass because the copy was broken anyway, so
test_clean_copy_passes shows that the same copy passes without a fault.
"""

import atexit
import concurrent.futures
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JUST = shutil.which("just")

# How many cases run at once, and how many compile jobs each may start.
AT_ONCE = 4
BUILD_JOBS = "2"

SPIKE = "spikes/stream-spike"
NETEM_MANIFEST = "tools/netem/Cargo.toml"

# The spike takes minutes to build, so its build folder is shared. Cargo judges a local crate by
# the time of its files, so only one case at a time may build the spike, after touching its files.
SPIKE_LOCK = threading.Lock()
SPIKE_BUILD = tempfile.mkdtemp(prefix="checks-spike-")
atexit.register(shutil.rmtree, SPIKE_BUILD, ignore_errors=True)

# The tools and versions of the plan, written out here so that a tool dropped from checks.py is
# noticed. The second name is the program that must be on PATH.
TOOLS = (
    ("rustc", "rustc", "1.101.0"),
    ("just", "just", "1.60.0"),
    ("cargo-deny", "cargo-deny", "0.22.3"),
    ("cargo-audit", "cargo-audit", "0.23.0"),
    ("cargo-machete", "cargo-machete", "0.10.1"),
    ("cargo-llvm-cov", "cargo-llvm-cov", "0.9.4"),
    ("shfmt", "shfmt", "3.15.0"),
    ("shellcheck", "shellcheck", "0.12.0"),
    ("cargo-geiger", "cargo-geiger", "0.14.0"),
    ("gitleaks", "gitleaks", "8.30.1"),
)

BADLY_FORMATTED = "\nfn  planted_format ( ) {}\n"
CLIPPY_WARNING = """
/// Planted.
#[allow(dead_code)]
pub fn planted(bytes: &[u8]) -> bool {
    bytes.len() == 0
}
"""
FAILING_TEST = """#[test]
fn planted_failure() {
    panic!("planted");
}
"""
BADLY_FORMATTED_FAILING_TEST = """#[test]
fn planted_failure()    {
    panic!("planted");
}
"""


def clean_environment():
    """The environment without what would point a case at another repository or toolchain."""
    dropped = ("CARGO_TARGET_DIR", "CARGO_TERM_COLOR", "RUSTUP_TOOLCHAIN")
    env = {
        name: value
        for name, value in os.environ.items()
        if name not in dropped and not name.startswith("GIT_")
    }
    env["CARGO_BUILD_JOBS"] = BUILD_JOBS
    return env


class Checks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="checks-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.copy = os.path.join(self.tmp, "repo")
        self.env = clean_environment()
        # Untracked files that are not ignored count too, so that a new file is tested before
        # it is committed.
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT, env=self.env, capture_output=True, text=True, check=True,
        ).stdout
        for name in filter(None, listed.split("\0")):
            source = os.path.join(ROOT, name)
            if not os.path.isfile(source):
                continue
            target = os.path.join(self.copy, name)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            # Not copy2: the files must have new times.
            shutil.copyfile(source, target)
            shutil.copymode(source, target)
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        spike_target = os.path.join(self.copy, SPIKE, "target")
        if os.path.isdir(os.path.dirname(spike_target)):
            os.symlink(SPIKE_BUILD, spike_target, target_is_directory=True)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.copy, env=self.env, check=True)

    def read(self, path):
        with open(os.path.join(self.copy, path), encoding="utf-8") as file:
            return file.read()

    def write(self, path, text):
        full = os.path.join(self.copy, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)

    def append(self, path, text):
        self.write(path, self.read(path) + text)

    def replace(self, path, old, new):
        text = self.read(path)
        self.assertIn(old, text, f"{path} has nothing to replace")
        self.write(path, text.replace(old, new, 1))

    def just(self, *args, env=None):
        done = subprocess.run(
            [JUST, *args], cwd=self.copy, env=env or self.env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, errors="replace", timeout=1800,
        )
        return done.returncode, done.stdout

    def just_with_spike(self, *args):
        """For a recipe that may build the spike."""
        with SPIKE_LOCK:
            for folder in ("spikes", "tools"):
                for path, _, files in os.walk(os.path.join(self.copy, folder)):
                    for name in files:
                        os.utime(os.path.join(path, name))
            return self.just(*args)

    def assertFails(self, result, *texts):
        code, output = result
        self.assertNotEqual(code, 0, output)
        for text in texts:
            self.assertIn(text, output)

    def assertPasses(self, result, *texts):
        code, output = result
        self.assertEqual(code, 0, output)
        for text in texts:
            self.assertIn(text, output)

    def add_crate(self, folder, name, package="", tables="", member=True):
        """A small tracked crate of ours, as a workspace member unless `member` is false."""
        self.write(
            f"{folder}/Cargo.toml",
            f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2024"\n'
            f"publish = false\n{package}\n{tables}",
        )
        self.write(f"{folder}/src/lib.rs", "#![forbid(unsafe_code)]\n")
        if member:
            self.replace("Cargo.toml", 'members = ["tools/netem"', f'members = ["{folder}", "tools/netem"')
        self.git("add", folder)

    def update_lock(self):
        subprocess.run(
            ["cargo", "metadata", "--format-version", "1", "--offline"],
            cwd=self.copy, env=self.env, check=True, stdout=subprocess.DEVNULL,
        )

    # Everything together

    def test_clean_copy_passes(self):
        self.assertPasses(self.just_with_spike("check-all"), "all checks passed")

    def test_check_stops(self):
        self.write("tools/netem/tests/planted.rs", BADLY_FORMATTED_FAILING_TEST)
        code, output = self.just("check")
        self.assertFails((code, output), "== cargo fmt")
        self.assertNotIn("== cargo test", output)
        self.assertNotIn("test result:", output)

    def test_check_all_names_both(self):
        self.write("tools/netem/tests/planted.rs", BADLY_FORMATTED_FAILING_TEST)
        code, output = self.just_with_spike("check-all")
        self.assertFails((code, output), "== cargo test", "planted_failure")
        self.assertIn("failed: fmt test", output.splitlines())

    # Format

    def test_format_rust(self):
        self.append("tools/netem/src/lib.rs", BADLY_FORMATTED)
        self.assertFails(self.just("fmt"), "netem/src/lib.rs", "planted_format")

    def test_format_spike(self):
        self.append(f"{SPIKE}/src/main.rs", BADLY_FORMATTED)
        self.assertFails(self.just("fmt"), "stream-spike/src/main.rs", "planted_format")

    def test_second_spike(self):
        self.write(
            "spikes/second/Cargo.toml",
            '[package]\nname = "second"\nversion = "0.1.0"\nedition = "2024"\npublish = false\n\n'
            "[workspace]\n",
        )
        self.write("spikes/second/src/main.rs", "fn main() {}\n" + BADLY_FORMATTED)
        self.git("add", "spikes/second")
        self.assertFails(self.just("fmt"), "second/src/main.rs", "planted_format")

    def test_no_spikes(self):
        shutil.rmtree(os.path.join(self.copy, "spikes"))
        self.assertFails(self.just("fmt"), "no spikes/*/Cargo.toml")
        self.assertFails(self.just("lint"), "no spikes/*/Cargo.toml")

    # Lint

    def test_lint_rust(self):
        self.append("tools/netem/src/lib.rs", CLIPPY_WARNING)
        self.assertFails(self.just("lint"), "len_zero")

    def test_lint_spike(self):
        self.append(f"{SPIKE}/src/main.rs", CLIPPY_WARNING)
        self.assertFails(self.just_with_spike("lint"), "len_zero", "stream-spike")

    # Tests

    def test_failing_test(self):
        self.write("tools/netem/tests/planted.rs", FAILING_TEST)
        self.assertFails(self.just("test"), "planted_failure")

    def test_failing_guard_check(self):
        self.replace(
            ".claude/hooks/test_guard.py",
            "failed = [name for name, ok in cases if not ok]",
            'cases.append(("planted guard check", False))\n'
            "failed = [name for name, ok in cases if not ok]",
        )
        self.assertFails(self.just("test"), "FAIL: planted guard check")

    def add_netem_user(self, table):
        self.add_crate("tools/user", "netem-user", tables=f'[{table}]\nnetem = {{ path = "../netem" }}\n')
        self.update_lock()

    def test_netem_normal(self):
        self.add_netem_user("dependencies")
        self.assertFails(self.just("test"), "crates that depend on netem")

    def test_netem_build(self):
        self.add_netem_user("build-dependencies")
        self.write("tools/user/build.rs", "fn main() {}\n")
        self.assertFails(self.just("test"), "crates that depend on netem")

    def test_netem_dev(self):
        self.add_netem_user("dev-dependencies")
        self.assertPasses(self.just("test"), "== guard self-checks")

    # Manifests

    def test_private_crate_with_licence(self):
        self.add_crate("tools/copied", "copied", package='license = "GPL-3.0-only"\n')
        self.append(NETEM_MANIFEST, '\n[dependencies]\ncopied = { path = "../copied" }\n')
        self.update_lock()
        self.assertFails(self.just("manifests"), "tools/copied/Cargo.toml: has `license`")

    def test_uncovered_crate(self):
        self.add_crate("tools/stray", "stray", member=False)
        self.assertFails(
            self.just("manifests"),
            "tools/stray/Cargo.toml: not the root, a workspace member or a spike",
        )

    def test_manifest_switches(self):
        self.assertPasses(self.just("manifests"), "== manifests")
        originals = {path: self.read(path) for path in ("Cargo.toml", NETEM_MANIFEST, f"{SPIKE}/Cargo.toml")}

        def after(path, extra):
            return path, originals[path] + extra

        def change(path, old, new):
            self.assertIn(old, originals[path])
            return path, originals[path].replace(old, new, 1)

        def in_package(line):
            return change(NETEM_MANIFEST, "publish = false\n", f"publish = false\n{line}\n")

        cases = [
            ("has a `lints` table", after(NETEM_MANIFEST, '\n[lints.rust]\nunused = "allow"\n')),
            ("has a `lints` table", after(f"{SPIKE}/Cargo.toml", '\n[lints.rust]\nunused = "allow"\n')),
            ("has a `workspace.lints` table", after("Cargo.toml", '\n[workspace.lints.rust]\nunused = "allow"\n')),
            ("has a `package.metadata.cargo-machete` table",
             after(NETEM_MANIFEST, "\n[package.metadata.cargo-machete]\nignored = []\n")),
            ("has a `workspace.metadata.cargo-machete` table",
             after("Cargo.toml", "\n[workspace.metadata.cargo-machete]\nignored = []\n")),
            ("sets `lib.test` to false", after(NETEM_MANIFEST, "\n[lib]\ntest = false\n")),
            ("sets `lib.doctest` to false", after(NETEM_MANIFEST, "\n[lib]\ndoctest = false\n")),
            ("sets `lib.harness` to false", after(NETEM_MANIFEST, "\n[lib]\nharness = false\n")),
            ("sets `test.harness` to false",
             after(NETEM_MANIFEST, '\n[[test]]\nname = "relay"\nharness = false\n')),
            ("sets `test.test` to false",
             after(NETEM_MANIFEST, '\n[[test]]\nname = "relay"\ntest = false\n')),
            ("sets `bin.test` to false",
             after(NETEM_MANIFEST, '\n[[bin]]\nname = "b"\npath = "src/lib.rs"\ntest = false\n')),
            ("sets `bench.test` to false",
             after(NETEM_MANIFEST, '\n[[bench]]\nname = "b"\npath = "src/lib.rs"\ntest = false\n')),
            ("sets `example.test` to false",
             after(NETEM_MANIFEST, '\n[[example]]\nname = "e"\npath = "src/lib.rs"\ntest = false\n')),
            ("sets `package.autotests` to false", in_package("autotests = false")),
            ("sets `package.autobenches` to false", in_package("autobenches = false")),
            ("sets `package.autobins` to false", in_package("autobins = false")),
            ("sets `package.autoexamples` to false", in_package("autoexamples = false")),
            ("needs `publish = false`", change(NETEM_MANIFEST, "publish = false\n", "")),
            ("needs `publish = false`", change(f"{SPIKE}/Cargo.toml", "publish = false\n", "")),
            ("has `license`", in_package('license = "MIT"')),
            ("has a `license-file` other than the root LICENSE",
             change(NETEM_MANIFEST, '"../../LICENSE"', '"COPYING"')),
        ]
        for message, (path, text) in cases:
            with self.subTest(message=message, path=path):
                self.write(path, text)
                self.assertFails(self.just("manifests"), f"{path}: {message}")
                self.write(path, originals[path])

    def test_manifests_nothing_to_check(self):
        root = self.read("Cargo.toml")
        self.write("Cargo.toml", '[workspace]\nresolver = "3"\nmembers = []\nexclude = ["spikes", "tools"]\n')
        self.assertFails(self.just("manifests"), "no workspace members")
        self.write("Cargo.toml", root)
        shutil.rmtree(os.path.join(self.copy, ".git"))
        self.git("init", "-q", "-b", "main")
        self.assertFails(self.just("manifests"), "no tracked Cargo.toml")

    # Versions

    def fake_tools(self):
        """A PATH with a made-up program for every tool, each giving the right version.

        Only what the recipe itself needs is real, so no case depends on what is installed.
        """
        folder = os.path.join(self.tmp, "bin")
        os.makedirs(folder)
        for name in ("sh", "git", "cargo"):
            os.symlink(shutil.which(name), os.path.join(folder, name))
        os.symlink(sys.executable, os.path.join(folder, "python3"))
        for _, program, version in TOOLS:
            self.fake(folder, program, version)
        # An empty Cargo home, or Cargo would find the real subcommands there first.
        env = dict(self.env, PATH=folder, CARGO_HOME=os.path.join(self.tmp, "cargo-home"))
        return folder, env

    def fake(self, folder, program, version):
        path = os.path.join(folder, program)
        with open(path, "w", encoding="utf-8", newline="\n") as file:
            file.write(f"#!/bin/sh\necho '{program} {version}'\n")
        os.chmod(path, 0o755)

    def test_wrong_version(self):
        folder, env = self.fake_tools()
        self.assertPasses(self.just("tools", env=env), "== tools in ")
        for name, program, version in TOOLS:
            with self.subTest(tool=name):
                for wrong in ("0.0.1", f"{version}-nightly", "and no version"):
                    self.fake(folder, program, wrong)
                    self.assertFails(self.just("tools", env=env), f"wrong version: {name}", version)
                self.fake(folder, program, version)

    def test_missing_tool(self):
        folder, env = self.fake_tools()
        for name, program, version in TOOLS:
            with self.subTest(tool=name):
                os.remove(os.path.join(folder, program))
                self.assertFails(self.just("tools", env=env), f"not found or does not run: {name}")
                self.fake(folder, program, version)

    def test_old_python(self):
        script = (
            "import runpy, sys; sys.version_info = (3, 10, 0); sys.argv = ['checks.py', 'tools'];"
            "runpy.run_path('tools/checks.py', run_name='__main__')"
        )
        done = subprocess.run(
            [sys.executable, "-B", "-c", script], cwd=self.copy, env=self.env,
            capture_output=True, text=True,
        )
        self.assertFails((done.returncode, done.stdout + done.stderr), "Python 3.11 or later")


def run(names):
    cases = [
        case for case in unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
        if not names or case.id().rsplit(".", 1)[-1] in names
    ]
    unknown = set(names) - {case.id().rsplit(".", 1)[-1] for case in cases}
    if unknown or not cases:
        sys.exit(f"no such case: {', '.join(sorted(unknown))}")
    if not JUST:
        sys.exit("just is not on PATH")

    def one(case):
        started = time.monotonic()
        result = unittest.TestResult()
        case.run(result)
        state = "ok" if result.wasSuccessful() else "FAIL"
        print(f"{state:4} {case.id().rsplit('.', 1)[-1]} ({time.monotonic() - started:.0f} s)", flush=True)
        return result

    started = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(one, cases))
    failed = 0
    for result in results:
        for case, trace in result.failures + result.errors:
            print(f"\n===== {case.id()}\n{trace}")
        failed += not result.wasSuccessful()
    print(f"\n{len(cases) - failed} of {len(cases)} cases passed in {time.monotonic() - started:.0f} s")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    run(sys.argv[1:])
