#!/bin/bash
# Run from a prepared Cap checkout on an Apple Silicon Mac. All writes go to a new temporary directory.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
driver="$(cd "$here/../../compatibility/driver" && pwd)"
repo="$(git rev-parse --show-toplevel)"
cd "$repo"
: "${FIXTURE:?Set FIXTURE to the absolute path of reference-recording.cap}"
test -f "$FIXTURE/recording-meta.json"
test -e target/native-deps/lib
test -f .cargo/config.toml
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=4
export PYTHONDONTWRITEBYTECODE=1
unset CARGO_TARGET_DIR
WORK="$(mktemp -d)"
export WORK
echo "Results directory $WORK"
cp "$here/all-orders.py" "$WORK/"
python3 "$WORK/all-orders.py" --extract | tee "$WORK/orders.txt"
cmp "$WORK/orders.txt" "$here/orders.txt"
test "$(cat "$WORK/combined.tree")" = 4d1156995f1ea0981de8939ae50151d474534119
mkdir "$WORK/baseline"
git archive f23d7b34a7e2a1a0b3e613d4b195cf9fb19cc090 | tar -xf - -C "$WORK/baseline"
mkdir "$WORK/bin"
for tag in combined baseline; do
  cd "$WORK/$tag"
  mkdir -p target .cargo crates/export/examples
  cp "$repo/.cargo/config.toml" .cargo/config.toml
  ln -s "$repo/target/native-deps" target/native-deps
  ln -s "$repo/target/Frameworks" target/Frameworks
  if [[ "${CLONE_CACHE:-0}" == 1 ]]; then
    cp -cR "$repo/target/debug" target/
  fi
  if [[ "$tag" == combined ]]; then src=resident; else src=before; fi
  cp "$driver/$src.rs" crates/export/examples/resident-pair.rs
  cargo build --locked -p cap-export --example resident-pair --features cap-editor/test-hooks,cap-export/test-hooks
  cp target/debug/examples/resident-pair "$WORK/bin/$tag"
done
cd "$WORK/combined"
cp "$driver/record-aac.rs" crates/export/examples/record-aac.rs
cargo build --locked -p cap-export --features test-hooks --example record-aac
cp target/debug/examples/record-aac "$WORK/bin/"
python3 "$driver/matrix.py"
python3 "$driver/trace.py"
python3 "$driver/../verify.py" "$WORK"
