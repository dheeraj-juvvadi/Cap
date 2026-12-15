#!/usr/bin/env bash
set -euo pipefail
lab="$PWD/scripts/perf-lab"
bins="$PWD/apps/desktop-gpui/target/$TARGET/debug"
for side in before after; do
  if [ "$side" = before ]; then rev="$BASE_SHA"; else rev=HEAD; fi
  git restore --source="$rev" -- apps/desktop-gpui/src/camera_window.rs
  python3 "$lab/instrument.py" "$side"
  cargo +1.95.0 build --locked --manifest-path apps/desktop-gpui/Cargo.toml --target "$TARGET" --bin cap-gpui
  cp "$bins/cap-gpui" "$bins/gpui-$side"
done
for dir in "$bins/Frameworks" "$bins/../Frameworks"; do
  mkdir -p "$dir"
  ln -sfn "$PWD/target/Frameworks/Spacedrive.framework" "$dir/Spacedrive.framework"
done
python3 -u "$lab/run.py" "$bins"
