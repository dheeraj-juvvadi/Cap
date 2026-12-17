#!/usr/bin/env bash
# Apple silicon. Work in a disposable checkout and keep the results.
set -euo pipefail
[[ "$(uname -s)-$(uname -m)" == Darwin-arm64 ]]
for tool in git rustup node python3 ffmpeg ffprobe; do command -v "$tool" >/dev/null; done
evidence="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
echo "Working directory $work"
mkdir "$work/bin"
export BASE_SHA=f23d7b34a7e2a1a0b3e613d4b195cf9fb19cc090
export OLD_SHA=f69eb2aeb89cbb630b28e6036cb6e702c162d9ab
export CANDIDATE_SHA=ef71400a386b8712f155be3e15f08cd19bf136a9
export BENCH_HEIGHT=1080 BENCH_FPS=60 CARGO_BUILD_JOBS=4
git init -q "$work/Cap"
cd "$work/Cap"
git fetch -q --no-tags --depth=64 https://github.com/dheeraj-juvvadi/Cap.git b696912896a18f5dbdf6b3decea16dc6673f4e7f
git checkout -q --detach FETCH_HEAD
git diff --exit-code "$CANDIDATE_SHA" HEAD -- crates apps/desktop-gpui Cargo.toml Cargo.lock
git init -q "$work/fixtures"
git -C "$work/fixtures" fetch -q --no-tags --depth=1 https://github.com/CapSoftware/cap-performance-fixtures.git 75c8ed2ed92da26685c3b3590644b54c2460e55e
git -C "$work/fixtures" checkout -q --detach FETCH_HEAD
reference="$work/fixtures/reference-recording.cap"
voice="$work/voice.mp3"
curl -fSL --retry 2 https://archive.org/download/adventures_sherlock_holmes_rg_librivox/adventuresholmes_01_doyle_64kb.mp3 -o "$voice"
echo "08dbdb62400d61e51ef3bc1cb6112306c5cf253821f5f295e2b0b698d35e70f2  $voice" | shasum -a 256 -c -
node scripts/setup.js
ln -s "$PWD/target/Frameworks" "$work/Frameworks"
bash scripts/prepare-gpui-dependency.sh
driver=crates/export/examples/music-export.rs
test ! -e "$driver"
cmp "$evidence/mac/music-export.rs" scripts/perf-lab/music-export.rs
cp scripts/perf-lab/music-export.rs "$driver"
restore_sources() {
  git restore --source="$1" -- crates/audio/src crates/editor/src crates/export/src crates/enc-ffmpeg/src/audio/base.rs
}
for side in before original after; do
  case $side in
    before)   rev="$BASE_SHA" ;;
    original) rev="$OLD_SHA" ;;
    after)    rev="$CANDIDATE_SHA" ;;
  esac
  restore_sources "$rev"
  CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0 \
    cargo build --locked -p cap-export --example music-export
  cp target/debug/examples/music-export "$work/bin/$side"
  if [[ "$side" != original ]]; then
    (cd apps/desktop-gpui && cargo +stable build --locked --release --example export-audio-memory-benchmark)
    cp apps/desktop-gpui/target/release/examples/export-audio-memory-benchmark "$work/bin/gpui-$side"
  fi
done
git diff --exit-code -- crates
python3 "$evidence/mac/compare-mp4.py" --repo . --voice "$voice" --reference "$reference" \
  --before "$work/bin/gpui-before" --after "$work/bin/gpui-after" --work "$work/gpui" \
  --pairs 6 --modes trim-gpui official-gpui control-gpui
PROFILE=opt2 python3 scripts/perf-lab/compare.py --repo . --voice "$voice" --reference "$reference" \
  --before "$work/bin/before" --original "$work/bin/original" --after "$work/bin/after" --work "$work/audio" \
  --modes official-wav:18 dual-wav:6 speech-wav:6 cut-wav:6 official-mp3:6 cut-mp3:6 overlap-wav:6 tail-wav:6 plain-wav:6 control-wav:6
python3 "$evidence/verify.py" "$work/audio"
python3 "$evidence/mac/compare-mp4.py" --repo . --voice "$voice" --reference "$reference" \
  --before "$work/bin/before" --after "$work/bin/after" --work "$work/turbo" --pairs 3 --modes trim-turbo
python3 "$evidence/mac/compare-mp4.py" --repo . --voice "$voice" --reference "$reference" \
  --before "$work/bin/before" --after "$work/bin/after" --work "$work/turbo-repeat" --pairs 9 --modes trim-turbo
python3 "$evidence/verification/check-events.py" --repo . --reference "$reference" \
  --before "$work/bin/before" --original "$work/bin/original" --after "$work/bin/after" --output "$work/events.json"
# Use the same optional probes in both binaries. Do not use these runs for timings.
rm "$driver"
for side in before after; do
  if [[ "$side" == before ]]; then rev="$BASE_SHA"; else rev="$CANDIDATE_SHA"; fi
  restore_sources "$rev"
  python3 "$evidence/mac/capture.py" --ref "$rev"
  CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0 \
    cargo build --locked -p cap-export --example music-export
  cp target/debug/examples/music-export "$work/bin/trace-$side-binary"
  cp "$evidence/mac/trace-driver.sh" "$work/bin/trace-$side"
  chmod +x "$work/bin/trace-$side"
  rm "$driver"
done
restore_sources "$CANDIDATE_SHA"
git diff --exit-code -- crates
python3 "$evidence/mac/compare-mp4.py" --repo . --voice "$voice" --reference "$reference" \
  --before "$work/bin/trace-before" --after "$work/bin/trace-after" --work "$work/trace" \
  --pairs 1 --modes trim-mp4 official-mp4 control-mp4
python3 "$evidence/verification/check-traces.py" "$work/trace"
echo "Results in $work"
