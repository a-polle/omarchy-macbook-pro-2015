#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build
for file in setup.sh system/sbin/* bin/*; do bash -n "$file"; done
for file in desktop/*.lua; do luac -p "$file"; done
for folder in desktop/mbp15.*; do omarchy plugin validate "$PWD/$folder"; done
python3 -B -m unittest discover -s tests
rustc --test desktop/brightness.rs -o build/test-light
build/test-light
export CARGO_TARGET_DIR="$PWD/build/cargo"
cargo test --locked --manifest-path rust/status/Cargo.toml -j 2
cargo test --locked --manifest-path rust/screensaver/Cargo.toml -j 2
