#!/usr/bin/env bash
set -euo pipefail
lab="$PWD/scripts/perf-lab"
bins="$PWD/apps/desktop-gpui/target/$TARGET/debug"
paths=()
while IFS= read -r name; do paths+=("$name"); done < <(git diff --name-only "$BASE_SHA" HEAD -- crates Cargo.lock apps/desktop-gpui)
test "${#paths[@]}" -gt 0
for side in before after; do
  if [ "$side" = before ]; then rev="$BASE_SHA"; else rev=HEAD; fi
  git restore --source="$rev" -- "${paths[@]}" apps/desktop-gpui/src/app_windows.rs
  python3 "$lab/mark.py" "$side"
  cargo +1.95.0 build --locked --manifest-path apps/desktop-gpui/Cargo.toml --features cap-editor/test-hooks,cap-export/test-hooks --target "$TARGET" --bin cap-gpui
  cp "$bins/cap-gpui" "$bins/gpui-$side"
done
for dir in "$bins/Frameworks" "$bins/../Frameworks"; do
  mkdir -p "$dir"
  ln -sfn "$PWD/target/Frameworks/Spacedrive.framework" "$dir/Spacedrive.framework"
done
if ! command -v ffmpeg > /dev/null; then HOMEBREW_NO_AUTO_UPDATE=1 brew install ffmpeg; fi
ffmpeg -version | sed -n '1p'
df -h .
python3 -u "$lab/measure.py" --bins "$bins" --out "$RUNNER_TEMP/opens" --rounds "$ROUNDS"
