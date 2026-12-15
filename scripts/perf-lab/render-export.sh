#!/usr/bin/env bash
set -euo pipefail
# Run from Cap root. Use before on the clean baseline, then after and compare on the candidate.
action=${1:?usage: bash scripts/perf-lab/render-export.sh before|after|compare [result-directory]}
scratch=${RUNNER_TEMP:-"$PWD/target"}
out=${2:-"$scratch/output"}
bins=${CAP_RENDER_EXPORT_BINS:-"$scratch/render-export-bins"}
fixture=${CAP_RENDER_FIXTURE:-"$PWD/performance-fixtures/reference-recording.cap"}
target=${CARGO_TARGET_DIR:-"$PWD/target"}
mkdir -p "$out" "$bins"
export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
case "$action" in
  before|after)
    {
      if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        git rev-parse HEAD
        git diff HEAD -- crates/rendering/src
      fi
      shasum -a 256 crates/export/examples/export-turbo-benchmark.rs crates/rendering/src/{composite_frame,lib,overlay_layers/native_tests}.rs
      rustc -vV
      uname -sm
      sw_vers
    } > "$out/export-$action-build.txt"
    cargo build --locked -j "${CARGO_BUILD_JOBS:-3}" -p cap-export --example export-turbo-benchmark
    cp "$target/debug/examples/export-turbo-benchmark" "$bins/export-$action"
    shasum -a 256 "$bins/export-$action" >> "$out/export-$action-build.txt"
    exit 0
    ;;
  compare)
    command -v ffprobe >/dev/null || { echo "ffprobe is required to validate each MP4" >&2; exit 1; }
    if ! xcrun swift -e 'import Darwin; import Metal
      guard let device = MTLCreateSystemDefaultDevice() else { print("No Metal device"); exit(78) }
      print("Metal device: \(device.name)")' > "$out/export-adapter.txt" 2>&1
    then
      cat "$out/export-adapter.txt"
      echo "::error::Metal preflight failed. No export results." >&2
      exit 78
    fi
    cat "$out/export-adapter.txt"
    ;;
  *) echo "Unknown action $action" >&2; exit 2 ;;
esac
export CAP_RENDER_DYLIB_PATH="$target/debug:$PWD/target/native-deps/lib:$PWD/target/debug:$PWD/target/Frameworks/Spacedrive.framework/Libraries:${DYLD_LIBRARY_PATH:-}"
python3 - "$bins" "$out" "$fixture" <<'PY'
from fractions import Fraction
from pathlib import Path
from statistics import median
import hashlib, json, os, re, shutil, subprocess, sys, tempfile

bins, out, fixture = [Path(x).resolve() for x in sys.argv[1:]]
pairs = int(os.environ.get("CAP_EXPORT_PAIRS","3"))
bases = os.environ.get("CAP_EXPORT_BASES","1920x1080").split(",")
variants = ["before", "after"]
if pairs < 1 or len(set(bases)) != len(bases) or any(s not in ("1920x1080","3840x2160") for s in bases):
    raise ValueError("Specify at least one pair and distinct 1920x1080,3840x2160 base resolutions")
for path in [bins/"export-before", bins/"export-after", fixture/"recording-meta.json", fixture/"project-config.json"]:
    if not path.is_file():
        raise FileNotFoundError(path)
