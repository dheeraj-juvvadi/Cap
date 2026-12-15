#!/usr/bin/env bash
set -euo pipefail
tools=scripts/perf-lab
example=crates/export/examples/adversarial
test ! -e "$example"
mkdir "$example"
clean_lab() {
  rm -f "$example/main.rs" "$example/adapters.rs"
  rmdir "$example"
}
trap clean_lab EXIT
cp "$tools/adversarial.rs" "$example/main.rs"
cp "$tools/portable.rs" "$example/adapters.rs"
cargo build --locked -p cap-export --features test-hooks --example adversarial
binary="$PWD/target/debug/examples/adversarial"
if [[ "$RUNNER_OS" == Windows ]]; then binary="$binary.exe"; fi
unset LD_LIBRARY_PATH DYLD_LIBRARY_PATH
ffmpeg -version | sed -n '1p'
python3 "$tools/adversarial.py" --bin "$binary" --out "$RUNNER_TEMP/adversarial"
