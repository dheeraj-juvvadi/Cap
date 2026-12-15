#!/bin/bash
set -euo pipefail
lab="$PWD/scripts/perf-lab"
bins="$PWD/apps/desktop-gpui/target/$TARGET/debug"
python3 "$lab/mark.py"
for side in before repeat music; do
  case "$side" in
     before) rev=$BASE_SHA ;;
     repeat) rev=HEAD ;;
     music) rev=94ce0853d13bb8209bead30de564cb93518612e8 ;;
  esac
  git restore --source="$rev" -- crates/export/src crates/editor/src
  cargo +1.95.0 build --locked --manifest-path apps/desktop-gpui/Cargo.toml --target "$TARGET" --bin cap-gpui
  cp "$bins/cap-gpui" "$bins/gpui-$side"
done
for dir in "$bins/Frameworks" "$bins/../Frameworks"; do
  mkdir -p "$dir"
  ln -sfn "$PWD/target/Frameworks/Spacedrive.framework" "$dir/Spacedrive.framework"
done
if ! command -v ffmpeg > /dev/null; then HOMEBREW_NO_AUTO_UPDATE=1 brew install ffmpeg; fi
df -h .
python3 "$lab/measure.py" --bins "$bins" --out "$RUNNER_TEMP/opens" --rounds 6