raw = out / "export-runs.jsonl"
raw.touch(exist_ok=False)
keep = os.environ.get("CAP_EXPORT_KEEP")
env = {k:v for k,v in os.environ.items() if not k.startswith("TURBO_BENCH_")}
env.update(DYLD_LIBRARY_PATH=env["CAP_RENDER_DYLIB_PATH"], CAP_RENDER_LOOP_STATS="1", RUST_LOG="warn,cap_export::mp4=info")
records = []
def run(variant, base, pair):
    w,h = map(int,base.split("x"))
    name = f"export-{base}-{pair:02d}-{variant}"
    logfile = out/(name+".log")
    with tempfile.TemporaryDirectory(prefix="cap-export-",dir=out.parent) as tmp:
        project = Path(tmp)/"project.cap"
        mp4 = Path(tmp)/"output.mp4"
        clone = subprocess.run(["cp","-Rc",str(fixture),str(project)],capture_output=True)
        if clone.returncode != 0:
            shutil.copytree(fixture, project, dirs_exist_ok=True)
        cmd = [str(bins/("export-"+variant)),str(project),str(mp4),str(w),str(h),"60","standard"]
        print(name, flush=True)
        with logfile.open("w") as log:
            result = subprocess.run(cmd,env=env,stdout=subprocess.PIPE,stderr=log,text=True,timeout=420)
        text = re.sub(r"\x1b\[[0-9;]*m","",logfile.read_text(errors="replace"))
        if result.returncode:
            print(text[-2500:],file=sys.stderr)
            result.check_returncode()
        obj = json.loads(result.stdout.strip().splitlines()[-1])
        if obj["mode"] != "standard" or obj["bytes"] <= 0 or obj["bytes"] != mp4.stat().st_size or obj["wallSecs"] <= 0:
            raise RuntimeError(f"Invalid export {obj}")
        streams = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries",
            "stream=codec_name,codec_type,width,height,r_frame_rate,sample_rate,channels,nb_frames,start_time,duration",
            "-of","json",str(mp4)]))["streams"]
        videos = [s for s in streams if s["codec_type"]=="video"]
        audios = [s for s in streams if s["codec_type"]=="audio"]
        if len(videos)!=1 or len(audios)!=1:
            raise RuntimeError(f"Unexpected streams {streams}")
        v,a = videos[0],audios[0]
        if v["codec_name"] != "h264" or a["codec_name"] != "aac" or Fraction(v["r_frame_rate"]) != 60 or int(v["nb_frames"]) != obj["frames"]:
            raise RuntimeError(f"Unexpected stream on {name}: {streams} for {obj['frames']} frames")
        if abs(float(v["duration"])-float(a["duration"]))>0.1:
            raise RuntimeError(f"Excessive A/V duration gap on {name}: {streams}")
        flags = re.findall(r"\b(zero_copy_input|hardware_video)=(true|false)",text)
        encoder = {k:v=="true" for k,v in flags}
        if len(encoder)!=2:
            raise RuntimeError(f"Missing encoder selection in {logfile}")
        stats_line = next((s for s in text.splitlines() if "NV12 export loop stats" in s),"")
        loop = {k:int(n) for k,n in re.findall(r"\b([a-z_]+)=(\d+)",stats_line)}
        digest=hashlib.sha256()
        with mp4.open("rb") as handle:
            for chunk in iter(lambda:handle.read(2**20),b""):
                digest.update(chunk)
        obj.update(variant=variant,base=base,pair=pair,encoder=encoder,streams=streams,loop=loop,sha256=digest.hexdigest())
        if keep and pair==1:
            destination=Path(keep).resolve()/(name+".mp4")
            destination.parent.mkdir(exist_ok=True,parents=True)
            if destination.exists(): raise FileExistsError(destination)
            shutil.move(mp4,destination)
    with raw.open("a") as log:
        print(json.dumps(obj),file=log)
    records.append(obj)
    print(f"{name} wall={obj['wallSecs']:.3f}s, {obj['exportFps']:.2f} fps, "
          f"CPU={obj['cpuSecs']:.3f}s, {v['width']}×{v['height']} {v['nb_frames']} frames, {encoder}, {loop}",flush=True)

for pair in range(1,pairs+1):
    for base in bases if pair%2 else reversed(bases):
        for variant in variants if pair%2 else reversed(variants):
            run(variant,base,pair)

summary=[]
for base in bases:
    data = [r for r in records if r["base"]==base]
    first = data[0]
    if any(r["streams"]!=first["streams"] or r["encoder"]!=first["encoder"] for r in data):
        raise RuntimeError(f"Mismatched output streams or encoders for {base}. Inspect {raw}")
    row = dict(base=base,pairs=pairs,streams=first["streams"],encoder=first["encoder"])
    grouped = [[r["sha256"] for r in data if r["variant"]==v] for v in variants]
    row["identical_mp4_pairs"] = sum(x==y for x,y in zip(*grouped))
    row["distinct_files"] = len(set(grouped[0]+grouped[1]))
    for metric in ["wallSecs","exportFps","cpuSecs","peakRssMb","bytes","prepareMs","render_ms","encoder_send_ms"]:
        if metric not in first and not all(metric in r["loop"] for r in data):
            continue
        before,after = [[r.get(metric,r["loop"].get(metric)) for r in data if r["variant"]==v] for v in variants]
        b,a=median(before),median(after)
        row[metric]=dict(before=b,after=a,change_pct=(100*(a/b-1) if b else None),lower_pairs=sum(y<x for x,y in zip(before,after)))
    summary.append(row)
    print(json.dumps(row))
(out/"export-summary.json").write_text(json.dumps(summary,indent=2)+"\n")
PY
