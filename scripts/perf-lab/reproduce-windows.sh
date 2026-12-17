#!/usr/bin/env bash
# Run in Git Bash on an x64 Windows build host. No existing checkout is modified.
# https://github.com/dheeraj-juvvadi/Cap/actions/runs/50001101225
set -euo pipefail

usage() {
  cat <<'HELP'
  bash reproduce-windows.sh                         # all Windows 2025 lanes, one build
  bash reproduce-windows.sh audio-2022              # run on a Windows 2022 host
  bash reproduce-windows.sh cut-a cut-b cut-c       # six MP4 comparisons, three warm-ups
  bash reproduce-windows.sh official-wav:2 dual-wav:2
  BENCH_FPS=30 bash reproduce-windows.sh trim-mp4:6

Named lanes: audio-2025, audio-2022, cut-a, cut-b, cut-c, reference, turbo.
Use named lanes or fixture-format:count arguments. Each count excludes one warm-up.
Video defaults to 360p15. BENCH_HEIGHT and BENCH_FPS override the video settings.
Local lanes run sequentially on this host. Lane names select cases and order, not the OS.
HELP
}
fail() { printf '%s\n' "$*" >&2; exit 1; }
case ${1:-} in
  -h|--help) usage; exit 0 ;;
  '') set -- audio-2025 cut-a cut-b cut-c reference turbo ;;
  *:*)
    cases=" "
    for spec in "$@"; do
      [[ $spec =~ ^(official|control|dual|speech|cut|plain|overlap|tail|trim)-(wav|mp3|mp4|turbo):[1-9][0-9]*$ ]] ||
        fail "Invalid benchmark argument: $spec"
      [[ $cases != *" ${spec%:*} "* ]] || fail "Repeated case: ${spec%:*}"
      cases+="${spec%:*} "
    done
    custom_plan="$*"
    set -- local
    ;;
esac
export BENCH_HEIGHT="${BENCH_HEIGHT:-360}" BENCH_FPS="${BENCH_FPS:-15}"
[[ $BENCH_HEIGHT =~ ^[1-9][0-9]*$ && $BENCH_FPS =~ ^[1-9][0-9]*$ ]] ||
  fail 'BENCH_HEIGHT and BENCH_FPS must be positive integers.'

audio_plan='official-wav:24 official-mp3:12 dual-wav:6 speech-wav:6 cut-wav:6 cut-mp3:6 overlap-wav:24 tail-wav:12 plain-wav:12 control-wav:12'
select_lane() {
  export LANE="$1" ORDER_OFFSET=0
  case $LANE in
    audio-2025) BENCH_PLAN=$audio_plan ;;
    audio-2022) BENCH_PLAN=$audio_plan; ORDER_OFFSET=3 ;;
    cut-a) BENCH_PLAN=trim-mp4:2 ;;
    cut-b) BENCH_PLAN=trim-mp4:2; ORDER_OFFSET=2 ;;
    cut-c) BENCH_PLAN=trim-mp4:2; ORDER_OFFSET=4 ;;
    reference) BENCH_PLAN=official-mp4:2 ;;
    turbo) BENCH_PLAN=trim-turbo:2; ORDER_OFFSET=4 ;;
    local) BENCH_PLAN=${custom_plan:?Supply a fixture-format:count argument} ;;
    *) fail "Unknown lane: $LANE (see --help)" ;;
  esac
  export BENCH_PLAN
}
# Reject invalid or duplicate lanes before downloading sources or building.
seen=' '
for lane in "$@"; do
  select_lane "$lane"
  [[ $seen != *" $lane "* ]] || fail "Repeated lane: $lane"
  seen+="$lane "
done

for tool in cygpath git node rustup cargo rustc curl sha256sum powershell.exe; do
  command -v "$tool" >/dev/null || fail "Missing $tool. Use Git Bash on a Windows build host."
done
node -e 'process.exit(process.platform === "win32" && process.arch === "x64" ? 0 : 1)' ||
  fail 'Install native x64 Node.js on Windows.'
