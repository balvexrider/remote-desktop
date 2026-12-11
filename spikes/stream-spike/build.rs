// Link args from a dependency build script do not reach the final binary, so set the Swift runtime rpath here.
fn main() {
    println!("cargo:rustc-link-arg=-Wl,-rpath,/usr/lib/swift");
}
