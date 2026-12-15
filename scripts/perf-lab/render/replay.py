"""Replay the exact randomized process sequence or collect stock playback benchmark logs."""
from pathlib import Path
import argparse
import json
import os
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("case", choices=["bgra-randomized", "playback"])
parser.add_argument("--bins", type=Path, default=Path("target/render-bins"))
parser.add_argument("--fixture", type=Path, default=Path("performance-fixtures/reference-recording.cap"))
parser.add_argument("--out", type=Path, required=True)
args = parser.parse_args()
args.out.mkdir(parents=True, exist_ok=False)
env = os.environ.copy()
env["DYLD_LIBRARY_PATH"] = os.pathsep.join([
    str(Path.cwd()/"target/native-deps/lib"),
    str(Path.cwd()/"target/debug"),
    str(Path.cwd()/"target/Frameworks/Spacedrive.framework/Libraries"),
    env.get("DYLD_LIBRARY_PATH","")
])
root = Path(__file__).resolve().parent
if args.case == "playback":
    for pair in range(1,8):
        for variant in (["before","after"] if pair%2 else ["after","before"]):
            exe = args.bins / ("playback-pipeline-benchmark-"+variant)
            cmd = [str(exe), "--recording-path", str(args.fixture), "--fps", "60", "--frames", "360"]
            log = args.out/f"pair-{pair:02d}-{variant}.log"
            with log.open("w") as handle:
                subprocess.run(cmd, env=env, stdout=handle, stderr=subprocess.STDOUT, check=True)
            assert "BENCHMARK COMPLETE" in log.read_text()
            print(log)
else:
    run_order = (root/"runs/bgra-randomized.jsonl").read_text().splitlines()
    for line in run_order:
        ref = json.loads(line)
        exe = args.bins / ("surface-"+ref["variant"])
        cmd = [str(exe),str(args.fixture),"bgra",*map(str,ref["base"]),str(ref["frames"])]
        if ref["screen_only"]:
            cmd.append("--screen-only")
        run = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, text=True, check=True)
        row = json.loads(run.stdout.strip().splitlines()[-1])
        for field in ("camera_frames", "frames", "warmup", "mode", "screen_only", "base", "output"):
            if row[field] != ref[field]:
                raise RuntimeError(f"Inconsistent {field} on {ref['case']} pair {ref['pair']}")
        row.update({k:ref[k] for k in ("case","variant","pair","order")})
        with (args.out/"bgra-randomized.jsonl").open("a") as handle:
            print(json.dumps(row),file=handle)
        print(row["case"],row["pair"],row["variant"],f"{row['mean_ms']:.3f} ms",flush=True)
