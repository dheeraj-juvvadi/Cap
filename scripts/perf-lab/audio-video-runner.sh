#!/usr/bin/env bash
set -euo pipefail
base=${1:?base revision}
work=${RUNNER_TEMP:-"$(mktemp -d)"}
mkdir -p "$work/bench"
export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
export LD_LIBRARY_PATH="$PWD/target/native-deps/lib:$PWD/target/debug:${LD_LIBRARY_PATH:-}"
export DYLD_LIBRARY_PATH="$PWD/target/native-deps/lib:$PWD/target/native-deps/onnxruntime/lib:${DYLD_LIBRARY_PATH:-}"
src=crates/export/examples/music-export.rs
test ! -e "$src"
trap 'rm -f "$src"' EXIT
cp scripts/perf-lab/music-export.rs "$src"
curl -fsSL --retry 3 --max-time 180 https://archive.org/download/adventures_sherlock_holmes_rg_librivox/adventuresholmes_01_doyle_64kb.mp3 -o "$work/bench/voice.mp3"
shasum -a 256 "$work/bench/voice.mp3"
rustc -V
uname -sm
git rev-parse HEAD "$base"
for side in before after; do
  if [[ $side == before ]]; then rev=$base; else rev=HEAD; fi
  git restore --source="$rev" -- crates/editor/src crates/export/src
  cargo build --locked -p cap-export --example music-export
  cp target/debug/examples/music-export "$work/bench/$side"
done
git diff --exit-code -- crates
unset DYLD_LIBRARY_PATH LD_LIBRARY_PATH
ffmpeg -version | sed -n '1p'
args=(--repo . --before "$work/bench/before" --after "$work/bench/after" --voice "$work/bench/voice.mp3" --reference performance-fixtures/reference-recording.cap)
python3 scripts/perf-lab/compare-mp4.py "${args[@]}" --work "$work/logs/trim" --pairs 5 --modes trim-mp4
python3 scripts/perf-lab/compare-mp4.py "${args[@]}" --work "$work/logs/check" --pairs 1 --modes official-mp4 control-mp4 overlap-mp4 tail-turbo
