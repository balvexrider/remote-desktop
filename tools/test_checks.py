#!/usr/bin/env python3
"""Plants one fault in a copy of the repository and shows that the right check fails for it.

Run: just test-checks, or python3 -B tools/test_checks.py NAME... for some of the cases.

A case that only proves a failure could pass because the copy was broken anyway, so
test_clean_copy_passes shows that the same copy passes without a fault.
"""

import atexit
import concurrent.futures
import glob
import os
import pathlib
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

# The spike takes minutes to build, so the cases that build it share a build folder. Cargo judges
# a local crate by the time of its files, so only one of them runs at a time, after touching them.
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

NEEDS_SH = "the made-up tools are sh scripts, which Windows cannot start"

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
            return self.just(*args, env=dict(self.env, CARGO_TARGET_DIR=SPIKE_BUILD))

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

    def add_crate(self, folder, name, package="", tables="", member=True, private=True):
        """A small tracked crate of ours, as a workspace member unless `member` is false."""
        publish = "publish = false\n" if private else ""
        self.write(
            f"{folder}/Cargo.toml",
            f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2024"\n'
            f"{publish}{package}\n{tables}",
        )
        self.write(f"{folder}/src/lib.rs", "#![forbid(unsafe_code)]\n")
        if member:
            self.replace("Cargo.toml", 'members = ["tools/netem"', f'members = ["{folder}", "tools/netem"')
        self.git("add", folder)

    def update_lock(self, manifest="Cargo.toml", offline=True):
        subprocess.run(
            ["cargo", "metadata", "--format-version", "1", "--manifest-path", manifest,
             *(["--offline"] if offline else [])],
            cwd=self.copy, env=self.env, check=True, stdout=subprocess.DEVNULL,
        )

    # Everything together

    def test_clean_copy_passes(self):
        self.assertPasses(
            self.just_with_spike("check-all"),
            "== cargo deny, Cargo.toml", f"== cargo deny, {SPIKE}/Cargo.toml",
            "== cargo audit, Cargo.lock", f"== cargo audit, {SPIKE}/Cargo.lock",
            "== cargo machete", "all checks passed",
        )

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
        # The spikes are checked even though the workspace has failed.
        self.assertFails(
            self.just("fmt"), "netem/src/lib.rs", "planted_format", f"== cargo fmt, {SPIKE}/Cargo.toml",
        )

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
        self.assertFails(self.just("deps"), "no spikes/*/Cargo.toml")
        self.assertFails(self.just("geiger"), "no spikes/*/Cargo.toml")

    # Lint

    def test_lint_rust(self):
        self.append("tools/netem/src/lib.rs", CLIPPY_WARNING)
        self.assertFails(self.just_with_spike("lint"), "len_zero", f"== cargo clippy, {SPIKE}/Cargo.toml")

    def test_lint_spike(self):
        self.append(f"{SPIKE}/src/main.rs", CLIPPY_WARNING)
        result = self.just_with_spike("lint")
        if sys.platform == "darwin":
            self.assertFails(result, "len_zero", "stream-spike")
        else:
            self.assertPasses(result, "skipped, it builds only on macOS")

    # Tests

    def test_failing_test(self):
        self.write("tools/netem/tests/planted.rs", FAILING_TEST)
        self.assertFails(self.just("test"), "planted_failure", "== guard self-checks")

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

    # Dependencies

    def add_gpl_crate(self, table):
        """A copied crate: not ours to publish, and no `publish = false` to hide its licence."""
        self.add_crate(
            "tools/copied", "copied", package='license = "GPL-3.0-only"\n', member=False, private=False,
        )
        self.append(NETEM_MANIFEST, f'\n[{table}]\ncopied = {{ path = "../copied" }}\n')
        self.update_lock()
        # The spike takes netem's normal dependencies with it.
        self.update_lock(f"{SPIKE}/Cargo.toml")

    def test_gpl_dependency(self):
        self.add_gpl_crate("dependencies")
        # The other parts run even though the first has failed.
        self.assertFails(
            self.just("deps"), "rejected", "GPL-3.0", "== cargo audit, Cargo.lock", "== cargo machete",
        )

    def test_gpl_dev_dependency(self):
        self.add_gpl_crate("dev-dependencies")
        self.assertFails(self.just("deps"), "rejected", "GPL-3.0")

    def test_git_dependency(self):
        # A name of its own, so that what Cargo keeps of it can be removed again.
        name = f"planted-{os.path.basename(self.tmp)}"
        repo = os.path.join(self.tmp, name)
        os.makedirs(os.path.join(repo, "src"))
        with open(os.path.join(repo, "Cargo.toml"), "w", encoding="utf-8") as file:
            file.write('[package]\nname = "planted"\nversion = "0.1.0"\nlicense = "MIT"\n')
        pathlib.Path(repo, "src", "lib.rs").touch()
        identity = ("-c", "user.name=planted", "-c", "user.email=planted@example.invalid")
        for command in (("init", "-q"), ("add", "-A"), ("commit", "-q", "--no-gpg-sign", "-m", "planted")):
            subprocess.run(["git", *identity, *command], cwd=repo, env=self.env, check=True)
        home = self.env.get("CARGO_HOME") or os.path.join(os.path.expanduser("~"), ".cargo")
        for kind in ("db", "checkouts"):
            self.addCleanup(
                lambda pattern=os.path.join(home, "git", kind, f"{name}-*"): [
                    shutil.rmtree(found, ignore_errors=True) for found in glob.glob(pattern)
                ]
            )
        uri = pathlib.Path(repo).as_uri()
        self.append(NETEM_MANIFEST, f'\n[dev-dependencies]\nplanted = {{ git = "{uri}" }}\n')
        # Cargo reads no git repository offline, not even one on this disk.
        self.update_lock(offline=False)
        self.assertFails(self.just("deps"), "source-not-allowed")

    def test_wildcard_dependency(self):
        # The spike uses libc, so this needs no download.
        self.append(NETEM_MANIFEST, '\n[dev-dependencies]\nlibc = "*"\n')
        self.update_lock()
        self.assertFails(self.just("deps"), "error[wildcard]")

    def test_known_vulnerability(self):
        # An empty stand-in for smallvec 1.6.0 takes the place of crates.io, so the lock file names
        # the real registry and nothing is downloaded.
        self.write(
            "planted/smallvec/Cargo.toml",
            '[package]\nname = "smallvec"\nversion = "1.6.0"\nlicense = "MIT"\n',
        )
        self.write("planted/smallvec/src/lib.rs", "")
        self.write("planted/smallvec/.cargo-checksum.json", f'{{"files":{{}},"package":"{"0" * 64}"}}')
        self.write(
            ".cargo/config.toml",
            '[source.crates-io]\nreplace-with = "planted"\n\n[source.planted]\ndirectory = "planted"\n',
        )
        self.append(NETEM_MANIFEST, '\n[dev-dependencies]\nsmallvec = "=1.6.0"\n')
        self.update_lock()
        for part, other in (("deny", "audit"), ("audit", "deny")):
            with self.subTest(part=part):
                code, output = self.just("deps", "--only", part)
                self.assertFails((code, output), f"== cargo {part}", "RUSTSEC-2021-0003")
                self.assertNotIn(f"== cargo {other}", output)

    def test_exceptions_file(self):
        self.add_gpl_crate("dependencies")
        allow = 'exceptions = [{ crate = "copied", allow = ["GPL-3.0-only"] }]\n'
        # The last is above the repository. cargo-deny looks there when the manifest path it is
        # given is absolute.
        inside = ("deny.exceptions.toml", ".config/deny.exceptions.toml")
        for path in (*inside, "../.cargo/deny.exceptions.toml"):
            with self.subTest(path=path):
                self.write(path, allow)
                code, output = self.just("deps")
                self.assertFails((code, output), f"{path}: cargo-deny reads this file")
                if path in inside:
                    # The file does allow the crate, so only the check of its presence stops it.
                    self.assertNotIn("rejected", output)
                os.remove(os.path.join(self.copy, path))

    def test_advisories_offline(self):
        env = dict(self.env, CARGO_HOME=os.path.join(self.tmp, "cargo-home"))
        for name in ("http_proxy", "https_proxy", "all_proxy"):
            env[name] = env[name.upper()] = "http://127.0.0.1:9"
        env["CARGO_HTTP_PROXY"] = env["http_proxy"]
        env.pop("no_proxy", None)
        env.pop("NO_PROXY", None)
        for part, heading, reason in (
            ("deny", "== cargo deny, Cargo.toml", "failed to fetch advisory database"),
            ("audit", "== cargo audit, Cargo.lock", "couldn't fetch advisory database"),
        ):
            with self.subTest(part=part):
                self.assertFails(self.just("deps", "--only", part, env=env), heading, reason)

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_tool_never_finishes(self):
        # Short in this copy only. checks.py takes the limit from nowhere else.
        self.replace("tools/checks.py", "TOOL_LIMIT = 15 * 60\n", "TOOL_LIMIT = 5\n")
        folder = os.path.join(self.tmp, "bin")
        os.makedirs(folder)
        pids = os.path.join(self.tmp, "pids")
        for program in ("cargo-deny", "cargo-audit", "cargo-machete"):
            path = os.path.join(folder, program)
            with open(path, "w", encoding="utf-8", newline="\n") as file:
                # exec, so that the tool is the process that waits. It ends by itself in the end.
                file.write(f"#!/bin/sh\necho $$ >> '{pids}'\nexec sleep 60\n")
            os.chmod(path, 0o755)
        env = dict(self.env, PATH=folder + os.pathsep + self.env["PATH"])
        stopped = "did not finish within 5 seconds and was stopped"
        locks = ("Cargo.lock", f"{SPIKE}/Cargo.lock")
        for part, texts in (
            ("deny", [f"cargo deny for {lock} {stopped}" for lock in locks]),
            ("audit", [f"cargo audit for {lock} {stopped}" for lock in locks]),
            ("unused", [f"cargo machete {stopped}"]),
        ):
            with self.subTest(part=part):
                self.assertFails(self.just("deps", "--only", part, env=env), *texts)
                with open(pids, encoding="utf-8") as file:
                    started = [int(line) for line in file]
                self.assertTrue(started)
                # A process that is left would still hold its locks.
                for pid in started:
                    self.assertRaises(ProcessLookupError, os.kill, pid, 0)
                os.remove(pids)

    def test_unused_dependency(self):
        self.add_crate("tools/spare", "planted-spare", member=False)
        self.append(NETEM_MANIFEST, '\n[dependencies]\nplanted-spare = { path = "../spare" }\n')
        self.update_lock()
        self.update_lock(f"{SPIKE}/Cargo.toml")
        # An ignore file must not hide the member from the check.
        self.write("tools/netem/.ignore", "Cargo.toml\n")
        self.assertFails(self.just("deps"), "== cargo machete", "\tplanted-spare")

    def test_unreadable_manifest(self):
        self.write("tools/netem/broken/Cargo.toml", "[dependencies\n")
        self.assertFails(self.just("deps"), "error when handling", "cargo machete could not read")

    # Unsafe code

    def test_geiger_reports(self):
        code, output = self.just("geiger")
        self.assertPasses((code, output))
        lines = output.splitlines()
        for crate in ("netem 0.1.0", "stream-spike 0.1.0"):
            self.assertTrue(any(line.endswith(f" {crate}") for line in lines), output)
        # cargo geiger cleans the build folder it uses, so it has one of its own.
        self.assertTrue(os.path.isdir(os.path.join(self.copy, "target", "geiger")))
        if sys.platform == "win32":
            return
        # A tool that says nothing and succeeds has checked nothing.
        folder = os.path.join(self.tmp, "bin")
        os.makedirs(folder)
        self.fake(folder, "cargo-geiger", "")
        env = dict(self.env, PATH=folder + os.pathsep + self.env["PATH"])
        self.assertFails(
            self.just("geiger", env=env), "tools/netem/Cargo.toml: cargo geiger printed no report",
        )

    # Manifests

    def test_private_crate_with_licence(self):
        self.add_crate("tools/copied", "copied", package='license = "GPL-3.0-only"\n')
        self.append(NETEM_MANIFEST, '\n[dependencies]\ncopied = { path = "../copied" }\n')
        self.update_lock()
        self.assertFails(self.just("manifests"), "tools/copied/Cargo.toml: has `package.license`")

    def test_uncovered_crate(self):
        self.add_crate("tools/stray", "stray", member=False)
        self.assertFails(
            self.just("manifests"),
            "tools/stray/Cargo.toml: not the root, a workspace member or a spike",
        )

    def test_manifest_switches(self):
        # What the list allows passes.
        self.append(
            NETEM_MANIFEST,
            "\n[features]\nunused = []\n\n[target.'cfg(unix)'.dev-dependencies]\n",
        )
        self.append("Cargo.toml", "\n[workspace.dependencies]\n\n[profile.release]\ndebug = 1\n")
        self.assertPasses(self.just("manifests"), "== manifests")
        spike = f"{SPIKE}/Cargo.toml"
        originals = {path: self.read(path) for path in ("Cargo.toml", NETEM_MANIFEST, spike)}

        def after(path, extra):
            return path, originals[path] + extra

        def change(path, old, new):
            self.assertIn(old, originals[path])
            return path, originals[path].replace(old, new, 1)

        def in_package(line):
            return change(NETEM_MANIFEST, "publish = false\n", f"publish = false\n{line}\n")

        def target(table, line):
            name = 'name = "relay"\n' if table != "[lib]" else ""
            return after(NETEM_MANIFEST, f"\n{table}\n{name}{line}\n")

        cases = [
            ("has `lints`", after(NETEM_MANIFEST, '\n[lints.rust]\nunused = "allow"\n')),
            ("has `lints`", after(spike, '\n[lints.rust]\nunused = "allow"\n')),
            ("has `workspace.lints`", after("Cargo.toml", '\n[workspace.lints.rust]\nunused = "allow"\n')),
            ("has `package.metadata`",
             after(NETEM_MANIFEST, "\n[package.metadata.cargo-machete]\nignored = []\n")),
            ("has `workspace.metadata`",
             after("Cargo.toml", "\n[workspace.metadata.cargo-machete]\nignored = []\n")),
            ("has `package.rust-version`", in_package('rust-version = "1.0"')),
            ('needs `package.edition = "2024"`', change(NETEM_MANIFEST, '"2024"', '"2015"')),
            ('needs `package.edition = "2024"`', change(NETEM_MANIFEST, 'edition = "2024"\n', "")),
            ("has `package.autolib`", in_package("autolib = false")),
            ("has `package.autotests`", in_package("autotests = false")),
            ("has `package.autobenches`", in_package("autobenches = false")),
            ("has `package.autobins`", in_package("autobins = false")),
            ("has `package.autoexamples`", in_package("autoexamples = false")),
            *(
                (f"has `{table.strip('[]')}`", target(table, line))
                for table in ("[lib]", "[[test]]")
                for line in (
                    'path = "src/relay.rs"', 'required-features = ["missing"]', "test = false",
                    "doctest = false", "harness = false",
                )
            ),
            ("has `bin`", target("[[bin]]", 'path = "src/lib.rs"')),
            ("has `bench`", target("[[bench]]", 'path = "src/lib.rs"')),
            ("has `example`", target("[[example]]", 'path = "src/lib.rs"')),
            ("has `target.cfg(unix).lib`", after(spike, "\n[target.'cfg(unix)'.lib]\ntest = false\n")),
            ("has `project`", change(spike, "[package]", "[project]")),
            ("needs `publish = false`", change(NETEM_MANIFEST, "publish = false\n", "")),
            ("needs `publish = false`", change(spike, "publish = false\n", "")),
            ("has `package.license`", in_package('license = "MIT"')),
            # Either would switch off what the tests rely on, and hide a failing test.
            ("has `profile.dev`", after("Cargo.toml", "\n[profile.dev]\ndebug-assertions = false\n")),
            ("has `profile.test`", after("Cargo.toml", "\n[profile.test]\noverflow-checks = false\n")),
            ("has `profile.dev`", after(spike, "\n[profile.dev]\noverflow-checks = false\n")),
            ("has `profile.test`", after(spike, "\n[profile.test]\ndebug-assertions = false\n")),
            ("has a `license-file` other than the root LICENSE",
             change(NETEM_MANIFEST, '"../../LICENSE"', '"COPYING"')),
        ]
        for message, (path, text) in cases:
            with self.subTest(message=message, text=text[-60:]):
                self.write(path, text)
                self.assertFails(self.just("manifests"), f"{path}: {message}")
                self.write(path, originals[path])

    def test_manifest_wrong_type(self):
        spike = f"{SPIKE}/Cargo.toml"
        package = '[package]\nname = "s"\nversion = "0.1.0"\nedition = "2024"\npublish = false\n'
        cases = [
            (spike, 'package = "x"\n', "`package` is not a table"),
            (spike, f"workspace = 3\n{package}", "`workspace` is not a table"),
            (spike, f"dependencies = 3\n{package}", "`dependencies` is not a table"),
            (spike, f"{package}[target]\n'cfg(unix)' = 3\n", "`target.cfg(unix)` is not a table"),
            (spike, f'test = ["x"]\n{package}', "has `test`"),
            (NETEM_MANIFEST, 'package = "x"\n', "`package` is not a table"),
            ("Cargo.toml", "workspace = 3\n", "`workspace` is not a table"),
        ]
        originals = {path: self.read(path) for path, _, _ in cases}
        for path, text, message in cases:
            with self.subTest(path=path, message=message):
                self.write(path, text)
                code, output = self.just("manifests")
                self.assertFails((code, output), f"{path}: {message}")
                self.assertNotIn("Traceback", output)
                self.write(path, originals[path])

    def test_netem_test_switched_off(self):
        self.add_netem_user("dependencies")
        self.append(
            NETEM_MANIFEST,
            '\n[[test]]\nname = "dependents"\nrequired-features = ["missing"]\n',
        )
        # The test that keeps netem out of products no longer runs, so this check has to notice.
        self.assertPasses(self.just("test"), "== cargo test")
        self.assertFails(self.just("manifests"), f"{NETEM_MANIFEST}: has `test`")

    def test_manifest_path_not_ascii(self):
        self.add_crate("tools/stray-\u00e9", "stray", member=False)
        # A system whose own encoding is not UTF-8. The output stays UTF-8, to read it here.
        env = dict(
            self.env, LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0", PYTHONIOENCODING="utf-8",
        )
        self.assertFails(
            self.just("manifests", env=env),
            "tools/stray-\u00e9/Cargo.toml: not the root, a workspace member or a spike",
        )
        # An output encoding that cannot show the name must still name the path.
        self.add_crate("tools/stray-\u65e5", "other-stray", member=False)
        code, output = self.just("manifests", env=dict(env, PYTHONIOENCODING="cp1252"))
        self.assertNotIn("Traceback", output)
        self.assertFails((code, output), "tools/stray-\\u65e5/Cargo.toml: not the root")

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

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_wrong_version(self):
        folder, env = self.fake_tools()
        self.assertPasses(self.just("tools", env=env), "== tools in ")
        for name, program, version in TOOLS:
            with self.subTest(tool=name):
                for wrong in ("0.0.1", f"{version}-nightly", "and no version"):
                    self.fake(folder, program, wrong)
                    self.assertFails(self.just("tools", env=env), f"wrong version: {name}", version)
                self.fake(folder, program, version)

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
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
        state = "FAIL" if not result.wasSuccessful() else "skip" if result.skipped else "ok"
        print(f"{state:4} {case.id().rsplit('.', 1)[-1]} ({time.monotonic() - started:.0f} s)", flush=True)
        return result

    started = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(one, cases))
    failed = skipped = 0
    for result in results:
        for case, trace in result.failures + result.errors:
            print(f"\n===== {case.id()}\n{trace}")
        failed += not result.wasSuccessful()
        skipped += bool(result.skipped) and result.wasSuccessful()
    passed = len(cases) - failed - skipped
    seconds = time.monotonic() - started
    print(f"\n{passed} of {len(cases)} cases passed, {skipped} skipped, in {seconds:.0f} s")
    sys.exit(1 if failed or not passed else 0)


if __name__ == "__main__":
    run(sys.argv[1:])