# run.sh calls python3. Prefer a native Windows interpreter over a Store alias.
unset PYTHONOPTIMIZE CAP_BENCH_PYTHON CARGO_TARGET_DIR CARGO_BUILD_TARGET
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE MSYS_NO_PATHCONV MSYS2_ARG_CONV_EXCL
export PYTHONUTF8=1
for py in python python3; do
  if command "$py" -c 'import sys; assert sys.platform == "win32" and sys.maxsize > 2**32 and sys.version_info >= (3, 10); import pip' 2>/dev/null; then
    export CAP_BENCH_PYTHON="$py"
    break
  fi
done
[[ -n ${CAP_BENCH_PYTHON:-} ]] || fail 'Install x64 Python 3.10+ with pip as python or python3.'
python3() { command "$CAP_BENCH_PYTHON" "$@"; }
export -f python3

export GITHUB_SHA=b696912896a18f5dbdf6b3decea16dc6673f4e7f
export BASE_SHA=f23d7b34a7e2a1a0b3e613d4b195cf9fb19cc090
export OLD_SHA=f69eb2aeb89cbb630b28e6036cb6e702c162d9ab
export CANDIDATE_SHA=ef71400a386b8712f155be3e15f08cd19bf136a9
export RUNNER_OS=Windows PROFILE=release RUST_TARGET_TRIPLE=x86_64-pc-windows-msvc
export CARGO_BUILD_JOBS=3 CARGO_INCREMENTAL=0 CARGO_TERM_COLOR=never
export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
printf 'Working directory: %s\n' "$(cygpath -m "$work")"
export RUNNER_TEMP="$work/output"
mkdir -p "$RUNNER_TEMP" "$work/results"

checkout() {
  git init -q "$1"
  git -C "$1" config core.autocrlf false
  git -C "$1" config core.longpaths true
  git -C "$1" fetch --no-tags --depth="$4" "$2" "$3"
  git -C "$1" checkout --quiet --detach FETCH_HEAD
  [[ $(git -C "$1" rev-parse HEAD) == "$3" ]] || fail "Unexpected checkout at $1"
}
checkout "$work/Cap" https://github.com/dheeraj-juvvadi/Cap.git "$GITHUB_SHA" 64
cd "$work/Cap"
git cat-file -e "$BASE_SHA^{commit}"
git cat-file -e "$OLD_SHA^{commit}"
git diff --exit-code "$CANDIDATE_SHA" HEAD -- crates apps/desktop-gpui Cargo.lock Cargo.toml
checkout performance-fixtures https://github.com/CapSoftware/cap-performance-fixtures.git \
  75c8ed2ed92da26685c3b3590644b54c2460e55e 1

export RUSTUP_TOOLCHAIN="1.88.0-$RUST_TARGET_TRIPLE"
rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal --component rustfmt,clippy
node scripts/setup.js
python3 -m pip install --no-deps --disable-pip-version-check --target "$RUNNER_TEMP/llvm" libclang==18.1.1
clang="$RUNNER_TEMP/llvm/clang/native/libclang.dll"
[[ -s $clang ]] || fail "Missing $clang"
export LIBCLANG_PATH="$(cygpath -m "$clang")" BINDGEN_EXTRA_CLANG_ARGS=-std=c11
export PATH="$PWD/target/ffmpeg/bin:$PWD/target/debug:$PATH"

bash scripts/perf-lab/run.sh build
sha256sum "$RUNNER_TEMP"/bench/{before,original,after}.exe
for lane in "$@"; do
  select_lane "$lane"
  printf '\n%s · %sp%s · order offset %s\n' "$LANE" "$BENCH_HEIGHT" "$BENCH_FPS" "$ORDER_OFFSET"
  bash scripts/perf-lab/run.sh measure
  mv "$RUNNER_TEMP/results" "$work/results/$LANE"
  printf 'Data: %s\n' "$(cygpath -m "$work/results/$LANE")"
done
