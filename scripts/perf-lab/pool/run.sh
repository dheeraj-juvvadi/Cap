#!/usr/bin/env bash
# Run from the root of a Cap checkout containing the candidate camera_window.rs.
set -euo pipefail
lab="$(cd "$(dirname "$0")" && pwd)"
base="${1:-6dda0f6e37ef664094d0d79c7ed156a3d9dabd85}"
src=apps/desktop-gpui/src/camera_window.rs
example=crates/recording/examples/preview-pool
[[ -f "$src" && -d crates/recording/examples && "$(uname)" == Darwin ]] || {
    echo 'Run from a Cap repository root on macOS.' >&2
    exit 1
}
work="$(mktemp -d "${CAP_PREVIEW_TMPDIR:-${TMPDIR:-/tmp}}/cap-camera-preview.XXXXXXXX")"
echo "Results in $work"
export PYTHONDONTWRITEBYTECODE=1 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
export CAP_NATIVE_LIBRARY_PATH="$PWD/target/native-deps/lib:$PWD/target/native-deps/onnxruntime/lib"
export DYLD_LIBRARY_PATH="$CAP_NATIVE_LIBRARY_PATH"

git show "$base:$src" > "$work/before-camera.rs"
{
    git rev-parse "$base" HEAD
    shasum -a 256 "$work/before-camera.rs" "$src"
    sysctl -n machdep.cpu.brand_string
    sw_vers
    rustc -vV
} | tee "$work/environment.txt"

# Only remove the three files created here. mkdir refuses a pre-existing example.
mkdir "$example"
cleanup() {
    rm -f "$example/main.rs" "$example/before.rs" "$example/after.rs"
    rmdir "$example"
}
trap cleanup EXIT

python3 "$lab/pool-extract.py" "$work/before-camera.rs" "$example/before.rs" before
python3 "$lab/pool-extract.py" "$src" "$example/after.rs" after
cp "$lab/preview-pool.rs" "$example/main.rs"

config='profile.dev.package.cap-recording.opt-level=2'
common=(--locked -j 3 -p cap-recording --example preview-pool)
cargo --config "$config" test "${common[@]}" -- --include-ignored --nocapture --test-threads=1 \
    | tee "$work/tests.txt"

build_example() {
    local name="$1" binary
    cargo --config "$config" build "${common[@]}" --message-format=json-render-diagnostics > "$work/$name.jsonl"
    binary=$(python3 - "$work/$name.jsonl" <<'PY'
import json
import sys

with open(sys.argv[1]) as lines:
    for line in lines:
        item = json.loads(line)
        if item.get("executable") and item["target"]["name"] == "preview-pool":
            print(item["executable"])
PY
    )
    test -x "$binary"
    cp "$binary" "$work/$name"
}

build_example preview
# For a separate first-conversion control, keep all code except the warm-up count.
sed 's/let warmup = 12;/let warmup = 0;/' "$lab/preview-pool.rs" > "$example/main.rs"
grep -Fq 'let warmup = 0;' "$example/main.rs"
build_example cold
cp "$lab/alternating.rs" "$example/main.rs"
build_example alternating
if cmp -s "$work/preview" "$work/alternating" || cmp -s "$work/preview" "$work/cold"; then
    echo 'Expected distinct drivers.' >&2
    exit 1
fi
"$work/preview" verify | tee "$work/parity.txt"
python3 "$lab/pool-pairs.py" "$work/preview" "$work" | tee "$work/summary.txt"
"$work/alternating" > "$work/alternating.csv"
python3 "$lab/pool-pairs.py" "$work/cold" "$work" --cold | tee "$work/cold-summary.txt"
python3 "$lab/check.py" "$work/alternating.csv" "$work/parity.txt"
if [[ "${SUSTAINED:-0}" == 1 ]]; then
    python3 "$lab/pool-pairs.py" "$work/preview" "$work" --sustained | tee "$work/sustained-summary.txt"
    python3 "$lab/pool-pairs.py" "$work/preview" "$work" --confirm | tee "$work/confirm-summary.txt"
fi
echo "Results in $work"
