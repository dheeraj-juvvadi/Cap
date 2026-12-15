#!/usr/bin/env bash
set -euo pipefail
tools=scripts/perf-lab
example=crates/export/examples/adversarial
writer=crates/export/examples/record-aac.rs
test ! -e "$example"
test ! -e "$writer"
mkdir "$example"
clean_lab() {
  rm -f "$example/main.rs" "$example/adapters.rs" "$writer"
  rmdir "$example"
}
trap clean_lab EXIT
cp "$tools/adversarial.rs" "$example/main.rs"
cp "$tools/portable.rs" "$example/adapters.rs"
cp "$tools/record-aac.rs" "$writer"
cargo build --locked -p cap-export --features test-hooks --example record-aac
suffix=
if [[ "$RUNNER_OS" == Windows ]]; then
  suffix=.exe
  MSYS_NO_PATHCONV=1 cargo rustc --locked -p cap-export --features test-hooks --example adversarial -- -C link-arg=/STACK:16777216
  cp target/native-deps/dxc/dxcompiler.dll target/native-deps/dxc/dxil.dll target/debug/examples/
else
  cargo build --locked -p cap-export --features test-hooks --example adversarial
fi
unset LD_LIBRARY_PATH DYLD_LIBRARY_PATH
ffmpeg -version | sed -n '1p'
binary="$PWD/target/debug/examples/adversarial$suffix"
encoder="$PWD/target/debug/examples/record-aac$suffix"
run_suite() {
  local results="$RUNNER_TEMP/adversarial/$1"
  shift
  python3 "$tools/adversarial.py" --bin "$binary" --out "$results" "$@" &&
      python3 "$tools/verify-adversarial.py" "$results"
}
failure=0
run_suite aac --aac-writer "$encoder" || failure=1
run_suite opus || failure=1
exit "$failure"
