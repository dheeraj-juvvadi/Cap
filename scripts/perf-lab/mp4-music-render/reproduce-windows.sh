#!/usr/bin/env bash
# Run in Git Bash on an x64 Windows build host. No existing checkout is modified.
set -euo pipefail

usage() {
  cat <<'HELP'
  bash reproduce-windows.sh cut-a cut-b cut-c
  bash reproduce-windows.sh full controls
  bash reproduce-windows.sh short light turbo hd
  bash reproduce-windows.sh light-2022
  bash reproduce-windows.sh desktop-cut desktop-studio
  BENCH_FPS=30 bash reproduce-windows.sh trim-mp4:6
  BENCH_HEIGHT=720 BENCH_FPS=60 bash reproduce-windows.sh small-mp4:2

With no arguments, run the three original cut lanes on this host.
Use either named lanes or fixture-format:count arguments. Each count excludes one warm-up.
The desktop lanes build the standalone GPUI workspace and use 1080p60. Use a separate
invocation for the other lanes, which build cap-export in the root workspace.
Local lanes run sequentially on this host. The 2022 lane selects cases and order.
HELP
}
fail() { printf '%s\n' "$*" >&2; exit 1; }
case ${1:-} in
  -h|--help) usage; exit 0 ;;
  '') set -- cut-a cut-b cut-c ;;
  *:*)
    cases=" "
    for spec in "$@"; do
      [[ $spec =~ ^((official|control)-(wav|mp3|mp4|turbo)|(dual|speech|cut|plain|overlap|tail)-(wav|mp3)|(trim|small|late|single)-mp4|(trim|small|single)-turbo):[1-9][0-9]*$ ]] ||
        fail "Invalid benchmark argument: $spec"
      [[ $cases != *" ${spec%:*} "* ]] || fail "Repeated case: ${spec%:*}"
      cases+="${spec%:*} "
    done
    custom_plan="$*"
    set -- local
    ;;
esac
requested_height=${BENCH_HEIGHT:-}
requested_fps=${BENCH_FPS:-}
select_lane() {
  export LANE="$1"
  case $LANE in
    short) BENCH_PLAN='single-mp4:6'; ORDER_OFFSET=0; height=360; fps=15 ;;
    full) BENCH_PLAN='official-mp4:6'; ORDER_OFFSET=0; height=360; fps=15 ;;
    cut-a) BENCH_PLAN='trim-mp4:2'; ORDER_OFFSET=0; height=360; fps=15 ;;
    cut-b) BENCH_PLAN='trim-mp4:2'; ORDER_OFFSET=2; height=360; fps=15 ;;
    cut-c) BENCH_PLAN='trim-mp4:2'; ORDER_OFFSET=4; height=360; fps=15 ;;
    light-2022) BENCH_PLAN='small-mp4:6'; ORDER_OFFSET=3; height=360; fps=30 ;;
    turbo) BENCH_PLAN='small-turbo:6'; ORDER_OFFSET=4; height=360; fps=15 ;;
    hd) BENCH_PLAN='small-mp4:6'; ORDER_OFFSET=0; height=720; fps=30 ;;
    controls) BENCH_PLAN='official-wav:6 official-mp3:6 dual-wav:6 control-mp4:2'; ORDER_OFFSET=1; height=360; fps=15 ;;
    light) BENCH_PLAN='small-mp4:6'; ORDER_OFFSET=0; height=360; fps=15 ;;
    desktop-cut) BENCH_PLAN='trim-mp4:2'; ORDER_OFFSET=0; height=1080; fps=60 ;;
    desktop-studio) BENCH_PLAN='official-mp4:2'; ORDER_OFFSET=4; height=1080; fps=60 ;;
    local) BENCH_PLAN=${custom_plan:?Supply a fixture-format:count argument}; ORDER_OFFSET=0; height=360; fps=15 ;;
    *) fail "Unknown lane $LANE. See --help." ;;
  esac
  export BENCH_PLAN ORDER_OFFSET BENCH_HEIGHT="${requested_height:-$height}" BENCH_FPS="${requested_fps:-$fps}"
  [[ $BENCH_HEIGHT =~ ^[1-9][0-9]*$ && $BENCH_FPS =~ ^[1-9][0-9]*$ ]] ||
    fail 'BENCH_HEIGHT and BENCH_FPS must be positive integers.'
}
seen=' '
workspace=
for lane in "$@"; do
  select_lane "$lane"
  [[ $seen != *" $lane "* ]] || fail "Repeated lane $lane"
  seen+="$lane "
  if [[ $lane == desktop-* ]]; then selected=desktop; else selected=root; fi
  [[ -z $workspace || $workspace == "$selected" ]] || fail 'Run the GPUI and root lanes separately.'
  workspace=$selected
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

if [[ $workspace == desktop ]]; then
  export GITHUB_SHA=16f860b9cec98c08b698bf3463dccd6fa4734161
  toolchain=1.95.0
else
  export GITHUB_SHA=9ab35e45a80a902822acbf8e1404ea2ece0f438b
  toolchain=1.88.0
fi
export BASE_SHA=1ffb28ab4b0121ad0495eab91bd667daaf1bb176
export OLD_SHA=6e3e8bdadb5fc187fb988638eaf033fb2ccd7ce0
export CANDIDATE_SHA=4644f969f590937b741f189b4638f98f918effd4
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
checkout "$work/Cap" https://github.com/dheeraj-juvvadi/Cap.git "$GITHUB_SHA" 96
cd "$work/Cap"
git cat-file -e "$BASE_SHA^{commit}"
git cat-file -e "$OLD_SHA^{commit}"
git diff --exit-code "$CANDIDATE_SHA" HEAD -- crates apps/desktop-gpui Cargo.lock Cargo.toml
checkout performance-fixtures https://github.com/CapSoftware/cap-performance-fixtures.git \
  75c8ed2ed92da26685c3b3590644b54c2460e55e 1

export RUSTUP_TOOLCHAIN="$toolchain-$RUST_TARGET_TRIPLE"
rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal --component rustfmt,clippy
node scripts/setup.js
if [[ $workspace == desktop ]]; then
  node scripts/sync-desktop-versions.mjs
  bash scripts/prepare-gpui-dependency.sh
fi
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
  [[ -s $RUNNER_TEMP/results/summary.jsonl ]] || fail "No summary for $lane"
  mv "$RUNNER_TEMP/results" "$work/results/$LANE"
  printf 'Data: %s\n' "$(cygpath -m "$work/results/$LANE")"
done
