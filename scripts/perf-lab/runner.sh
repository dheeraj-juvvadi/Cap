#!/usr/bin/env bash
set -euo pipefail
tools=scripts/perf-lab
export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
example=crates/export/examples/resident.rs
test ! -e "$example"
trap 'rm -f "$example"' EXIT
mkdir -p "$RUNNER_TEMP/bench"
suffix=
if [[ "$RUNNER_OS" == Windows ]]; then suffix=.exe; fi
cp "$tools/resident.rs" "$example"
rustc -vV
git rev-parse HEAD "$BASE_SHA"
cargo build --locked -p cap-export --example resident
cp "target/debug/examples/resident$suffix" "$RUNNER_TEMP/bench/before$suffix"
unset DYLD_LIBRARY_PATH LD_LIBRARY_PATH
ffmpeg -version | sed -n '1p'
python3 "$tools/compare.py" --bins "$RUNNER_TEMP/bench" --fixture performance-fixtures/reference-recording.cap --out "$RUNNER_TEMP/results" --height 720 --cases head short tail replace reference turbo --smoke
