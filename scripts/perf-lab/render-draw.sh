#!/usr/bin/env bash
set -euo pipefail
action=${1:?usage: bash scripts/perf-lab/render-draw.sh build|run|smoke [result-directory]}
scratch=${RUNNER_TEMP:-"$PWD/target"}
out=${2:-"$scratch/output"}
bins=${CAP_RENDER_BINS:-"$scratch/render-bins"}
source_dir="$(cd "$(dirname "$0")" && pwd)"
jobs=${CARGO_BUILD_JOBS:-3}
target=${CARGO_TARGET_DIR:-"$PWD/target"}
mkdir -p "$out" "$bins"
if [[ "$action" == build ]]; then
  export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
  example=crates/rendering/examples/measure-camera-draw.rs
  if [[ -e "$example" || -L "$example" ]]; then
    echo "Refusing to overwrite $example" >&2
    exit 1
  fi
  cp "$source_dir/camera_draw.rs" "$example"
  trap 'rm -f "$example"' EXIT
  {
    shasum -a 256 "$example" crates/rendering/src/{composite_frame,lib}.rs crates/rendering/src/shaders/composite-video-frame*.wgsl
    rustc -vV
    uname -sm
    sw_vers
  } > "$out/render-draw-build.txt"
  cargo build --locked -j "$jobs" -p cap-rendering --example measure-camera-draw
  cp "$target/debug/examples/measure-camera-draw" "$bins/measure-camera-draw"
  exit 0
fi
case "$action" in
  run) args=() ;;
  smoke) args=(--quick) ;;
  *) echo "Unknown action $action" >&2; exit 2 ;;
esac
bash "$source_dir/render.sh" check "$out"
raw="$out/render-draw-$action.jsonl"
DYLD_LIBRARY_PATH="$target/debug:$PWD/target/debug:$PWD/target/Frameworks/Spacedrive.framework/Libraries:${DYLD_LIBRARY_PATH:-}" \
  "$bins/measure-camera-draw" ${args[@]+"${args[@]}"} > "$raw"
python3 - "$raw" <<'PY'
import json, sys
with open(sys.argv[1]) as file:
    rows = [json.loads(line) for line in file]
if len(rows) != 6:
    raise RuntimeError("Expected two resolutions and three cases at each")
for r in rows:
    print(f"{r['case']} {r['output']} {r['pipeline']}: {r['before_ms']:.3f} -> {r['after_ms']:.3f} ms, "
          f"{r['reduction_pct']:+.2f}% reduction, {r['faster_pairs']}/{r['pairs']} pairs faster, "
          f"{r['raster_area_pct']:.2f}% scissor area, {r['verified_bytes']} bytes checked")
PY

