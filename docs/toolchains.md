# Toolchains and tools

The tools that `just check` needs, on a development machine and in CI. None of them is shipped with the product. `just tools` compares the installed versions with the table in `tools/checks.py`.

## Rust

| What | Version | Where it is set |
|---|---|---|
| Stable | 1.101.0, with `rustfmt`, `clippy` and `llvm-tools` | `rust-toolchain.toml`. `rustup` installs it |
| Nightly, only for `just fuzz` and `just miri` | nightly-2026-12-15 | `justfile`. Not installed until a crate has `unsafe` code or a fuzz target |

Python 3.11 or later runs the check scripts. They use its standard library only. The secret scan needs git 2.31 or later. No check compares the version of git.

## Tools

| Tool | Version | Licence | How it is installed on an Intel Mac |
|---|---|---|---|
| just | 1.60.0 | CC0-1.0 | Release file |
| cargo-audit | 0.23.0 | MIT or Apache-2.0 | Release file |
| cargo-machete | 0.10.1 | MIT | Release file |
| cargo-llvm-cov | 0.9.4 | MIT or Apache-2.0 | Release file |
| shfmt | 3.15.0 | BSD-3-Clause | Release file |
| shellcheck | 0.12.0 | GPL-3.0 | Release file |
| actionlint | 1.7.12 | MIT | Release file. Used from step 1.7, so `just tools` does not ask for it yet |
| cargo-deny | 0.22.3 | MIT or Apache-2.0 | Built, because the project has no Intel release |
| cargo-geiger | 0.14.0 | MIT or Apache-2.0 | Built |
| gitleaks | 8.30.1 | MIT | Homebrew |
| cargo-fuzz | 0.13.2 | MIT or Apache-2.0 | With the first fuzz target |

Shellcheck is under the GPL. Guide section 2.5 allows such a tool to run during development. Nothing from it goes into the product.

## Release files

Each file comes from the GitHub release page of its project. The SHA-256 is the one that GitHub publishes for the file, and the downloaded file is compared with it before it is unpacked. The program then goes into `~/.local/bin`, which must be on the `PATH`.

| File | Release | SHA-256 |
|---|---|---|
| `just-1.60.0-x86_64-apple-darwin.tar.gz` | casey/just 1.60.0 | `b6eb1eac785f2cde6257b5414848e45402151b491ca1fa18db622c7c8554eb77` |
| `cargo-audit-x86_64-apple-darwin-v0.23.0.tgz` | rustsec/rustsec cargo-audit/v0.23.0 | `845ec02452dd233c292be887700ac99a38a697299423081ee0d8ea1a0c961464` |
| `cargo-machete-v0.10.1-x86_64-apple-darwin.tar.gz` | bnjbvr/cargo-machete v0.10.1 | `19c7384d636a27032ff0b4695b67e79b75a366e5c0573b220bd12bc71b59b435` |
| `cargo-llvm-cov-x86_64-apple-darwin.tar.gz` | taiki-e/cargo-llvm-cov v0.9.4 | `00bd9128d1212c7643f7a9251313999f38d4ffa0dc1de309b8a83e92b7c54683` |
| `shfmt_v3.15.0_darwin_amd64` | mvdan/sh v3.15.0 | `443074cbeda9421d3733e33f2600f918f92a0e3386dfd012379a7c933f06e89d` |
| `shellcheck-v0.12.0.darwin.x86_64.tar.xz` | koalaman/shellcheck v0.12.0 | `31b90f7479ff233e612e5a30b8120bd16194bc7453e9dfdbec40328ad791850a` |
| `actionlint_1.7.12_darwin_amd64.tar.gz` | rhysd/actionlint v1.7.12 | `5b44c3bc2255115c9b69e30efc0fecdf498fdb63c5d58e17084fd5f16324c644` |

Step 1.7 adds the files for the other systems.

## Built tools

```
cargo +1.101.0 install --locked --root ~/.local cargo-deny@0.22.3
cargo +1.101.0 install --locked --root ~/.local --features vendored-openssl cargo-geiger@0.14.0
```

## Changing a version

1. Read the release notes, and check that the licence is still the same.
2. Change the version here, in `tools/checks.py` and in `tools/test_checks.py`. For Rust also change `rust-toolchain.toml`, and for the nightly toolchain the `justfile`.
3. For cargo-audit, cargo-machete and gitleaks, look at the messages in which they say that they left something out. `tools/checks.py` searches their output for them, and a new version may word them differently.
4. Run `just check` and `just test-checks`.

These files are on the locked list of ADR 0002, so the owner merges the change.
