"""Run Cap's unmodified editor-playback-benchmark in alternating fresh processes."""
from pathlib import Path
from statistics import median
import argparse
import json
import os
import re
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("--bins", type=Path, default=Path("target/render-bins"))
parser.add_argument("--fixture", type=Path, default=Path("performance-fixtures/reference-recording.cap"))
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--pairs", type=int, default=6)
parser.add_argument("--frames", type=int, default=360)
parser.add_argument("--parse-only", action="store_true")
args=parser.parse_args()
args.out.mkdir(parents=True, exist_ok=args.parse_only)
env = os.environ.copy()
env["DYLD_LIBRARY_PATH"] = os.pathsep.join([
    str(Path.cwd()/"target/native-deps/lib"),
    str(Path.cwd()/"target/debug"),
    str(Path.cwd()/"target/Frameworks/Spacedrive.framework/Libraries"),
    env.get("DYLD_LIBRARY_PATH","")
])

def parse(path):
    text = path.read_text(errors="replace")
    def match(expr):
        result = re.search(expr, text, flags=re.MULTILINE)
        if result is None:
            raise ValueError(f"Missing {expr} in {path}")
        return result.groups()
    adapter = match(r"^GPU adapter: (.+) \(software=false\)$")[0]
    width,height = map(int,match(r"^Resolution base: (\d+)x(\d+)$"))
    delivered = dict((k,int(v)) for k,v in re.findall(r"(\w+)=(\d+)",match(r"^Frames: (.+)$")[0]))
    if delivered["submitted"] < args.frames:
        raise RuntimeError(f"The benchmark did not reach its target frame count in {path}")
    bgra = int(match(r"^\s*Bgra: (\d+)$")[0])
    if bgra == 0 or bgra != delivered["rendered"]:
        raise RuntimeError(f"Unexpected frame format in {path}")
    fps = float(match(r"^Effective FPS: .* rendered=([.\d]+)$")[0])
    cpu, wall, cpu_pct = map(float,match(r"^Process CPU: ([.\d]+)s over ([.\d]+)s \(([.\d]+)% of one core\)$"))
    stages={}
    for label,avg,p95,maximum,count in re.findall(
        r"^  ([a-z ]+?) +avg= *([\d.]+)ms p95= *([\d.]+)ms max= *([\d.]+)ms samples=(\d+)$", text, flags=re.M):
        stages[label.strip()] = {"avg":float(avg), "p95":float(p95), "max":float(maximum), "samples":int(count)}
    if not all(name in stages for name in ["render steady","render","callback gap"]):
        raise RuntimeError(f"Missing renderer stage timing in {path}")
    steady = stages["render steady"]
    def frequencies(label):
        if label not in text:
            return {}
        lines=text.split(label,1)[1].split("\n\n",1)[0]
        return {name:int(n) for name,n in re.findall(r"^  (\w+): (\d+)$",lines,flags=re.M)}
    startup={}
    for key, pattern in [
        ("warmup_ms",r"^Warmup: ([0-9.]+)ms"),
        ("first_render_ms",r"^  first frame rendered: +([0-9.]+)ms"),
        ("clock_ms",r"^  TOTAL press-to-clock: +([0-9.]+)ms")
    ]:
        value = re.search(pattern,text,re.M)
        if value: startup[key] = float(value.group(1))
    return dict(startup=startup,sources=frequencies("Frame sources:"),skip_reasons=frequencies("Skip reasons:"),adapter=adapter,base=[width,height],target=args.frames,counts=delivered,bgra=bgra,fps=fps,cpu_s=cpu,
                wall_s=wall,cpu_percent=cpu_pct,render_avg_ms=steady["avg"],render_p95_ms=steady["p95"],
                callback_p95_ms=stages["callback gap"]["p95"],stages=stages)

rows=[]
for pair in range(1,args.pairs+1):
    for quality in (["full","half"] if pair%2 else ["half","full"]):
        for variant in (["before","after"] if pair%2 else ["after","before"]):
            log = args.out/f"{quality}-{pair:02d}-{variant}.log"
            if not args.parse_only:
                exe = args.bins / ("editor-playback-benchmark-"+variant)
                cmd = [str(exe),"--recording-path",str(args.fixture),"--fps","60","--frames",str(args.frames),
                       "--resolution",quality,"--bgra-surface","--headless"]
                with log.open("w") as handle:
                    subprocess.run(cmd,env=env,stdout=handle,stderr=subprocess.STDOUT,check=True,timeout=90)
            row = dict(quality=quality,pair=pair,variant=variant,**parse(log))
            rows.append(row)
            print(quality,pair,variant,f"render={row['render_avg_ms']:.2f} ms p95={row['render_p95_ms']:.2f} ms, "
                f"FPS={row['fps']:.1f}, CPU={row['cpu_s']:.2f} s",row["counts"],flush=True)

with (args.out/"editor.jsonl").open("w") as handle:
    for row in rows:
        print(json.dumps(row),file=handle)
summary=[]
for quality in ["full","half"]:
    group = [r for r in rows if r["quality"]==quality]
    stats = {"quality":quality,"pairs":args.pairs}
    for key in ("render_avg_ms","render_p95_ms","callback_p95_ms","cpu_s","cpu_percent","fps"):
        before, after = [[r[key] for r in group if r["variant"]==v] for v in ("before","after")]
        b,a=median(before),median(after)
        stats[key] = dict(before=b,after=a,change_pct=(100*(a/b-1) if b else None),lower=sum(y<x for x,y in zip(before,after)))
    stats["sum_counts"] = {v:{k:sum(r["counts"][k] for r in group if r["variant"]==v) for k in group[0]["counts"]}
                           for v in ("before","after")}
    summary.append(stats)
    print(json.dumps(stats))
(args.out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
