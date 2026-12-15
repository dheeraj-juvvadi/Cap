# Editor preview on Apple Silicon

Run from the root of a disposable checkout of this benchmark commit on macOS. Install FFmpeg with libx264 and the pinned Rust 1.88 toolchain. The small CSV files in this directory contain the physical M1 Pro editor trials. The Actions log separately times the index and checks the decoder on a hosted Mac.

```sh
set -euo pipefail
export BASE_SHA=6dda0f6e37ef664094d0d79c7ed156a3d9dabd85
export FIXTURES="$(mktemp -d)"
tools="$PWD/scripts/perf-lab"
node scripts/setup.js
git clone --depth=1 https://github.com/CapSoftware/cap-performance-fixtures.git "$FIXTURES/cap-fixtures"
git -C "$FIXTURES/cap-fixtures" fetch --depth=1 origin 75c8ed2ed92da26685c3b3590644b54c2460e55e
git -C "$FIXTURES/cap-fixtures" checkout --detach FETCH_HEAD
cp -R "$FIXTURES/cap-fixtures/reference-recording.cap" "$FIXTURES/official.cap"
(cd "$FIXTURES" && bash "$tools/make-projects.sh")
bash "$tools/make-ultra.sh" "$FIXTURES/official.cap/content/segments/segment-0/display.mp4" "$FIXTURES/ultra.cap"
bash "$tools/bench-macos.sh" "$BASE_SHA" "$FIXTURES"/{reordered,baseline,ultra}.cap/content/display.mp4
bash "$tools/verify-macos.sh" "$BASE_SHA" "$FIXTURES"/{reordered,baseline,ultra}.cap/content/display.mp4
export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
for i in base head; do
  if [[ $i == base ]]; then ref=$BASE_SHA; else ref=HEAD; fi
  git restore --source="$ref" -- crates/video-decode/src/avassetreader.rs
  cargo build --locked -p cap-editor --example editor-startup-benchmark
  cp target/debug/examples/editor-startup-benchmark "$FIXTURES/editor-startup-$i"
done
python3 "$tools/compare-startup.py" --prewarm --rounds 6 --runs 5
python3 "$tools/report.py" "$FIXTURES/startup-results"
```

Ultra here uses the first display segment of the reference recording, repeated and encoded by Cap's native Studio Ultra writer to 6,000 frames. Both ten-minute x264 cases repeat a 10-second synthetic pattern. The unmodified reference project is the second control. Each editor result is the median of six process medians. Five opens run per process, alternating which revision goes first in each pair. Renderer warmup, the app shell, and input preflight are excluded.
