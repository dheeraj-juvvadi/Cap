#!/usr/bin/env bash
set -euo pipefail
work=${RUNNER_TEMP:-"$(mktemp -d)"}
mkdir -p "$work/repeat"
export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
src=crates/export/examples/repeat.rs
test ! -e "$src"
trap 'rm -f "$src"' EXIT
cp scripts/perf-lab/repeat.rs "$src"
rustc -V
uname -sm
git rev-parse HEAD "$BASE_SHA"
for side in before after; do
  if [[ $side == before ]]; then rev=$BASE_SHA; else rev=HEAD; fi
  git restore --source="$rev" -- crates/export/src/lib.rs
  cargo build --locked -p cap-export --example repeat
  cp target/debug/examples/repeat "$work/repeat/$side"
done
git diff --exit-code -- crates
unset DYLD_LIBRARY_PATH LD_LIBRARY_PATH
ffmpeg -version | sed -n '1p'
height=720
if [[ $(uname -s) == Linux ]]; then height=360; fi
args=(--before "$work/repeat/before" --after "$work/repeat/after" --fixture performance-fixtures/reference-recording.cap --height "$height" --fps 30)
python3 scripts/perf-lab/compare.py "${args[@]}" --out "$work/logs/primary" --rounds 6 --cases hour short fresh retimed
python3 scripts/perf-lab/compare.py "${args[@]}" --out "$work/logs/extras" --rounds 3 --cases reference turbo hourfresh
