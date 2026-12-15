#!/usr/bin/env bash
set -euo pipefail
lab="$PWD/scripts/perf-lab"
bins="$PWD/apps/desktop-gpui/target/$TARGET/debug"
fixture="$RUNNER_TEMP/projects"
mkdir -p "$fixture"
python3 "$lab/gpui-mark.py" gpui
for side in before after; do
  if [[ "$side" == before ]]; then rev="$BASE_SHA"; else rev=HEAD; fi
  git restore --source="$rev" -- crates/video-decode/src/avassetreader.rs
  python3 "$lab/gpui-mark.py" index
  cargo +1.95.0 build --locked --manifest-path apps/desktop-gpui/Cargo.toml --target "$TARGET" --bin cap-gpui
  cp "$bins/cap-gpui" "$bins/gpui-$side"
done
for directory in "$bins/Frameworks" "$bins/../Frameworks"; do
  mkdir -p "$directory"
  ln -sfn "$PWD/target/Frameworks/Spacedrive.framework" "$directory/Spacedrive.framework"
done
if ! command -v ffmpeg >/dev/null; then HOMEBREW_NO_AUTO_UPDATE=1 brew install ffmpeg; fi
ffmpeg -encoders 2>/dev/null | grep libx264
(cd "$fixture" && bash "$lab/make-projects.sh")
cp -R performance-fixtures/reference-recording.cap "$fixture/official.cap"
mkdir -p "$fixture/long.cap/content"
cp "$fixture/reordered.cap/recording-meta.json" "$fixture/long.cap/recording-meta.json"
ffmpeg -v error -nostdin -stream_loop 179 -i "$fixture/reordered-seed.mp4" -map 0:v -c:v copy "$fixture/long.cap/content/display.mp4"
df -h .
python3 "$lab/gpui-open.py" --before "$bins/gpui-before" --after "$bins/gpui-after" --out "$RUNNER_TEMP/opens" --fixtures "$fixture" --rounds 6
