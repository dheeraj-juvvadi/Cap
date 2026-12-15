#!/usr/bin/env bash
# Optional supplemental check. Use a disposable, fully prepared GPUI source tree.
set -euo pipefail
lab="$(cd "$(dirname "$0")" && pwd)"
root="$PWD"
cd apps/desktop-gpui
src=src/camera_window.rs
test -f "$src"
grep -Fq 'fn preview_pool_never_recycles_held_buffers_or_exceeds_the_limit()' "$src"
if grep -Fq 'mod preview_pool_bridge_check;' "$src"; then
    echo 'The supplemental module already exists.' >&2
    exit 1
fi
work="$(mktemp -d "${TMPDIR:-/tmp}/cap-camera-bridge.XXXXXXXX")"
echo "Test logs and original source in $work"
cp -p "$src" "$work/original.rs"
cp "$src" "$work/active.rs"
printf '\n#[cfg(all(test, target_os = "macos"))]\n#[path = "%s/bridge-check.rs"]\nmod preview_pool_bridge_check;\n' \
    "$lab" >> "$work/active.rs"
restore_source() {
    if cmp -s "$src" "$work/active.rs"; then
        cp -p "$work/original.rs" "$src"
        cmp "$src" "$work/original.rs"
    elif ! cmp -s "$src" "$work/original.rs"; then
        echo "Source changed concurrently. Original copy is at $work/original.rs" >&2
        exit 1
    fi
}
trap restore_source EXIT
cp "$work/active.rs" "$src"
export CARGO_PROFILE_DEV_DEBUG=0
export DYLD_LIBRARY_PATH="$root/target/native-deps/lib:$root/target/native-deps/onnxruntime/lib"
cargo +stable test --locked -j 3 --bin cap-gpui --no-run \
    --message-format=json-render-diagnostics > "$work/build.jsonl"
bin=$(python3 - "$work/build.jsonl" <<'PYTHON'
import json
import sys

with open(sys.argv[1]) as lines:
    for line in lines:
        item = json.loads(line)
        if (item.get("executable") and item.get("profile", {}).get("test")
                and item["target"]["name"] in ("cap-gpui", "cap_gpui")):
            print(item["executable"])
PYTHON
)
test -x "$bin"
"$bin" camera_window:: --include-ignored --nocapture --test-threads=1 | tee "$work/tests.txt"
cargo +stable check --locked -j 3 --bin cap-gpui
