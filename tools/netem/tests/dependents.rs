//! Keeps this crate out of products.

use std::process::Command;

/// Lists every crate of the workspace that needs `netem` to build, on any platform and with any
/// feature. Development dependencies are allowed, so they are left out.
#[test]
fn no_crate_needs_netem_outside_its_tests() {
    let tree = Command::new(env!("CARGO"))
        .current_dir(env!("CARGO_MANIFEST_DIR"))
        .args(["tree", "--workspace", "--locked", "--offline"])
        .args(["--all-features", "--target", "all"])
        .args(["-e", "normal,build", "--prefix", "none", "-i", "netem"])
        .output()
        .expect("run cargo");
    let errors = String::from_utf8_lossy(&tree.stderr);
    assert!(tree.status.success(), "cargo tree failed: {errors}");
    let crates = String::from_utf8_lossy(&tree.stdout);
    let only_netem = crates.starts_with("netem ") && crates.lines().count() == 1;
    assert!(only_netem, "crates that depend on netem:\n{crates}");
}
