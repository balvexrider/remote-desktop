# The local checks of guide section 2.6.

# Stops at the first failure. A new check is added to this line only, check-all reads it.
check: tools manifests fmt lint deps test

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
    exit $failed

# Licences, sources, known vulnerabilities and unused dependencies. `--only NAME` runs one part.
# A stated limit: cargo machete does not look at dev, build or target-specific dependencies.
deps *args:
    @python3 -B tools/checks.py deps {{ args }}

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

# Shows that each check fails for its own fault. `names` picks some of the cases.
test-checks *names:
    python3 -B tools/test_checks.py {{ names }}
