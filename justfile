# The local checks of guide section 2.6.

# Flags for rustc could switch off the warnings of clippy. Cargo takes these before all others, also
# before those in the user's own settings, and an empty value means no flags.
# Not for Miri and fuzzing: cargo fuzz gives rustc its own flags in RUSTFLAGS, which this would undo.
export CARGO_ENCODED_RUSTFLAGS := ""

# These name another folder for the settings of clippy, another program in place of rustfmt, and
# folders in which Python looks for a module before its own.
unexport CLIPPY_CONF_DIR
unexport RUSTFMT
unexport PYTHONPATH

# For Miri and fuzzing only. Everything else uses the toolchain of rust-toolchain.toml.
nightly := "nightly-2026-12-15"

# Stops at the first failure. `deps` and `secrets` come before what builds the code of a dependency.
# check-all reads this line. docs/toolchains.md, "Adding a check, a crate or a spike", says what else
# a new check needs. The body also runs when just was told to leave the checks out, so it says nothing
# about them. It can see the variable for that, but not the option.
check: tools manifests fmt deps secrets lint test coverage
    @if [ -n "${JUST_NO_DEPS+set}" ]; then echo "JUST_NO_DEPS is set, so the checks may not have run"; exit 1; fi

# Runs every check of `check`, then names those that failed.
check-all:
    @names="$({{ quote(just_executable()) }} --show check | sed -n 's/^check: *//p')"; \
    if [ -z "$names" ]; then echo "check lists no checks"; exit 1; fi; \
    failed=""; \
    for name in $names; do \
        more=""; \
        if [ "$name" = test ]; then more=--no-fail-fast; fi; \
        {{ quote(just_executable()) }} "$name" $more || failed="$failed $name"; \
    done; \
    if [ -n "$failed" ]; then echo "failed:$failed"; exit 1; fi; \
    echo "all checks passed"

# Every tool is there, in the pinned version.
tools:
    @python3 -B tools/checks.py tools

# No manifest switches a check off or leaves a crate out.
manifests:
    @python3 -B tools/checks.py manifests

# Every part of fmt, lint and test runs, so that one failure does not hide the next.
fmt:
    @failed=0; \
    echo "== cargo fmt"; \
    cargo fmt --all --check || failed=1; \
    for manifest in spikes/*/Cargo.toml; do \
        if [ ! -f "$manifest" ]; then echo "no spikes/*/Cargo.toml found"; exit 1; fi; \
        echo "== cargo fmt, $manifest"; \
        cargo fmt --manifest-path "$manifest" --all --check || failed=1; \
    done; \
    echo "== shfmt"; \
    shfmt -d -i 4 .githooks/pre-commit || failed=1; \
    exit $failed

lint:
    @failed=0; \
    echo "== cargo clippy"; \
    cargo clippy --workspace --all-targets --all-features --locked -- -D warnings || failed=1; \
    for manifest in spikes/*/Cargo.toml; do \
        if [ ! -f "$manifest" ]; then echo "no spikes/*/Cargo.toml found"; exit 1; fi; \
        if [ "$manifest" = spikes/stream-spike/Cargo.toml ] && [ "{{ os() }}" != macos ]; then \
            echo "== cargo clippy, $manifest: skipped, it builds only on macOS"; \
            continue; \
        fi; \
        echo "== cargo clippy, $manifest"; \
        cargo clippy --manifest-path "$manifest" --workspace --all-targets --all-features --locked -- -D warnings || failed=1; \
    done; \
    echo "== shellcheck"; \
    SHELLCHECK_OPTS= shellcheck --norc .githooks/pre-commit || failed=1; \
    exit $failed

# Licences, sources, known vulnerabilities and unused dependencies. `--only NAME` runs one part.
# A stated limit: cargo machete does not look at dev, build or target-specific dependencies.
deps *args:
    @python3 -B tools/checks.py deps {{ args }}

# The history, the staged changes and those that are not staged. `--staged` scans only the second.
# A stated limit: a file that git does not track is not scanned until it is staged.
secrets *args:
    @python3 -B tools/checks.py secrets {{ args }}

# Turns the pre-commit hook of the main checkout on, for this repository and all its worktrees.
setup:
    @python3 -B tools/checks.py setup

# What the hook runs. Everything runs unless `staged` says that there is no code to check.
pre-commit:
    @staged="$(python3 -B tools/checks.py staged)" || { echo "$staged"; exit 1; }; \
    echo "$staged"; \
    {{ quote(just_executable()) }} tools || exit 1; \
    case "$staged" in \
        *"no Rust, Cargo or shell file is staged"*) echo "manifests, fmt and lint are skipped";; \
        *) {{ quote(just_executable()) }} manifests fmt lint || exit 1;; \
    esac; \
    {{ quote(just_executable()) }} secrets --staged

# Reports the unsafe code of each crate and its dependencies. Not part of `check`.
geiger:
    @python3 -B tools/checks.py geiger

# `args` go to cargo test.
test *args:
    @failed=0; \
    echo "== cargo test"; \
    cargo test --workspace --all-features --locked {{ args }} || failed=1; \
    echo "== guard self-checks"; \
    python3 -B .claude/hooks/test_guard.py || failed=1; \
    exit $failed

# Fails below 80% of lines, and without a crate or a test to measure.
coverage:
    @echo "== cargo llvm-cov"; \
    cargo llvm-cov --workspace --all-features --locked --summary-only --fail-under-lines 80

# Miri and fuzzing are not part of `check`. Each recipe looks in the Rust files, untracked ones too,
# for what it is there for, so it starts to run when there is some. Any use of the word counts, so
# that a doubt runs the tool. Spikes are thrown away, so their unsafe code does not count.
# `git grep` answers "none" for what it cannot read, so anything it says means that it does not know.
miri *args:
    @found=0; said="$(git grep --no-recurse-submodules --untracked -qwF unsafe -- '*.rs' ':(exclude)spikes' 2>&1)" || found=$?; \
    if [ -n "$said" ]; then echo "$said"; found=2; fi; \
    if [ $found = 1 ]; then echo 'no crate has `unsafe` code, so there is nothing for Miri to check'; exit 1; fi; \
    if [ $found != 0 ]; then echo "cannot search the Rust files"; exit 1; fi; \
    echo "== cargo miri"; \
    unset CARGO_ENCODED_RUSTFLAGS; \
    cargo +{{ nightly }} miri {{ args }}

fuzz *args:
    @found=0; said="$(git grep --no-recurse-submodules --untracked -qF 'fuzz_target!' -- '*.rs' 2>&1)" || found=$?; \
    if [ -n "$said" ]; then echo "$said"; found=2; fi; \
    if [ $found = 1 ]; then echo "no crate has a fuzz target, so there is nothing to fuzz"; exit 1; fi; \
    if [ $found != 0 ]; then echo "cannot search the Rust files"; exit 1; fi; \
    echo "== cargo fuzz"; \
    unset CARGO_ENCODED_RUSTFLAGS; \
    cargo +{{ nightly }} fuzz {{ args }}

# Shows that each check fails for its own fault. `names` picks some of the cases.
test-checks *names:
    python3 -B tools/test_checks.py {{ names }}
