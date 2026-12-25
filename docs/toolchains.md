# Toolchains and tools

The tools that `just check` needs, on a development machine and in CI. None of them is shipped with the product. `just tools` compares the installed versions with the table in `tools/checks.py`.

## Rust

| What | Version | Where it is set |
|---|---|---|
| Stable | 1.101.0, with `rustfmt`, `clippy` and `llvm-tools` | `rust-toolchain.toml`. `rustup` installs it |
| Nightly, only for `just fuzz` and `just miri` | nightly-2026-12-15 | `justfile`. Not installed until a crate has `unsafe` code or a fuzz target |

## What has to be there first

- The command line tools of Xcode, for the C compiler, Swift and git: `xcode-select --install`.
- CMake, because the streaming spike builds a library with it: https://cmake.org/download or `brew install cmake`.
- `rustup`, from https://rustup.rs. It installs the version above at the first use in this folder.
- Python 3.11 or later as `python3`. The one that comes with macOS is older, so take it from https://www.python.org/downloads or `brew install python`. The check scripts use its standard library only.
- git 2.31 or later. It is under GPL-2.0 and used only as a tool. Its version is not pinned, and no check compares it.

After the tools below, run `just tools`, then `just setup` for the pre-commit hook, then `just check`. The first run downloads the advisory database, which can take several minutes.

A graphical git client may start the hook with a short `PATH`. If it says that `just` is not on it, add `~/.local/bin` and `~/.cargo/bin` to the `PATH` of the client, or commit in a terminal.

## Tools

| Tool | Version | Licence | How it is installed on an Intel Mac |
|---|---|---|---|
| just | 1.60.0 | CC0-1.0 | Release file |
| cargo-audit | 0.23.0 | MIT or Apache-2.0 | Release file |
| cargo-machete | 0.10.1 | MIT | Release file |
| cargo-llvm-cov | 0.9.4 | MIT or Apache-2.0 | Release file |
| shfmt | 3.15.0 | BSD-3-Clause | Release file |
| shellcheck | 0.12.0 | GPL-3.0-or-later | Release file |
| actionlint | 1.7.12 | MIT | Release file. Used from step 1.7, so `just tools` does not ask for it yet |
| cargo-deny | 0.22.3 | MIT or Apache-2.0 | Built, because the project has no Intel release |
| cargo-geiger | 0.14.0 | MIT or Apache-2.0 | Built |
| gitleaks | 8.30.1 | MIT | Release file |
| cargo-fuzz | 0.13.2 | MIT or Apache-2.0 | With the first fuzz target |

Shellcheck is under the GPL. Guide section 2.5 allows such a tool to run during development. Nothing from it goes into the product.

`just tools` finds a wrong version. It cannot find a program that was tampered with, because it only asks for the version. That is why the files are compared with a hash before they are installed.

## Release files

Each file comes from the GitHub release page of its project. The SHA-256 is the one that GitHub publishes for the file. Compare the downloaded file with it before you unpack it: `shasum -a 256 FILE`. The program then goes into `~/.local/bin`. The file of shfmt is the program itself, so rename it to `shfmt` and make it executable with `chmod +x`.

The folder has to exist and be on the `PATH`. In zsh:

```
mkdir -p ~/.local/bin
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zprofile
```

| File | Release | SHA-256 |
|---|---|---|
| `just-1.60.0-x86_64-apple-darwin.tar.gz` | casey/just 1.60.0 | `b6eb1eac785f2cde6257b5414848e45402151b491ca1fa18db622c7c8554eb77` |
| `cargo-audit-x86_64-apple-darwin-v0.23.0.tgz` | rustsec/rustsec cargo-audit/v0.23.0 | `845ec02452dd233c292be887700ac99a38a697299423081ee0d8ea1a0c961464` |
| `cargo-machete-v0.10.1-x86_64-apple-darwin.tar.gz` | bnjbvr/cargo-machete v0.10.1 | `19c7384d636a27032ff0b4695b67e79b75a366e5c0573b220bd12bc71b59b435` |
| `cargo-llvm-cov-x86_64-apple-darwin.tar.gz` | taiki-e/cargo-llvm-cov v0.9.4 | `00bd9128d1212c7643f7a9251313999f38d4ffa0dc1de309b8a83e92b7c54683` |
| `shfmt_v3.15.0_darwin_amd64` | mvdan/sh v3.15.0 | `443074cbeda9421d3733e33f2600f918f92a0e3386dfd012379a7c933f06e89d` |
| `shellcheck-v0.12.0.darwin.x86_64.tar.xz` | koalaman/shellcheck v0.12.0 | `31b90f7479ff233e612e5a30b8120bd16194bc7453e9dfdbec40328ad791850a` |
| `gitleaks_8.30.1_darwin_x64.tar.gz` | gitleaks/gitleaks v8.30.1 | `dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709` |
| `actionlint_1.7.12_darwin_amd64.tar.gz` | rhysd/actionlint v1.7.12 | `5b44c3bc2255115c9b69e30efc0fecdf498fdb63c5d58e17084fd5f16324c644` |

These are the files for an Intel Mac. Step 1.7 adds those for the other systems.

## Built tools

```
cargo +1.101.0 install --locked --root ~/.local cargo-deny@0.22.3
cargo +1.101.0 install --locked --root ~/.local --features vendored-openssl cargo-geiger@0.14.0
```

## Changing a version

1. Read the release notes, and check that the licence is still the same.
2. Change the version here, in `tools/checks.py` and in `tools/test_checks.py`. For Rust also change `rust-toolchain.toml`, and for the nightly toolchain the `justfile`.
3. For cargo-audit, cargo-machete and gitleaks, look at the messages in which they say that they left something out. `tools/checks.py` searches their output for them, and a new version may word them differently.
   Look also at the files from which cargo-deny, cargo-audit and gitleaks take exceptions, and at the paths that gitleaks skips by default. `tools/checks.py` refuses those that it knows. Two copies in `tools/test_checks.py` go with that: the words in `test_audit_old_index` and the list `SKIPPED`.
4. Run `just check` and `just test-checks`.

These files are on the locked list of ADR 0002, so the owner merges the change.

## Adding a check, a crate or a spike

- A check: a recipe and its name in the line `check:` of the `justfile`, a case in `tools/test_checks.py` that plants the fault, the list of headings in `test_clean_copy_passes`, `JUST_READ` in the guard so that reviewers can run it, and the section "Commands" in `CLAUDE.md`. A new script or settings file also goes on the locked list, in the guard and in ADR 0002. Both changes to the guard need a case in `.claude/hooks/test_guard.py`.
- A crate: a folder in `members` of the root `Cargo.toml`, with `edition = "2024"` and `publish = false`. `just manifests` names every key that is not allowed.
- A spike: `spikes/NAME` with its own `Cargo.toml` and `Cargo.lock`. The checks find it, and the lists of spikes in `tools/test_checks.py` need its name. One that builds on a single system is also named in `tools/checks.py` and in the recipe `lint`.
- A tool: the tables above, `tools/checks.py` and `tools/test_checks.py`.
