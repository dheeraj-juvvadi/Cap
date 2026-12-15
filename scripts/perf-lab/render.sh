#!/usr/bin/env bash
set -euo pipefail

action=${1:?usage: bash scripts/perf-lab/render.sh before|after|check|compare [result-directory]}
scratch=${RUNNER_TEMP:-"$PWD/target"}
out=${2:-"$scratch/output"}
bins=${CAP_RENDER_BINS:-"$scratch/render-bins"}
fixture=${CAP_RENDER_FIXTURE:-"$PWD/performance-fixtures/reference-recording.cap"}
driver=${CAP_RENDER_DRIVER:-scripts/perf-lab/surface.rs}
jobs=${CARGO_BUILD_JOBS:-3}
mkdir -p "$out" "$bins"
export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
target=${CARGO_TARGET_DIR:-"$PWD/target"}

check_metal() {
  if ! xcrun swift -e 'import Darwin; import Metal
    guard let device = MTLCreateSystemDefaultDevice() else {
      print("No Metal device available on this host")
      exit(78)
    }
    print("Metal device: \(device.name)")' > "$out/render-adapter.txt" 2>&1
  then
    cat "$out/render-adapter.txt"
    echo "::error::Metal preflight failed. No native surface benchmark was run."
    exit 78
  fi
  cat "$out/render-adapter.txt"
}

case "$action" in
  before|after)
    example=crates/rendering/examples/measure-raw-composite.rs
    if [[ -e "$example" || -L "$example" ]]; then
      echo "Refusing to overwrite $example" >&2
      exit 1
    fi
    cp "$driver" "$example"
    trap 'rm -f "$example"' EXIT
    {
      if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        git rev-parse HEAD
        git diff HEAD -- crates/rendering/src
      fi
      shasum -a 256 "$example" crates/rendering/src/{composite_frame,lib,overlay_layers/native_tests}.rs
      rustc -vV
      uname -sm
      sw_vers
    } > "$out/render-$action-build.txt"
    cargo build --locked -j "$jobs" -p cap-rendering --example measure-raw-composite
    cp "$target/debug/examples/measure-raw-composite" "$bins/surface-$action"
    exit 0
    ;;
  check)
    check_metal
    exit 0
    ;;
  compare)
    check_metal
    ;;
  *)
    echo "Unknown action $action" >&2
    exit 2
    ;;
esac

for file in "$bins/surface-before" "$bins/surface-after" "$fixture/recording-meta.json"; do
  if [[ ! -f "$file" ]]; then
    echo "Missing input $file" >&2
    exit 1
  fi
done

export CAP_RENDER_DYLIB_PATH="$target/debug:$PWD/target/debug:$PWD/target/Frameworks/Spacedrive.framework/Libraries:${DYLD_LIBRARY_PATH:-}"
python3 - "$bins" "$out" "$fixture" <<'PY'
from pathlib import Path
import json
import os
import statistics
import subprocess
import sys

os.environ["DYLD_LIBRARY_PATH"] = os.environ["CAP_RENDER_DYLIB_PATH"]
bins, out, fixture = map(Path, sys.argv[1:])
pairs = int(os.environ.get("CAP_RENDER_PAIRS", "7"))
frames = int(os.environ.get("CAP_RENDER_FRAMES", "360"))
width = int(os.environ.get("CAP_RENDER_WIDTH", "1920"))
height = int(os.environ.get("CAP_RENDER_HEIGHT", "1080"))
if pairs < 1 or not 0 < frames <= 900:
    raise ValueError("Need at least one run pair and 1–900 timed frames")
variants = ["before", "after"]
records = []
raw = out / "render-runs.jsonl"
raw.write_text("")

def run(variant, mode, verify, control, pair):
    command = [str(bins / ("surface-" + variant)), str(fixture), mode, str(width), str(height), str(frames)]
    if verify:
        command.append("--verify")
    if control:
        command.append("--screen-only")
    result = subprocess.run(command, text=True, check=True, stdout=subprocess.PIPE)
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    if len(payload["times_ms"]) != frames or payload["mode"] != mode:
        raise RuntimeError(f"Unexpected output from {variant} {mode}")
    if payload["camera_frames"] != (0 if control else frames + payload["warmup"]):
        raise RuntimeError(f"Missing camera in {variant} {mode}")
    payload.update(pair=pair, variant=variant)
    records.append(payload)
    with raw.open("a") as handle:
        print(json.dumps(payload), file=handle)
    print(f"{variant} {mode} {payload['output']} {'screen-only' if control else 'camera'} "
          f"{'verify' if verify else 'pair ' + str(pair)} "
          f"median {payload['median_ms']:.3f} ms, p95 {payload['p95_ms']:.3f} ms, hash {payload['hash']}", flush=True)
    return payload

cases = [(mode, control) for control in (False, True) for mode in ("bgra", "nv12")]
for mode, control in cases:
    before, after = [run(v, mode, True, control, 0) for v in variants]
    if before["output"] != after["output"] or before["adapter"] != after["adapter"]:
        raise RuntimeError("Mismatched adapter or dimensions")
    for sample in (before, after):
        if len(sample["frame_hashes"]) != frames + sample["warmup"] or not sample["hash"]:
            raise RuntimeError("Missing frame hashes")
    if before["frame_hashes"] != after["frame_hashes"] or before["hash"] != after["hash"]:
        differences = [n for n, values in enumerate(zip(before["frame_hashes"], after["frame_hashes"])) if values[0] != values[1]]
        raise RuntimeError(f"{mode}, control={control}, {len(differences)} differing frames, first indices {differences[:16]}")

for pair in range(1, pairs+1):
    for mode, control in cases if pair % 2 else reversed(cases):
        for variant in variants if pair % 2 else reversed(variants):
            run(variant, mode, False, control, pair)

summary = []
for mode, control in cases:
    case = [r for r in records if r["mode"] == mode and r["screen_only"] == control]
    row = dict(mode=mode, output=case[0]["output"], adapter=case[0]["adapter"],
               screen_only=control, pairs=pairs, frames=frames, verified_hash=case[0]["hash"])
    for metric in ["median_ms", "mean_ms", "p95_ms"]:
        before, after = [[r[metric] for r in case if r["variant"] == v and not r["verified"]] for v in variants]
        b, a = statistics.median(before), statistics.median(after)
        row[metric] = dict(before=b, after=a, reduction_pct=(1-a/b)*100,
                           faster_pairs=sum(y<x for x,y in zip(before,after)))
    summary.append(row)
    print(json.dumps(row))
(out / "render-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
PY

