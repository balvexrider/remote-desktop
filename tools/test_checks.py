#!/usr/bin/env python3
"""Plants one fault in a copy of the repository and shows that the right check fails for it.

Run: just test-checks, or python3 -B tools/test_checks.py NAME... for some of the cases.

A case that only proves a failure could pass because the copy was broken anyway, so
test_clean_copy_passes shows that the same copy passes without a fault.
"""

import sys

# Python puts the folder of this script first on its path. A file there with the name of a module would
# be loaded in place of it and could make every case pass. This comes before any other import.
if not getattr(sys.flags, "safe_path", False):
    del sys.path[0]

import atexit
import concurrent.futures
import glob
import hashlib
import itertools
import os
import pathlib
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest
import unittest.mock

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
# noticed. Each name is also that of the program that must be on PATH.
TOOLS = (
    ("rustc", "1.101.0"),
    ("just", "1.60.0"),
    ("cargo-deny", "0.22.3"),
    ("cargo-audit", "0.23.0"),
    ("cargo-machete", "0.10.1"),
    ("cargo-llvm-cov", "0.9.4"),
    ("shfmt", "3.15.0"),
    ("shellcheck", "0.12.0"),
    ("cargo-geiger", "0.14.0"),
    ("gitleaks", "8.30.1"),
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
TOO_MANY_ARGUMENTS = """
/// Planted.
#[allow(dead_code)]
pub fn planted(_: u8, _: u8, _: u8, _: u8, _: u8, _: u8, _: u8, _: u8) {}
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


# Made up, and put together here so that no file of the repository holds one.
MADE_UP = hashlib.sha256(b"planted").hexdigest()
SECRET = "ghp_" + MADE_UP[:36]
RULE = "github-pat"
OTHER_SECRET = 'api_' + f'key = "{MADE_UP[:40]}"'
OTHER_RULE = "generic-api-key"

# Of a problem in a manifest. Without the key the licence would no longer be noticed.
OWN_LICENCE = (
    "has `package.license`. A crate with a licence of its own is copied code and needs a licence review."
    " Do not just remove the key."
)

GUARD_TESTS = ".claude/hooks/test_guard.py"
HOOK = ".githooks/pre-commit"

# One name for each part of each pattern of the paths that the secret scan does not read. The first
# are those that gitleaks skips by its own rules, written out here to notice one that is dropped.
SKIPPED = (
    "tools/gitleaks.toml", "tools/.gitleaks.toml", ".gitleaks.toml.orig", "a.svg", "upper.SVG",
    "a.doc", "a.docx", "a.xls", "a.xlsx", "a.pdf", "a.bin", "a.socket", "a.vsidx", "a.v2", "a.suo", "a.wsuo",
    "a..dll", "a.pdb", "a.exe", "a.gltf", "go.mod", "go.sum", "go.work", "go.work.sum",
    "vendor/modules.txt", "vendor/github.com/a.go", "vendor/golang.org/x/a.go",
    "vendor/google.golang.org/a.go", "vendor/gopkg.in/a.go", "vendor/istio.io/a.go", "vendor/k8s.io/a.go",
    "vendor/sigs.k8s.io/a.go", "gradlew", "gradlew.bat", "gradle.lockfile", "mvnw", "mvnw.cmd",
    ".mvn/wrapper/MavenWrapperDownloader.java", "node_modules/a.js", "deno.lock", "npm-shrinkwrap.json",
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bower_components/a.js", "angular.js",
    "bootstrap.min.js", "jquery-3.7.1.js", "plotly.js.map", "swagger-ui.js", "javascript.json",
    "Pipfile.lock", "poetry.lock", "venv/lib/a.py", "env/lib64/a.py", "virtualenv/lib/a.py",
    "lib/python3.11/a.py", "python/3.11/lib/a.py", "a-1.0.dist-info/a", "vendor/bundle/a.rb",
    "vendor/ruby/a.rb", "a.gem", "verification-metadata.xml", "Database.refactorlog",
    "@octokit/auth-token/README.md",
)
KEY_FILES = tuple(f"a.{end}" for end in ("jks", "keystore", "bks", "p8", "p12", "pfx", "der", "key", "pvk", "ppk"))
ARCHIVES = ("upper.ZIP", *(
    f"a.{end}" for end in ("zip", "gz", "tgz", "bz2", "xz", "7z", "rar", "tar", "jar", "aar", "apk", "ipa")
))
# Images other than SVG and fonts are a stated limit. The others only look like one of the names above.
NOT_REFUSED = (
    "a.bmp", "a.gif", "a.jpg", "a.jpeg", "a.png", "a.tif", "a.tiff", "a.eot", "a.otf", "a.ttf", "a.woff",
    "a.woff2", "zip.rs", "a.key.txt", "keys/a.txt", "tarp",
)


def clean_environment():
    """The environment without what would point a case at another repository or toolchain.

    Git reads neither the settings of this computer nor those of its user, so that no case depends
    on them, writes to them or signs with a real key.
    """
    dropped = ("CARGO_TARGET_DIR", "CARGO_TERM_COLOR", "RUSTUP_TOOLCHAIN")
    env = {
        name: value
        for name, value in os.environ.items()
        if name not in dropped and not name.startswith(("GIT_", "GITLEAKS_", "JUST_", "SHELLCHECK_"))
    }
    env["CARGO_BUILD_JOBS"] = BUILD_JOBS
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    for role in ("AUTHOR", "COMMITTER"):
        env[f"GIT_{role}_NAME"] = "planted"
        env[f"GIT_{role}_EMAIL"] = "planted@example.invalid"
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
        self.git("commit", "-q", "-m", "copy")

    def git(self, *args, **options):
        """What git prints. A case fails when git does."""
        options = {"cwd": self.copy, "env": self.env, **options}
        return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE, text=True, **options).stdout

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

    def touch_crates(self):
        """Before a build in the shared folder, or Cargo would take the crates for unchanged."""
        for path, folders, files in os.walk(self.copy):
            if ".git" in folders:
                folders.remove(".git")
            for name in files:
                os.utime(os.path.join(path, name))

    def just_with_spike(self, *args, env=None):
        """For a recipe that may build the spike."""
        with SPIKE_LOCK:
            self.touch_crates()
            return self.just(*args, env=dict(env or self.env, CARGO_TARGET_DIR=SPIKE_BUILD))

    def program(self, name, script):
        """Makes a program out of sh commands, and gives an environment where it comes first on PATH."""
        folder = os.path.join(self.tmp, "bin")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8", newline="\n") as file:
            file.write(f"#!/bin/sh\n{script}\n")
        os.chmod(path, 0o755)
        return dict(self.env, PATH=folder + os.pathsep + self.env["PATH"])

    def check_only(self, names):
        """Leaves these checks in the list of `check`, for a case about the list itself."""
        text, count = re.subn(r"(?m)^check: .*$", f"check: {names}", self.read("justfile"))
        self.assertEqual(count, 1)
        self.write("justfile", text)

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
            self.replace("Cargo.toml", "members = [", f'members = ["{folder}", ')
        self.git("add", folder)

    def update_lock(self, manifest="Cargo.toml", offline=True):
        subprocess.run(
            ["cargo", "metadata", "--format-version", "1", "--manifest-path", manifest,
             *(["--offline"] if offline else [])],
            cwd=self.copy, env=self.env, check=True, stdout=subprocess.DEVNULL,
        )

    # Everything together

    def test_clean_copy_passes(self):
        code, output = self.just_with_spike("check-all")
        self.assertPasses((code, output), "all checks passed")
        spike = f"{SPIKE}/Cargo.toml"
        lint_of_spike = f"== cargo clippy, {spike}"
        if sys.platform != "darwin":
            lint_of_spike += ": skipped, it builds only on macOS"
        # Every heading in order, so that a part of a check that no longer runs is noticed.
        self.assertEqual(
            [line for line in output.splitlines() if line.startswith("== ")],
            [
                f"== tools in {os.path.realpath(self.copy)}",
                "== manifests",
                "== cargo fmt", f"== cargo fmt, {spike}", "== shfmt",
                "== cargo deny, Cargo.toml", f"== cargo deny, {spike}",
                "== cargo audit, Cargo.lock", f"== cargo audit, {SPIKE}/Cargo.lock",
                "== cargo machete",
                "== gitleaks, the history", "== gitleaks, the staged changes", "== gitleaks, the working copy",
                # Only now, because these build the code of the dependencies.
                "== cargo clippy", lint_of_spike, "== shellcheck",
                "== cargo test", "== guard self-checks",
                "== cargo llvm-cov",
            ],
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
        self.assertIn("failed: fmt test coverage", output.splitlines())

    def test_check_all_goes_on(self):
        self.check_only("fmt manifests")
        self.append("tools/netem/src/lib.rs", BADLY_FORMATTED)
        code, output = self.just("check-all")
        self.assertEqual(code, 1, output)
        self.assertIn("== manifests", output.splitlines())
        self.assertIn("failed: fmt", output.splitlines())

    def test_check_says_that_all_passed(self):
        self.check_only("fmt manifests")
        code, output = self.just("check-all")
        self.assertPasses((code, output), "== cargo fmt", "== manifests")
        self.assertEqual(output.splitlines()[-1], "all checks passed")
        self.assertPasses(self.just("check"), "== cargo fmt", "== manifests")
        # `check` cannot see this option, so it must not say that the checks have passed.
        self.assertEqual(self.just("--no-deps", "check"), (0, ""))
        # With this variable just runs none of the checks.
        result = self.just("check", env=dict(self.env, JUST_NO_DEPS="true"))
        self.assertFails(result, "JUST_NO_DEPS is set, so the checks may not have run")
        self.assertNotIn("== ", result[1])
        self.assertNotIn("all checks passed", result[1])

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

    def test_format_settings_above(self):
        # rustfmt takes the settings of the nearest folder above that has some, and in a folder those
        # with the dot in the name.
        for path in ("../rustfmt.toml", "rustfmt.toml"):
            self.write(path, "disable_all_formatting = true\n")
        for path in ("tools/netem/src/lib.rs", f"{SPIKE}/src/main.rs"):
            self.append(path, BADLY_FORMATTED)
        self.assertFails(self.just("fmt"), "netem/src/lib.rs", "stream-spike/src/main.rs", "planted_format")

    def test_format_variable(self):
        # cargo fmt starts the program that this names.
        self.append("tools/netem/src/lib.rs", BADLY_FORMATTED)
        self.assertFails(self.just("fmt", env=dict(self.env, RUSTFMT="true")), "planted_format")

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

    def test_format_shell(self):
        self.append(HOOK, "if true; then\n  true\nfi\n")
        # Settings that would make this good format, or leave the file out.
        self.write(".editorconfig", "root = true\n[*]\nindent_style = space\nindent_size = 2\nignore = true\n")
        self.assertFails(self.just("fmt"), "== shfmt", HOOK, "+    true")

    def test_line_endings(self):
        """A clone as on Windows, where git may change the end of each line."""
        self.git("clone", "-q", "-c", "core.autocrlf=true", self.copy, "../clone")
        self.copy = os.path.join(self.tmp, "clone")
        for path in (HOOK, "justfile", "tools/netem/src/lib.rs"):
            self.assertNotIn(b"\r", pathlib.Path(self.copy, path).read_bytes(), path)
        self.assertPasses(self.just("fmt"), "== shfmt")
        self.set_up()
        self.append("README.md", "Planted.\n")
        self.assertAccepted(self.commit("-a"), "== gitleaks, the staged changes")
        # No file of the repository is stored in another way than these settings ask for.
        self.git("add", "--renormalize", ".")
        self.assertEqual(self.git("status", "--short"), "")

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

    def test_lint_settings_above(self):
        # clippy takes the settings of the nearest folder above that has some, and in a folder those
        # with the dot in the name.
        for path in ("../clippy.toml", "clippy.toml"):
            self.write(path, "too-many-arguments-threshold = 20\n")
        paths = ["tools/netem/src/lib.rs"]
        if sys.platform == "darwin":
            paths.append(f"{SPIKE}/src/main.rs")
        for path in paths:
            self.append(path, TOO_MANY_ARGUMENTS)
        code, output = self.just_with_spike("lint")
        self.assertFails((code, output), "too_many_arguments")
        for path in paths:
            # A path in the output is relative to the workspace.
            self.assertIn(f"--> {path.removeprefix(SPIKE + '/')}", output)

    def test_lint_variables(self):
        """Variables that switch warnings off, or take the settings from another folder."""
        self.write("../weak/clippy.toml", "too-many-arguments-threshold = 20\n")
        self.append("tools/netem/src/lib.rs", TOO_MANY_ARGUMENTS)
        for name, value in (
            ("RUSTFLAGS", "--cap-lints=allow"), ("CARGO_ENCODED_RUSTFLAGS", "--cap-lints=allow"),
            ("CARGO_BUILD_RUSTFLAGS", "--cap-lints=allow"),
            ("CLIPPY_CONF_DIR", os.path.join(self.tmp, "weak")),
        ):
            with self.subTest(name=name), unittest.mock.patch.dict(self.env, {name: value}):
                self.assertFails(self.just_with_spike("lint"), "too_many_arguments")
        # Cargo reads such a file in every folder above, and in its home.
        self.write("../.cargo/config.toml", '[build]\nrustflags = ["--cap-lints=allow"]\n')
        self.assertFails(self.just_with_spike("lint"), "too_many_arguments")

    def test_lint_shell(self):
        self.append(HOOK, "echo $HOME\n")
        # Neither of these may switch the finding off.
        self.write(".shellcheckrc", "disable=SC2086\n")
        env = dict(self.env, SHELLCHECK_OPTS="--exclude=SC2086")
        self.assertFails(self.just_with_spike("lint", env=env), "== shellcheck", HOOK, "SC2086")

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

    # Coverage

    def one_crate(self, code):
        """Makes the workspace one small crate, so that these cases do not depend on ours."""
        self.write("Cargo.toml", '[workspace]\nresolver = "3"\nmembers = []\nexclude = ["spikes", "tools/netem"]\n')
        self.add_crate("tools/planted", "planted")
        self.write("tools/planted/src/lib.rs", code)
        self.update_lock()

    def test_low_coverage(self):
        # Little below the limit. Far fewer would still fail with a far lower limit.
        def function(name, lines):
            return f"pub fn {name}(mut x: u64) -> u64 {{\n" + "    x += 1;\n" * (lines - 3) + "    x\n}\n"

        self.one_crate(function("tested", 78) + function("untested", 22))
        self.write("tools/planted/tests/planted.rs", "#[test]\nfn planted() {\n    planted::tested(1);\n}\n")
        # The tests pass and the report is printed, so it is the limit that fails.
        self.assertFails(
            self.just("coverage"), "== cargo llvm-cov", "test result: ok. 1 passed", "TOTAL", "78.00%",
            "recipe `coverage` failed",
        )
        self.write("tools/planted/src/lib.rs", function("tested", 82) + function("untested", 18))
        self.assertPasses(self.just("coverage"), "82.00%")

    def test_coverage_nothing_to_check(self):
        """Neither no test nor no crate may count as all lines covered."""
        self.one_crate("pub fn planted() -> u8 {\n    1\n}\n")
        self.assertFails(self.just("coverage"), "running 0 tests", "TOTAL", "0.00%")
        self.write("tools/planted/src/lib.rs", "")
        self.assertFails(self.just("coverage"), "no coverage data found")
        self.write("Cargo.toml", '[workspace]\nresolver = "3"\nmembers = []\nexclude = ["spikes", "tools"]\n')
        # Without members there is nothing that Cargo.lock could be locked to.
        os.remove(os.path.join(self.copy, "Cargo.lock"))
        self.assertFails(self.just("coverage"), "no crates to be measured for coverage", "recipe `coverage` failed")

    # Miri and fuzzing

    def cargo_stand_in(self):
        """A `cargo` that only says what it is given. rustup might download the real nightly."""
        return self.program(
            "cargo", 'echo "cargo was given: $*"\necho "flags: ${CARGO_ENCODED_RUSTFLAGS-not set}"',
        )

    def assertOnlyWith(self, recipe, args, message, code):
        """The recipe stops with `message`, until a file that is not yet tracked has `code`."""
        env = self.cargo_stand_in()
        # A setting with which git refuses to search untracked files, unless it is told otherwise.
        self.git("config", "submodule.recurse", "true")
        result = self.just(recipe, *args, env=env)
        self.assertFails(result, message)
        self.assertNotIn("cargo was given", result[1])
        self.write("tools/netem/src/planted.rs", code)
        self.assertPasses(
            self.just(recipe, *args, env=env),
            f"== cargo {recipe}", f"cargo was given: +nightly-2026-12-15 {recipe} {' '.join(args)}",
            # Or the flags with which cargo fuzz follows the code would have no effect.
            "flags: not set",
        )
        # Not knowing is no reason to say that there is nothing to do.
        shutil.rmtree(os.path.join(self.copy, ".git"))
        result = self.just(recipe, *args, env=env)
        self.assertFails(result, "cannot search the Rust files")
        self.assertNotIn(message, result[1])

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_miri_not_needed(self):
        # The spike has `unsafe` code, which does not count, as spikes are thrown away.
        self.assertOnlyWith(
            "miri", ["test"], "no crate has `unsafe` code",
            "pub fn planted(p: *const u8) -> u8 {\n    unsafe { *p }\n}\n",
        )

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_fuzz_not_needed(self):
        self.assertOnlyWith(
            "fuzz", ["run", "planted"], "no crate has a fuzz target",
            "#![no_main]\nlibfuzzer_sys::fuzz_target!(|data: &[u8]| {});\n",
        )

    def test_search_cannot_read(self):
        """git grep says what it cannot read, and then answers as if it had found nothing."""
        source = "tools/netem/src"
        for path, closed in ((f"{source}/closed.rs",) * 2, (f"{source}/closed/inner.rs", f"{source}/closed")):
            with self.subTest(closed=closed):
                self.write(path, "// Planted.\n")
                full = os.path.join(self.copy, closed)
                mode = os.stat(full).st_mode
                os.chmod(full, 0)
                try:
                    if os.access(full, os.R_OK):
                        self.skipTest("the permission does not stop this user from reading")
                    env = self.cargo_stand_in()
                    for recipe in ("miri", "fuzz"):
                        result = self.just(recipe, env=env)
                        self.assertFails(result, "Permission denied", "cannot search the Rust files")
                        self.assertNotIn("no crate has", result[1])
                        self.assertNotIn("cargo was given", result[1])
                finally:
                    # Or the copy could not be removed.
                    os.chmod(full, mode)
                os.remove(os.path.join(self.copy, path))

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

    def test_gpl_dependency_beside_root_package(self):
        # With a package in the root manifest cargo-deny would look at what that one needs, and at no
        # other member.
        self.add_gpl_crate("dependencies")
        package = 'name = "root"\nversion = "0.1.0"\nedition = "2024"\npublish = false\n'
        self.append("Cargo.toml", f"\n[package]\n{package}")
        self.write("src/lib.rs", "#![forbid(unsafe_code)]\n")
        self.update_lock()
        self.assertFails(
            self.just("deps", "--only", "deny"), "rejected", "GPL-3.0", "cargo deny for Cargo.lock failed",
        )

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

    def plant_registry_crate(self, name, version):
        """A lock file that names crates.io, with an empty stand-in so that nothing is downloaded."""
        self.write(
            f"planted/{name}/Cargo.toml",
            f'[package]\nname = "{name}"\nversion = "{version}"\nlicense = "MIT"\n',
        )
        self.write(f"planted/{name}/src/lib.rs", "")
        self.write(f"planted/{name}/.cargo-checksum.json", f'{{"files":{{}},"package":"{"0" * 64}"}}')
        self.write(
            ".cargo/config.toml",
            '[source.crates-io]\nreplace-with = "planted"\n\n[source.planted]\ndirectory = "planted"\n',
        )
        self.append(NETEM_MANIFEST, f'\n[dev-dependencies]\n{name} = "={version}"\n')
        self.update_lock()

    def test_known_vulnerability(self):
        self.plant_registry_crate("smallvec", "1.6.0")
        for part, other in (("deny", "audit"), ("audit", "deny")):
            with self.subTest(part=part):
                code, output = self.just("deps", "--only", part)
                self.assertFails((code, output), f"== cargo {part}", "RUSTSEC-2021-0003")
                self.assertNotIn(f"== cargo {other}", output)

    def test_audit_config_file(self):
        self.plant_registry_crate("smallvec", "1.6.0")
        # Hides the advisory, and passes without the network.
        settings = (
            '[advisories]\nignore = ["RUSTSEC-2021-0003"]\n\n[database]\nfetch = false\nstale = true\n\n'
            "[yanked]\nenabled = false\n"
        )
        # A Cargo home of its own, so that the real one is not written to.
        home = os.path.join(self.tmp, "cargo-home")
        for path, env in (
            (".cargo/audit.toml", self.env),
            (os.path.join(home, "audit.toml"), dict(self.env, CARGO_HOME=home)),
        ):
            with self.subTest(path=path):
                self.write(path, settings)
                self.assertFails(
                    self.just("deps", "--only", "audit", env=env), f"{path}: cargo audit obeys this file",
                )
                os.remove(os.path.join(self.copy, path))

    def test_yanked_crate(self):
        # A version that crates.io has withdrawn, with no advisory of its own.
        self.plant_registry_crate("libc", "0.2.165")
        self.assertFails(self.just("deps", "--only", "audit"), "yanked", "cargo audit for Cargo.lock failed")

    def test_yanked_check_not_done(self):
        # The index has no such crate, so whether it is yanked cannot be known.
        self.plant_registry_crate("planted-not-in-any-index", "1.0.0")
        for part, said, problem in (
            ("deny", "index-failure", "failed"),
            # cargo audit succeeds all the same, so this rests on the words of the real tool.
            ("audit", "couldn't check if the package is yanked", "has not checked everything"),
        ):
            with self.subTest(part=part):
                self.assertFails(
                    self.just("deps", "--only", part), said, f"cargo {part} for Cargo.lock {problem}",
                )

    def test_audit_index_not_updated(self):
        # An address that is no address, so the real tool fails at once, and goes on to succeed.
        self.write(
            ".cargo/config.toml",
            '[source.crates-io]\nreplace-with = "broken"\n\n[source.broken]\nregistry = "not-an-address"\n',
        )
        self.assertFails(
            self.just("deps", "--only", "audit"),
            "couldn't update crates.io index", "cargo audit for Cargo.lock has not checked everything",
        )

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_audit_old_index(self):
        # A stand-in, because the real tool could not be made to print this. The words are those of
        # cargo-audit 0.23.0, and it goes on to succeed.
        env = self.program(
            "cargo-audit",
            "echo 'Failed to download crates.io index. Data may be missing or stale when checking for "
            "yanked packages.'",
        )
        self.assertFails(
            self.just("deps", "--only", "audit", env=env),
            "Failed to download crates.io index", "cargo audit for Cargo.lock has not checked everything",
        )

    def test_deny_settings(self):
        import tomllib

        # The values of the plan, so that a weakened file is noticed.
        allowed = ["MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Zlib"]
        allowed += ["Unicode-3.0", "CC0-1.0"]
        self.assertEqual(
            tomllib.loads(self.read("deny.toml")),
            {
                "graph": {"all-features": True},
                "licenses": {
                    "allow": allowed,
                    "include-dev": True,
                    "private": {"ignore": True},
                    "unused-allowed-license": "allow",
                },
                "bans": {"wildcards": "deny", "allow-wildcard-paths": True, "multiple-versions": "warn"},
                "sources": {"unknown-registry": "deny", "unknown-git": "deny"},
                "advisories": {"yanked": "deny", "unsound": "all", "unmaintained": "workspace"},
            },
        )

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

    def endless_tools(self):
        """Tools of `deps` that start a child and then wait. Both note their process ids."""
        pids = os.path.join(self.tmp, "pids")
        for name in ("cargo-deny", "cargo-audit", "cargo-machete"):
            # The child does not hold the output, or a child that is left would delay the test until it
            # ends. exec, so that the tool is the process that waits.
            env = self.program(
                name,
                f"echo planted partial output\nsleep 60 >/dev/null 2>&1 &\n"
                f"echo $! >> '{pids}'\necho $$ >> '{pids}'\nexec sleep 60",
            )
        return pids, env

    def noted(self, pids):
        if not os.path.exists(pids):
            return []
        with open(pids, encoding="utf-8") as file:
            return [int(line) for line in file]

    def assertGone(self, pids):
        started = self.noted(pids)
        if started:
            os.remove(pids)  # For the next subtest, also when this one fails.
        self.assertEqual(len(started) % 2, 0, started)
        self.assertTrue(started)
        for pid in started:
            # A process that is left would still hold its locks. A killed child stays for a moment,
            # until the system has collected it.
            for _ in range(50):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                self.fail(f"process {pid} is still there")

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_tool_never_finishes(self):
        # Short in this copy only. checks.py takes the limit from nowhere else.
        self.replace("tools/checks.py", "TOOL_LIMIT = 15 * 60\n", "TOOL_LIMIT = 5\n")
        pids, env = self.endless_tools()
        stopped = "did not finish within 5 seconds and was stopped"
        locks = ("Cargo.lock", f"{SPIKE}/Cargo.lock")
        for part, texts in (
            ("deny", [f"cargo deny for {lock} {stopped}" for lock in locks]),
            ("audit", [f"cargo audit for {lock} {stopped}" for lock in locks]),
            ("unused", [f"cargo machete {stopped}"]),
        ):
            with self.subTest(part=part):
                # What the tool had said by then is shown, to tell where it hung.
                self.assertFails(self.just("deps", "--only", part, env=env), "planted partial output", *texts)
                self.assertGone(pids)

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_interrupt(self):
        pids, env = self.endless_tools()
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            for part in ("audit", "unused"):
                with self.subTest(signal=number.name, part=part):
                    # A group of its own, to signal it as a terminal signals its foreground group.
                    checks = subprocess.Popen(
                        [sys.executable, "-B", "tools/checks.py", "deps", "--only", part], cwd=self.copy,
                        env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                        start_new_session=True,
                        # A shell may have started the tests with the signal ignored.
                        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
                    )
                    self.addCleanup(checks.kill)
                    for _ in range(100):
                        if len(self.noted(pids)) == 2:
                            break
                        time.sleep(0.1)
                    os.killpg(checks.pid, number)
                    # Well before the tools end by themselves.
                    output, _ = checks.communicate(timeout=30)
                    self.assertNotEqual(checks.returncode, 0)
                    self.assertGone(pids)
                    # Said before the tool ran, as nothing is printed after an interrupt.
                    self.assertIn("is shown when it ends", output)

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
        self.assertFails(self.just("deps"), "error when handling", "cargo machete has not checked everything")

    # Secrets

    def assertFinds(self, result, *found_by, rule=RULE):
        """Only the named scans have failed, for the rule, and the secret is not shown."""
        self.assertFails(result, f"RuleID:      {rule}")
        for secret in (SECRET, MADE_UP[:36]):
            self.assertFalse(secret in result[1], "the output shows the secret")
        scans = [line for line in result[1].splitlines() if line.startswith("gitleaks for ")]
        self.assertEqual(scans, [f"gitleaks for {scan} failed" for scan in found_by])

    def add_secret(self, path="notes.txt", secret=SECRET):
        self.write(path, f"{secret}\n")
        self.git("add", path)

    def commit_and_remove(self, path="notes.txt"):
        """Leaves what is staged in the history only."""
        self.git("commit", "-q", "-m", "planted")
        self.git("rm", "-q", path)
        self.git("commit", "-q", "-m", "removed")

    def test_gitleaks_settings(self):
        import tomllib

        settings = tomllib.loads(self.read(".gitleaks.toml"))
        exceptions = settings.pop("allowlists")
        self.assertEqual(settings, {"extend": {"useDefault": True}})
        # What the pattern lets through is shown by test_secret_beside_exception.
        for exception in exceptions:
            self.assertTrue(exception.pop("description"))
            self.assertEqual(len(exception.pop("regexes")), 1)
        self.assertEqual(exceptions, [{
            "targetRules": ["generic-api-key"],
            "condition": "AND",
            "paths": [r"^\.claude/hooks/test_guard\.py$"],
            "regexTarget": "line",
        }])

    def test_secret_in_history(self):
        # On a branch that is not checked out.
        self.git("checkout", "-q", "-b", "side")
        self.add_secret()
        self.commit_and_remove()
        self.git("checkout", "-q", "main")
        self.assertFinds(self.just("secrets"), "the history")

    def test_secret_in_merge(self):
        # Git shows no changes for a merge by itself, so one made in it is easy to miss.
        self.git("checkout", "-q", "-b", "side")
        self.write("side.txt", "side\n")
        self.git("add", "side.txt")
        self.git("commit", "-q", "-m", "side")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-commit", "side")
        self.add_secret()
        self.assertFinds(self.just("secrets"), "the staged changes", "the working copy")
        self.commit_and_remove()
        self.assertFinds(self.just("secrets"), "the history")

    def test_secret_in_changed_type(self):
        # A link that becomes a file. gitleaks leaves such a change out by itself.
        self.write("target.txt", "README.md")
        blob = self.git("hash-object", "-w", "target.txt").strip()
        self.git("update-index", "--add", "--cacheinfo", f"120000,{blob},notes.txt")
        self.git("commit", "-q", "-m", "link")
        self.add_secret()
        self.commit_and_remove()
        self.assertFinds(self.just("secrets"), "the history")

    def test_secret_in_renamed_file(self):
        # The rules skip an image. Git shows a mere rename without the lines of the file.
        self.add_secret("planted.png")
        self.git("commit", "-q", "-m", "planted")
        self.assertPasses(self.just("secrets"))
        self.git("mv", "planted.png", "planted.txt")
        self.assertFinds(self.just("secrets"), "the staged changes", "the working copy")
        self.git("commit", "-q", "-m", "renamed")
        self.assertFinds(self.just("secrets"), "the history")

    def test_secret_in_binary_file(self):
        # A token in one long line, at a place where gitleaks cuts what it reads from its input.
        long_line = b"\0" + b"x " * 62475 + SECRET.encode() + b" y" * 9999
        for path, content, rule in (
            # Found by its name alone.
            ("key.p12", b"\0planted", "pkcs12-file"),
            ("notes.txt", b"\x1f\x8b\x08\0\n" + SECRET.encode(), RULE),
            ("notes.txt", long_line, RULE),
        ):
            with self.subTest(content=content[:9]):
                pathlib.Path(self.copy, path).write_bytes(content + b"\n")
                # .gitignore has some of these names.
                self.git("add", "-f", "-N", path)
                self.assertFinds(self.just("secrets"), "the working copy", rule=rule)
                self.git("add", "-f", path)
                result = self.just("secrets", "--staged")
                self.assertFinds(result, "the staged changes", rule=rule)
                self.assertIn(f"File:        {path}", result[1])
                self.git("rm", "-q", "-f", path)

    def assertUnreadable(self, result, paths, where=""):
        self.assertFails(result)
        message = f": the secret scan cannot read this file{where}. An exception is a change to tools/checks.py."
        found = [line.removesuffix(message) for line in result[1].splitlines() if line.endswith(message)]
        self.assertEqual(found, sorted(paths))

    def test_unreadable_file(self):
        """Files that gitleaks skips or cannot see into are refused by their name."""
        for path in NOT_REFUSED:
            self.write(path, "Planted.\n")
        self.git("add", "-f", "-A")
        self.assertPasses(self.just("secrets"))
        self.git("commit", "-q", "-m", "images")
        for paths in (SKIPPED, KEY_FILES, ARCHIVES):
            with self.subTest(first=paths[0]):
                try:
                    for path in paths:
                        self.write(path, "Planted.\n")
                    self.git("add", "-f", "-A")
                    self.assertUnreadable(self.just("secrets"), paths)
                    self.assertUnreadable(self.just("secrets", "--staged"), paths)
                finally:
                    self.git("reset", "-q", "--hard")
        self.assertEqual(self.git("check-ignore", "--no-index", *KEY_FILES).splitlines(), list(KEY_FILES))

    def test_unreadable_file_in_history(self):
        # One that a later commit removed, and one that only a merge brought in, on a branch that is not
        # checked out.
        self.git("checkout", "-q", "-b", "side")
        self.write("side.der", "side\n")
        self.git("add", "-f", "side.der")
        self.commit_and_remove("side.der")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-commit", "side")
        self.write("merge.zip", "merge\n")
        self.git("add", "-f", "merge.zip")
        self.git("commit", "-q", "-m", "merge")
        self.git("checkout", "-q", "HEAD~1")
        self.assertUnreadable(self.just("secrets"), ["merge.zip", "side.der"], " of the history")
        self.assertPasses(self.just("secrets", "--staged"))

    def test_unreadable_file_not_listed(self):
        """Git cannot say which files there are, so none can be refused."""
        self.write("tools/planted.txt", "Planted.\n")
        self.git("add", "tools/planted.txt")
        self.git("commit", "-q", "-m", "second")
        self.damage(self.git("rev-parse", "HEAD~1:tools"))
        self.assertFails(self.just("secrets"), "cannot list the files of the history with git")
        self.write(".git/index", "planted")
        for args in ([], ["--staged"]):
            with self.subTest(args=args):
                self.assertFails(self.just("secrets", *args), "cannot list the files of the index with git")

    def test_secret_staged(self):
        self.add_secret("README.md")
        self.git("restore", "--source=HEAD", "--worktree", "README.md")
        self.assertFinds(self.just("secrets"), "the staged changes")
        self.assertFinds(self.just("secrets", "--staged"), "the staged changes")

    def test_secret_unstaged(self):
        self.append("README.md", f"{SECRET}\n")
        self.assertFinds(self.just("secrets"), "the working copy")
        # This one looks at the staged changes only.
        code, output = self.just("secrets", "--staged")
        self.assertPasses((code, output), "== gitleaks, the staged changes")
        self.assertNotIn("the working copy", output)

    def test_secret_allow_comment(self):
        self.add_secret(secret=f"{SECRET} # gitleaks:allow")
        self.assertFinds(self.just("secrets", "--staged"), "the staged changes")

    def test_secret_ignore_file(self):
        self.add_secret()
        self.write(".gitleaksignore", f"notes.txt:{RULE}:1\n")
        self.assertFails(self.just("secrets"), ".gitleaksignore: gitleaks obeys this file")

    def test_secret_beside_exception(self):
        guard_tests = self.read(GUARD_TESTS)
        # Not found, or the clean copy would not pass.
        excepted = [line for line in guard_tests.splitlines() if '"static-auth-"' in line]
        self.assertEqual(len(excepted), 1)
        value = excepted[0].split("secret=")[1].split('"')[0]
        for name, path, text in (
            ("another line", GUARD_TESTS, f"{guard_tests}{OTHER_SECRET}\n"),
            ("the same line", GUARD_TESTS, guard_tests.replace(excepted[0], f"{excepted[0]} # {OTHER_SECRET}")),
            ("another value", GUARD_TESTS, guard_tests.replace(value, MADE_UP[:40])),
            ("another file", "notes.txt", f"{excepted[0]}\n"),
            ("a file below", f"tools/{GUARD_TESTS}", f"{excepted[0]}\n"),
        ):
            with self.subTest(name=name):
                self.write(path, text)
                self.git("add", path)
                self.assertFinds(self.just("secrets"), "the staged changes", "the working copy", rule=OTHER_RULE)
                self.git("reset", "-q", "--hard")

    def test_secret_hidden_by_settings(self):
        """Settings of git with which gitleaks finds nothing, says nothing and succeeds."""
        attributes = ".git/info/attributes"
        start = self.git("rev-parse", "HEAD").strip()
        for name, setting, value, attribute, content in (
            ("colour", "color.diff", "always", "", SECRET),
            ("colour everywhere", "color.ui", "always", "", SECRET),
            ("a size limit", "core.bigFileThreshold", "1", "", SECRET),
            ("a short log", "format.pretty", "oneline", "", SECRET),
            ("a conversion", "diff.planted.textconv", "git --version", "diff=planted", SECRET),
            ("a conversion of all files", "diff.default.textconv", "git --version", "", SECRET),
            ("all files as binary", "diff.default.binary", "true", "", SECRET),
            ("an attribute", None, None, "-diff", SECRET),
            ("a NUL byte", None, None, "", f"\0\n{SECRET}"),
            ("a NUL byte and a lone CR", None, None, "", f"\0\r{SECRET}"),
        ):
            with self.subTest(name=name):
                try:
                    if setting:
                        self.git("config", setting, value)
                    self.write(attributes, f"notes.txt {attribute}\n" if attribute else "")
                    self.add_secret(secret=content)
                    self.assertFinds(self.just("secrets", "--staged"), "the staged changes")
                    self.git("commit", "-q", "-m", "planted")
                    self.assertFinds(self.just("secrets"), "the history")
                    self.git("reset", "-q", "--soft", "HEAD~1")
                    self.git("reset", "-q")
                    self.git("add", "-N", "notes.txt")
                    self.assertFinds(self.just("secrets"), "the working copy")
                finally:
                    # So that the next one fails only for itself.
                    if setting:
                        self.git("config", "--unset", setting)
                    self.git("reset", "-q", "--hard", start)

    def test_secret_scan_prefixes(self):
        # Without the usual prefix gitleaks takes the first folder for it, and the exception is lost.
        guard_tests = self.read(GUARD_TESTS)
        self.git("rm", "-q", GUARD_TESTS)
        self.git("commit", "-q", "-m", "removed")
        self.write(GUARD_TESTS, guard_tests)
        self.git("add", GUARD_TESTS)
        for setting, value in (
            ("diff.noprefix", "true"), ("diff.mnemonicPrefix", "true"),
            ("diff.srcPrefix", "planted/"), ("diff.dstPrefix", "planted/"),
        ):
            with self.subTest(setting=setting):
                self.git("config", setting, value)
                result = self.just("secrets")
                self.git("config", "--unset", setting)
                self.assertPasses(result)

    def test_secret_scan_signatures(self):
        """With this setting git checks each signature, and gitleaks stops at any error it prints."""
        self.git("config", "log.showSignature", "true")
        self.git("config", "gpg.program", "missing")
        commit = self.git("cat-file", "commit", "HEAD")
        signature = "gpgsig -----BEGIN PGP SIGNATURE-----\n \n planted\n -----END PGP SIGNATURE-----\n"
        self.write("../signed", commit.replace("\n\n", f"\n{signature}\n", 1))
        self.git("reset", "-q", self.git("hash-object", "-t", "commit", "-w", "../signed").strip())
        self.assertPasses(self.just("secrets"), "== gitleaks, the working copy")

    def test_secret_scan_same_time(self):
        """A change that git can only notice by reading the file, since size and time are the same."""
        self.git("config", "core.trustctime", "false")
        self.add_secret(secret="x" * len(SECRET))
        notes, index = (os.path.join(self.copy, path) for path in ("notes.txt", ".git/index"))
        changed = os.stat(notes).st_mtime_ns
        self.write("notes.txt", f"{SECRET}\n")
        for path in (notes, index):
            os.utime(path, ns=(changed, changed))
        self.assertFinds(self.just("secrets"), "the working copy")

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_secret_scan_old_git(self):
        # A stand-in for a git from before 2.31, which refuses this option. With one that ignored it,
        # a merge would be left out.
        env = self.program(
            "git",
            'case "$*" in\n*--diff-merges=*) echo "fatal: unrecognized argument" >&2; exit 128 ;;\nesac\n'
            f"exec '{shutil.which('git')}' \"$@\"",
        )
        self.assertFails(
            self.just("secrets", "--staged", env=env), "gitleaks for the staged changes has not checked everything",
        )

    def test_secret_scan_leaves_nothing(self):
        def state():
            folder = pathlib.Path(self.copy, ".git")
            return {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}

        # The scan makes commits of its own. They hold what is scanned, and are not ours to sign.
        self.git("config", "commit.gpgsign", "true")
        self.git("config", "gpg.program", "missing")
        # Or git would make up an identity when it has none.
        self.git("config", "user.useConfigOnly", "true")
        # With these git writes a part of each new index into .git.
        self.git("config", "core.splitIndex", "true")
        self.git("config", "splitIndex.maxPercentChange", "0")
        env = {name: value for name, value in self.env.items() if not name.startswith(("GIT_AUTHOR", "GIT_COMM"))}
        env["TMPDIR"] = env["TMP"] = env["TEMP"] = os.path.join(self.tmp, "scratch")
        os.mkdir(env["TMPDIR"])
        self.add_secret()
        self.append("README.md", "Planted.\n")
        self.write("new.txt", "Planted.\n")
        self.git("add", "-N", "new.txt")
        before = state()
        self.assertFinds(self.just("secrets", env=env), "the staged changes", "the working copy")
        self.assertEqual(before.keys(), state().keys())
        self.assertTrue(before == state(), "a file in .git has changed")
        self.assertEqual(os.listdir(env["TMPDIR"]), [])

    def test_secret_in_first_commit(self):
        shutil.rmtree(os.path.join(self.copy, ".git"))
        self.git("init", "-q", "-b", "main")
        self.assertFails(self.just("secrets"), "no commit")
        self.add_secret()
        self.commit_and_remove()
        self.git("config", "log.showRoot", "false")
        self.assertFinds(self.just("secrets"), "the history")

    def test_secret_scan_line_endings(self):
        # As on Windows. With the second git refuses a file whose line endings it would change.
        self.git("config", "core.autocrlf", "true")
        self.git("config", "core.safecrlf", "true")
        self.append("README.md", f"Planted.\r\n{SECRET}\n")
        self.assertFinds(self.just("secrets"), "the working copy")

    def damage(self, blob):
        path = os.path.join(self.copy, ".git", "objects", blob[:2], blob[2:].strip())
        os.chmod(path, 0o600)
        os.remove(path)

    def test_secret_scan_stopped(self):
        """A damaged repository. Git fails in each scan, and gitleaks succeeds all the same."""
        self.append("README.md", "Planted.\n")
        self.git("add", "README.md")
        self.damage(self.git("rev-parse", "HEAD:README.md"))
        # ERR, because gitleaks may have scanned a part before git failed.
        texts = [
            f"gitleaks for {scan} has not checked everything, its output has: ERR"
            for scan in ("the history", "the staged changes", "the working copy")
        ]
        self.assertFails(self.just("secrets"), *texts)

    def test_secret_scan_not_started(self):
        """Git cannot put together what is staged, so there is nothing for gitleaks to look at."""
        self.add_secret()
        self.damage(self.git("rev-parse", ":notes.txt"))
        self.assertFails(self.just("secrets", "--staged"), "git cannot put together the staged changes")

    def test_secret_scan_no_index(self):
        # Without it nothing is staged and no file is tracked, so both scans would find nothing.
        os.remove(os.path.join(self.copy, ".git", "index"))
        self.append("README.md", f"{SECRET}\n")
        self.assertFails(
            self.just("secrets"),
            "no index, so the staged changes cannot be scanned",
            "no index, so the working copy cannot be scanned",
        )

    def test_secret_scan_nothing_in_history(self):
        shutil.rmtree(os.path.join(self.copy, ".git"))
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "empty")
        self.assertFails(self.just("secrets"), "the history has not checked everything", "0 commits scanned")

    def test_secret_scan_conflict(self):
        for branch, text in (("side", "side\n"), ("main", "main\n")):
            self.git("checkout", "-q", *(["-b"] if branch == "side" else []), branch)
            self.write("README.md", text)
            self.git("commit", "-q", "-a", "-m", branch)
        subprocess.run(["git", "merge", "-q", "side"], cwd=self.copy, env=self.env, capture_output=True)
        self.append("README.md", f"{SECRET}\n")
        # What is staged cannot be scanned. The working copy can, conflict and all.
        self.assertFinds(self.just("secrets"), "the working copy")
        self.assertFails(
            self.just("secrets", "--staged"), "README.md: unmerged", "git cannot put together the staged changes",
        )

    def test_secret_scan_other_repository(self):
        # Variables that would point the scan at a clean repository or index, or at other settings.
        self.git("clone", "-q", self.copy, "../clean")
        clean = os.path.join(self.tmp, "clean", ".git")
        self.write("../weak.toml", 'title = "no rules"\n')
        self.add_secret()
        for name, value in (
            ("GIT_DIR", clean),
            ("GIT_INDEX_FILE", os.path.join(clean, "index")),
            ("GIT_CONFIG_PARAMETERS", "'color.diff'='always'"),
            ("GITLEAKS_CONFIG", os.path.join(self.tmp, "weak.toml")),
            ("GITLEAKS_CONFIG_TOML", 'title = "no rules"'),
        ):
            with self.subTest(name=name):
                env = dict(self.env, **{name: value})
                self.assertFinds(self.just("secrets", env=env), "the staged changes", "the working copy")

    def test_secret_scan_replaced_commit(self):
        self.add_secret()
        self.git("commit", "-q", "-m", "planted")
        self.git("replace", "HEAD", "HEAD~1")
        self.git("reset", "-q", "--hard")
        self.assertFinds(self.just("secrets"), "the history")

    def test_shallow_clone(self):
        self.git("commit", "-q", "--allow-empty", "-m", "second")
        uri = pathlib.Path(self.copy).as_uri()
        self.git("clone", "-q", "--depth", "1", uri, "../shallow")
        self.copy = os.path.join(self.tmp, "shallow")
        self.assertFails(self.just("secrets"), "shallow")

    def test_no_repository(self):
        shutil.rmtree(os.path.join(self.copy, ".git"))
        self.assertFails(self.just("secrets"), "not a git repository")
        # Git also looks further up, where the history of something else would be scanned.
        self.git("init", "-q", "-b", "main", cwd=self.tmp)
        self.git("commit", "-q", "--allow-empty", "-m", "outer", cwd=self.tmp)
        self.assertFails(self.just("secrets"), "not a git repository")

    # The hook

    def commit(self, *args, env=None, cwd=None):
        done = subprocess.run(
            ["git", "commit", "-m", "planted", *args], cwd=cwd or self.copy, env=env or self.env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=1800,
        )
        return done.returncode, done.stdout

    def commit_with_spike(self, *args):
        with SPIKE_LOCK:
            self.touch_crates()
            return self.commit(*args, env=dict(self.env, CARGO_TARGET_DIR=SPIKE_BUILD))

    def set_up(self):
        self.assertPasses(self.just("setup"))
        self.head = self.git("rev-parse", "HEAD")

    def assertRefused(self, result, *texts):
        self.assertFails(result, *texts)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head, "a commit was made")

    def assertAccepted(self, result, *texts):
        self.assertPasses(result, *texts)
        self.assertNotEqual(self.git("rev-parse", "HEAD"), self.head, "no commit was made")

    def hooks_folder(self):
        """Where git has to look for hooks: in the main checkout."""
        return os.path.realpath(self.copy).replace(os.sep, "/") + "/.githooks"

    def add_worktree(self, branch, *start):
        self.git("worktree", "add", "-q", f"../{branch}", *start, branch)
        return os.path.join(self.tmp, branch)

    def test_setup(self):
        folder = self.hooks_folder()
        self.set_up()
        self.assertEqual(self.git("config", "--local", "core.hooksPath"), f"{folder}\n")
        self.git("config", "--unset", "core.hooksPath")
        main = self.copy
        self.copy = self.add_worktree("other", "-b")
        self.set_up()
        self.assertEqual(self.git("config", "--local", "core.hooksPath"), f"{folder}\n")
        # A setting of one worktree comes first, so there the hook would still be off.
        self.git("config", "extensions.worktreeConfig", "true")
        self.git("config", "--worktree", "core.hooksPath", ".githooks")
        self.assertFails(self.just("setup"), "the pre-commit hook is still off: core.hooksPath is .githooks")
        self.git("config", "--worktree", "--unset", "core.hooksPath")
        self.git("config", "--local", "--unset", "core.hooksPath")
        # The hook of this worktree is still there, but not the one that would run.
        missing = f"{folder}/pre-commit is missing or not executable"
        hook = os.path.join(main, HOOK)
        if sys.platform != "win32":
            # Git leaves out a hook that is not executable, and the commit goes ahead.
            os.chmod(hook, 0o644)
            self.assertFails(self.just("setup"), missing)
        os.remove(hook)
        self.assertFails(self.just("setup"), missing)
        self.copy = main
        self.assertFails(self.just("setup"), missing)
        # The folder above such a one is not a checkout.
        self.git("restore", HOOK)
        self.git("init", "-q", "--separate-git-dir", "../elsewhere")
        self.assertFails(self.just("setup"), "elsewhere", "is not named .git")
        self.assertEqual(self.git("config", "--local", "--default", "none", "--get", "core.hooksPath"), "none\n")

    def test_hook_off(self):
        off = "warning: the pre-commit hook is off, run just setup"
        folder = self.hooks_folder()

        def assertWarns(*expected):
            code, output = self.just("tools")
            self.assertPasses((code, output))
            self.assertEqual([line for line in output.splitlines() if "warning" in line], list(expected))

        assertWarns(off)
        # Git takes this one from the branch that is checked out, with every other hook there.
        self.git("config", "core.hooksPath", ".githooks")
        assertWarns(f"{off}: core.hooksPath is .githooks, not {folder}")
        self.set_up()
        assertWarns()
        missing = f"{off}: {folder}/pre-commit is missing or not executable"
        if sys.platform != "win32":
            os.chmod(os.path.join(self.copy, HOOK), 0o644)
            assertWarns(missing)
        os.remove(os.path.join(self.copy, HOOK))
        assertWarns(missing)

    def test_hooks_of_a_branch(self):
        """Only the hook of the main checkout runs, whatever the branch of a worktree has."""
        ran = os.path.join(self.tmp, "ran")
        self.git("checkout", "-q", "-b", "with")
        for name in ("pre-commit", "post-checkout", "post-index-change", "post-commit"):
            self.write(f".githooks/{name}", f"#!/bin/sh\necho {name} >> '{ran}'\n")
            os.chmod(os.path.join(self.copy, ".githooks", name), 0o755)
        self.git("add", ".githooks")
        self.git("commit", "-q", "-m", "hooks")
        self.git("checkout", "-q", "main")
        self.git("checkout", "-q", "-b", "without")
        self.git("rm", "-q", "-r", ".githooks")
        self.git("commit", "-q", "-m", "no hooks")
        self.git("checkout", "-q", "main")
        self.set_up()
        main = self.copy
        for branch in ("with", "without"):
            with self.subTest(branch=branch):
                self.copy = main
                self.copy = self.add_worktree(branch)
                self.head = self.git("rev-parse", "HEAD")
                self.append("README.md", f"{SECRET}\n")
                self.assertRefused(self.commit("-a"), RULE)
                self.git("reset", "-q", "--hard")
                self.append("README.md", "Planted.\n")
                self.assertAccepted(self.commit("-a"), "== gitleaks, the staged changes")
                self.assertFalse(os.path.exists(ran), "a hook of the branch ran")

    def test_hook_unreadable_file(self):
        self.write("old.zip", "Planted.\n")
        self.git("add", "-f", "old.zip")
        self.git("commit", "-q", "-m", "old")
        self.set_up()
        self.write("new.zip", "Planted.\n")
        self.git("add", "-f", "new.zip")
        result = self.commit()
        self.assertRefused(result)
        self.assertUnreadable(result, ["new.zip"])
        self.git("reset", "-q", "--hard")
        # To take one away is no reason to refuse the commit.
        self.git("rm", "-q", "old.zip")
        self.assertAccepted(self.commit(), "== gitleaks, the staged changes")

    def test_hook_mode(self):
        listed = subprocess.run(
            ["git", "ls-files", "--stage", "--", HOOK],
            cwd=ROOT, env=self.env, capture_output=True, text=True,
        ).stdout
        # Before it is committed only the copy has it, with the mode of the file.
        listed = listed or self.git("ls-files", "--stage", "--", HOOK)
        self.assertEqual(listed.split()[0], "100755")

    def test_hook_accepts(self):
        self.set_up()
        self.append("tools/netem/src/lib.rs", "// Planted.\n")
        self.git("add", "-A")
        self.assertAccepted(
            self.commit_with_spike(), "== tools in ", "== manifests", "== cargo fmt", "== shfmt",
            "== cargo clippy", "== shellcheck", "== gitleaks, the staged changes",
        )

    def test_hook_refuses(self):
        self.set_up()
        for path, text, reason in (
            ("tools/netem/src/lib.rs", BADLY_FORMATTED, "planted_format"),
            ("tools/netem/src/lib.rs", CLIPPY_WARNING, "len_zero"),
            ("tools/netem/Cargo.toml", "\n[lib]\ntest = false\n", "has `lib`"),
            (HOOK, "echo $HOME\n", "SC2086"),
            ("README.md", f"{SECRET}\n", RULE),
        ):
            with self.subTest(reason=reason):
                self.git("reset", "-q", "--hard", self.head.strip())
                self.append(path, text)
                self.git("add", "-A")
                self.assertRefused(self.commit_with_spike(), reason)

    def test_hook_partly_staged(self):
        self.set_up()
        for path, bad in (
            ("tools/netem/src/lib.rs", BADLY_FORMATTED),
            ("Cargo.lock", "\n# planted\n"),
            (HOOK, "echo $HOME\n"),
        ):
            with self.subTest(path=path):
                self.git("reset", "-q", "--hard", self.head.strip())
                good = self.read(path)
                self.append(path, bad)
                self.git("add", path)
                self.write(path, good)
                self.assertRefused(self.commit(), f"{path}: has changes that are not staged")

    def test_hook_other_index(self):
        """`git commit -a` and `git commit PATH` commit an index of their own, not the usual one."""
        self.set_up()
        for args in (["-a"], ["README.md"]):
            with self.subTest(args=args):
                self.append("README.md", f"{SECRET}\n")
                self.assertRefused(self.commit(*args), RULE)
                self.git("reset", "-q", "--hard")
        # Rust files are found there too, or format and lint would be skipped.
        self.append("tools/netem/src/lib.rs", BADLY_FORMATTED)
        self.assertRefused(self.commit("-a"), "planted_format")
        self.git("reset", "-q", "--hard")
        # The usual index has a secret, but it is not part of this commit.
        self.add_secret()
        self.append("README.md", "Planted.\n")
        self.assertAccepted(self.commit("README.md"), "== gitleaks, the staged changes")

    def test_hook_in_worktree(self):
        # Git gives the hook a GIT_DIR here, which it does not in the main checkout.
        self.set_up()
        self.git("worktree", "add", "-q", "-b", "other", "../other")
        other = os.path.join(self.tmp, "other")
        self.append("../other/README.md", "Planted.\n")
        self.assertPasses(self.commit("-a", cwd=other), f"== tools in {os.path.realpath(other)}")
        head = self.git("rev-parse", "other")
        self.append("../other/README.md", f"{SECRET}\n")
        self.assertFails(self.commit("-a", cwd=other), RULE)
        self.assertEqual(self.git("rev-parse", "other"), head)
        self.copy = other
        self.assertFinds(self.just("secrets"), "the working copy")

    def test_hook_skips_only_without_code(self):
        self.set_up()
        self.append("README.md", "Planted.\n")
        code, output = self.commit("-a")
        self.assertAccepted((code, output), "no Rust, Cargo or shell file is staged", "== gitleaks")
        self.assertNotIn("== cargo", output)

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_hook_cannot_run(self):
        self.set_up()
        folder, env = self.fake_tools()
        self.append("README.md", "Planted.\n")
        os.remove(os.path.join(folder, "just"))
        self.assertRefused(
            self.commit("-a", env=env), "just is not on PATH", "graphical git client", "docs/toolchains.md",
        )
        os.symlink(JUST, os.path.join(folder, "just"))
        for name in ("env", "sed"):
            os.symlink(shutil.which(name), os.path.join(folder, name))
        for program in ("env", "sed", "python3", "shellcheck", "gitleaks"):
            with self.subTest(program=program):
                path = os.path.join(folder, program)
                os.rename(path, f"{path}-away")
                self.assertRefused(self.commit("-a", env=env), program)
                os.rename(f"{path}-away", path)
        # So it was the missing program each time.
        self.assertAccepted(self.commit("-a", env=env))

    def test_hook_switched_off(self):
        # Variables with which just runs nothing, or another justfile.
        self.set_up()
        self.write("../justfile", "pre-commit:\n    @echo planted\n")
        self.append("README.md", f"{SECRET}\n")
        for name, value in (
            ("JUST_DRY_RUN", "true"), ("JUST_JUSTFILE", os.path.join(self.tmp, "justfile")),
        ):
            # The first comes before the other in the list, and has the sign that ends some output.
            for first in ({}, {"AAA": r"C:\cygwin"}):
                with self.subTest(name=name, first=first):
                    self.git("reset", "-q", "--soft", self.head.strip())
                    self.assertRefused(self.commit("-a", env={**first, **self.env, name: value}), RULE)
        # just also looks for a justfile further up.
        os.remove(os.path.join(self.copy, "justfile"))
        code, output = self.commit("-a")
        self.assertRefused((code, output), "justfile")
        self.assertNotIn("planted\n", output)

    # Unsafe code

    def test_geiger_reports(self):
        code, output = self.just("geiger")
        self.assertPasses((code, output))
        lines = output.splitlines()
        skipped = f"== cargo geiger, {SPIKE}/Cargo.toml: skipped, it builds only on macOS"
        spike = [] if sys.platform != "darwin" else ["stream-spike 0.1.0"]
        for crate in ("netem 0.1.0", *spike):
            self.assertTrue(any(line.endswith(f" {crate}") for line in lines), output)
        self.assertEqual(skipped in lines, sys.platform != "darwin", output)
        # A second run, which finds what the first has built, and as on a system where the spike does
        # not build.
        script = (
            "import runpy, subprocess, sys; sys.platform = 'linux'; sys.argv = ['checks.py', 'geiger'];"
            "runpy.run_path('tools/checks.py', run_name='__main__')"
        )
        done = subprocess.run(
            [sys.executable, "-P", "-B", "-c", script], cwd=self.copy, env=self.env,
            capture_output=True, text=True, timeout=600,
        )
        self.assertPasses((done.returncode, done.stdout + done.stderr), skipped)
        # cargo geiger cleans the build folder it uses, so it has one of its own.
        self.assertTrue(os.path.isdir(os.path.join(self.copy, "target", "geiger")))
        if sys.platform == "win32":
            return
        # A tool that says nothing and succeeds has checked nothing.
        env = self.program("cargo-geiger", "echo cargo-geiger")
        self.assertFails(
            self.just("geiger", env=env), "tools/netem/Cargo.toml: cargo geiger printed no report",
        )

    # Manifests

    def test_private_crate_with_licence(self):
        self.add_crate("tools/copied", "copied", package='license = "GPL-3.0-only"\n')
        self.append(NETEM_MANIFEST, '\n[dependencies]\ncopied = { path = "../copied" }\n')
        self.update_lock()
        self.assertFails(self.just("manifests"), f"tools/copied/Cargo.toml: {OWN_LICENCE}")

    def test_uncovered_crate(self):
        self.add_crate("tools/stray", "stray", member=False)
        self.assertFails(
            self.just("manifests"),
            "tools/stray/Cargo.toml: not the root, a workspace member or a spike",
        )

    def test_untracked_path_dependency(self):
        # No publish = false could be trusted here: nothing reads these manifests.
        copied = (
            '[package]\nname = "copied"\nversion = "0.1.0"\nedition = "2024"\n'
            'publish = false\nlicense = "GPL-3.0-only"\n'
        )
        spike = f"{SPIKE}/Cargo.toml"
        originals = {path: self.read(path) for path in (NETEM_MANIFEST, spike)}
        for manifest, folder, dependency in (
            (NETEM_MANIFEST, "../outside", "../../../outside"),
            (spike, f"{SPIKE}/copied", "copied"),
        ):
            with self.subTest(manifest=manifest):
                self.write(f"{folder}/Cargo.toml", copied)
                self.write(f"{folder}/src/lib.rs", "")
                line = f'copied = {{ path = "{dependency}" }}\n'
                if manifest == spike:
                    self.replace(manifest, "[dependencies]\n", f"[dependencies]\n{line}")
                else:
                    self.append(manifest, f"\n[dev-dependencies]\n{line}")
                self.assertFails(
                    self.just("manifests"), f"{manifest}: depends on copied, whose Cargo.toml is not checked",
                )
                self.write(manifest, originals[manifest])
                shutil.rmtree(os.path.join(self.copy, folder))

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
            (OWN_LICENCE, in_package('license = "MIT"')),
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

    @unittest.skipIf(sys.platform == "win32", "Windows has no such file names")
    def test_control_characters(self):
        """A name must not end the line of its problem, nor tell the terminal to hide it."""
        name, shown = "odd\n\x1b[2K\x9b", "odd\\n\\x1b[2K\\x9b"
        self.add_crate(f"tools/{name}", "stray", member=False)
        code, output = self.just("manifests")
        self.assertFails((code, output))
        self.assertIn(
            f"tools/{shown}/Cargo.toml: not the root, a workspace member or a spike", output.splitlines(),
        )
        self.assertNotRegex(output, r"[\x1b\x9b]")
        self.write(f"{name}.p8", f"{SECRET}\n")
        self.git("add", "-f", "-A")
        code, output = self.just("secrets")
        # Gitleaks prints the name too.
        self.assertFinds((code, output), "the staged changes", "the working copy")
        self.assertUnreadable((code, output), [f"{shown}.p8"])
        self.assertNotRegex(output, r"[\x1b\x9b]")

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_metadata_fails(self):
        self.replace(f"{SPIKE}/Cargo.toml", 'version = "', 'version = "planted')
        result = self.just("manifests")
        # What Cargo says stays readable, on lines of its own.
        self.assertFails(result, "while parsing major version number\n")
        self.assertIn(f"{SPIKE}/Cargo.toml: cargo metadata failed", result[1].splitlines())
        # A stand-in, because the real one has no such characters in what it says.
        env = self.program("cargo", "printf 'planted\\033[2K\\n' >&2\nexit 1")
        self.assertFails(self.just("manifests", env=env), "planted\\x1b[2K\n", "\ncargo metadata failed\n")

    def test_submodule(self):
        commit = self.git("rev-parse", "HEAD").strip()
        self.git("update-index", "--add", "--cacheinfo", f"160000,{commit},tools/other")
        self.assertFails(self.just("manifests"), "tools/other: is a submodule")

    def test_manifests_nothing_to_check(self):
        root = self.read("Cargo.toml")
        self.write("Cargo.toml", '[workspace]\nresolver = "3"\nmembers = []\nexclude = ["spikes", "tools"]\n')
        self.assertFails(self.just("manifests"), "no workspace members")
        self.write("Cargo.toml", root)
        shutil.rmtree(os.path.join(self.copy, ".git"))
        self.git("init", "-q", "-b", "main")
        self.assertFails(self.just("manifests"), "no tracked Cargo.toml")

    # Python

    def test_planted_module(self):
        """A file beside the scripts must not be loaded in place of a module of Python."""
        self.append(NETEM_MANIFEST, '\n[lints.rust]\nunused = "allow"\n')
        for name, text in (
            ("tomllib", "def load(file):\n    return {}\n"), ("json", "raise SystemExit(0)\n"),
        ):
            with self.subTest(name=name):
                self.write(f"tools/{name}.py", text)
                self.assertFails(self.just("manifests"), f"{NETEM_MANIFEST}: has `lints`")
                os.remove(os.path.join(self.copy, "tools", f"{name}.py"))
        # A folder in this variable comes before the modules of Python as well.
        self.write("json.py", "raise SystemExit(0)\n")
        self.assertFails(
            self.just("manifests", env=dict(self.env, PYTHONPATH=self.copy)), f"{NETEM_MANIFEST}: has `lints`",
        )
        # The tests load other modules.
        self.write("tools/unittest.py", "raise SystemExit(0)\n")
        self.assertFails(self.just("test-checks", "no_such_case"), "no such case: no_such_case")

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
        for name, version in TOOLS:
            self.program(name, f"echo '{name} {version}'")
        # An empty Cargo home, or Cargo would find the real subcommands there first.
        env = dict(self.env, PATH=folder, CARGO_HOME=os.path.join(self.tmp, "cargo-home"))
        return folder, env

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_wrong_version(self):
        _, env = self.fake_tools()
        self.assertPasses(self.just("tools", env=env), "== tools in ")
        for name, version in TOOLS:
            with self.subTest(tool=name):
                for wrong in ("0.0.1", f"{version}-nightly", "and no version"):
                    self.program(name, f"echo '{name} {wrong}'")
                    self.assertFails(self.just("tools", env=env), f"wrong version: {name}", version)
                self.program(name, f"echo '{name} {version}'")

    @unittest.skipIf(sys.platform == "win32", NEEDS_SH)
    def test_missing_tool(self):
        folder, env = self.fake_tools()
        for name, version in TOOLS:
            with self.subTest(tool=name):
                os.remove(os.path.join(folder, name))
                self.assertFails(self.just("tools", env=env), f"not found or does not run: {name}")
                self.program(name, f"echo '{name} {version}'")

    def test_documented_versions(self):
        """The table in docs/toolchains.md names the same tools and versions as `just tools`."""
        rows = [
            [cell.strip() for cell in line.strip("|").split("|")]
            for line in self.read("docs/toolchains.md").splitlines() if line.startswith("|")
        ]
        start = next(i for i, row in enumerate(rows) if row[:3] == ["Tool", "Version", "Licence"]) + 2
        tools = list(itertools.takewhile(lambda row: row[0] != "File", rows[start:]))
        documented = {row[0]: row[1] for row in tools}
        self.assertEqual(len(documented), len(tools), "a tool is there twice")
        # Not in use yet. rustc has a table of its own.
        for name in ("actionlint", "cargo-fuzz"):
            documented.pop(name, None)
        documented["rustc"] = next(row[1] for row in rows if row[0] == "Stable").split(",")[0]
        self.assertEqual(documented, dict(TOOLS))

    def test_old_python(self):
        script = (
            "import runpy, sys; sys.version_info = (3, 10, 0); sys.argv = ['checks.py', 'tools'];"
            "runpy.run_path('tools/checks.py', run_name='__main__')"
        )
        done = subprocess.run(
            [sys.executable, "-P", "-B", "-c", script], cwd=self.copy, env=self.env,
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
