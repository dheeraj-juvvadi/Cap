#!/bin/bash
set -euo pipefail
base=${1:?pass the unmodified base commit}
lab="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d "${RUNNER_TEMP:-/tmp}/cap-preview.XXXXXXXX")"
echo "Evidence in $work"
exec > >(tee "$work/preview.log") 2>&1
src=apps/desktop-gpui/src/camera_window.rs
git rev-parse HEAD "$base"
sw_vers
sysctl -n machdep.cpu.brand_string
rustc -vV
example=crates/recording/examples/preview-pool
mkdir "$example"
trap 'rm -rf "$example"' EXIT
export CAP_NATIVE_LIBRARY_PATH="$PWD/target/native-deps/lib:$PWD/target/native-deps/onnxruntime/lib"
export DYLD_LIBRARY_PATH="$CAP_NATIVE_LIBRARY_PATH"
git show "$base:$src" > "$work/before-camera.rs"
python3 "$lab/pool-extract.py" "$work/before-camera.rs" "$example/before.rs" before
python3 "$lab/pool-extract.py" "$src" "$example/after.rs" after
cp "$lab/preview-pool.rs" "$example/main.rs"
config='profile.dev.package.cap-recording.opt-level=2'
cargo --config "$config" test --locked -j 3 -p cap-recording --example preview-pool -- --include-ignored --nocapture --test-threads=1
cargo --config "$config" build --locked -j 3 -p cap-recording --example preview-pool --message-format=json-render-diagnostics > "$work/build.jsonl"
binary=$(python3 - "$work/build.jsonl" <<'PY'
import sys,json
for line in open(sys.argv[1]):
    item=json.loads(line)
    if item.get("executable") and item["target"]["name"]=="preview-pool":
        print(item["executable"])
PY
)
test -x "$binary"
"$binary" verify
python3 "$lab/pool-pairs.py" "$binary" "$work"
echo 'Raw process results'
cat "$work/measurements.csv"
