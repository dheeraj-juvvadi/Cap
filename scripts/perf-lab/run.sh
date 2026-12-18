#!/bin/bash
set -euo pipefail
work="$RUNNER_TEMP"
lab=scripts/perf-lab
mkdir -p "$work/bench" "$work/results"
suffix=
if [[ "$RUNNER_OS" == Windows ]]; then
  suffix=.exe
  cp target/native-deps/dxc/dxcompiler.dll target/native-deps/dxc/dxil.dll "$work/bench/"
fi
export PYTHONUTF8=1
if [[ "${1:-all}" != measure ]]; then
ffmpeg -version | sed -n '1p'
rustc -Vv
for rev in "$BASE_SHA" "$OLD_SHA" "$CANDIDATE_SHA"; do
  git cat-file -e "$rev^{commit}" 2>/dev/null || git fetch --no-tags --depth=1 https://github.com/CapSoftware/Cap.git "$rev"
done
git rev-parse HEAD "$BASE_SHA" "$OLD_SHA" "$CANDIDATE_SHA"
git diff --exit-code "$CANDIDATE_SHA" HEAD -- crates apps/desktop-gpui Cargo.toml Cargo.lock
git diff --exit-code "$BASE_SHA" HEAD -- Cargo.toml Cargo.lock
src=crates/export/examples/music-export.rs
test ! -e "$src"
cp "$lab/music-export.rs" "$src"
args=()
folder=debug
if [[ "$PROFILE" == release ]]; then args+=(--release); folder=release; fi
sides=("$BENCH_SIDE")
for side in "${sides[@]}"; do
  if [[ $side == before ]]; then rev="$BASE_SHA"; elif [[ $side == original ]]; then rev="$OLD_SHA"; else rev=HEAD; fi
  git restore --source="$rev" --staged --worktree -- crates
  if [[ "$RUNNER_OS" == Windows ]]; then
    MSYS_NO_PATHCONV=1 cargo rustc "${args[@]}" --locked -p cap-export --example music-export -- -C link-arg=/STACK:16777216
  else
    cargo build "${args[@]}" --locked -p cap-export --example music-export
  fi
  cp "target/$folder/examples/music-export$suffix" "$work/bench/$side$suffix"
  shasum -a 256 "$work/bench/$side$suffix" 2>/dev/null || sha256sum "$work/bench/$side$suffix"
done
git diff --exit-code "$rev" -- crates
if [[ "${1:-all}" == build ]]; then exit 0; fi
fi
unset LD_LIBRARY_PATH DYLD_LIBRARY_PATH
voice="$work/bench/voice.mp3"
if [[ ! -e "$voice" ]] && ( ! curl -fsSL --retry 2 --max-time 90 https://archive.org/download/adventures_sherlock_holmes_rg_librivox/adventuresholmes_01_doyle_64kb.mp3 -o "$voice" || ! echo "08dbdb62400d61e51ef3bc1cb6112306c5cf253821f5f295e2b0b698d35e70f2  $voice" | sha256sum -c - ); then
  echo "Archive unavailable, using an explicitly identified loop of the reference mic"
  ffmpeg -nostdin -y -v error -stream_loop -1 -i performance-fixtures/reference-recording.cap/content/segments/segment-0/audio-input.ogg -t 1670.635 -ar 22050 -ac 1 -c:a libmp3lame -b:a 64k "$voice"
fi
export BENCH_FPS=${BENCH_FPS:-30} BENCH_HEIGHT=${BENCH_HEIGHT:-360}
read -r -a cases <<< "$BENCH_PLAN"
python3 -u "$lab/compare.py" --repo . --voice "$voice" --work "$work/results" --reference performance-fixtures/reference-recording.cap --original "$work/bench/original$suffix" --before "$work/bench/before$suffix" --after "$work/bench/after$suffix" --modes "${cases[@]}"
