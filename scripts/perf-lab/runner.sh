#!/usr/bin/env bash
set -euo pipefail
lab=scripts/perf-lab
work="${RUNNER_TEMP:-$(mktemp -d)}"
export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
example=crates/export/examples/resident.rs
writer=crates/export/examples/record-aac.rs
test ! -e "$example" && test ! -e "$writer"
mkdir -p "$work/bench"
suffix=
if [[ "$RUNNER_OS" == Windows ]]; then
  suffix=.exe
  cp target/native-deps/dxc/dxcompiler.dll target/native-deps/dxc/dxil.dll "$work/bench/"
fi
rustc -vV
git rev-parse HEAD "$BASE_SHA"
git diff --exit-code -- crates Cargo.lock Cargo.toml
paths=()
while IFS= read -r path; do paths+=("$path"); done < <(git diff --name-only "$BASE_SHA" HEAD -- crates Cargo.lock Cargo.toml)
test "${#paths[@]}" -gt 0
clean_example() {
  rm -f "$example" "$writer"
  git restore --source=HEAD -- "${paths[@]}"
}
trap clean_example EXIT
for side in before after; do
  if [[ $side == before ]]; then
    git restore --source="$BASE_SHA" -- "${paths[@]}"
    python3 "$lab/baseline.py" "$lab/resident.rs" "$example"
    cp "$lab/record-aac.rs" "$writer"
    cargo build --locked -p cap-export --features test-hooks,cap-editor/test-hooks --example record-aac
    cp "target/debug/examples/record-aac$suffix" "$work/bench/record-aac$suffix"
  else
    git restore --source=HEAD -- "${paths[@]}"
    cp "$lab/resident.rs" "$example"
  fi
  cargo build --locked -p cap-export --features test-hooks,cap-editor/test-hooks --example resident
  cp "target/debug/examples/resident$suffix" "$work/bench/$side$suffix"
done
git diff --exit-code -- crates Cargo.lock Cargo.toml
unset DYLD_LIBRARY_PATH LD_LIBRARY_PATH
ffmpeg -version | sed -n '1p'
read -r -a cases <<< "$BENCH_PLAN"
python3 "$lab/compare.py" --bins "$work/bench" --fixture performance-fixtures/reference-recording.cap --out "$work/results" --height 720 --cases "${cases[@]}"
python3 "$lab/check.py" "$work/results"
