"""Verify that the duration decision is per track, including a short and long input together."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from compare import binary_env, decode, ff, make_project, sha


def run_pair(work, opts, mic, system, hashes):
    outputs = []
    for side in ("before", "after"):
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            folder = Path(tmp)
            project = folder / "short.cap"
            make_project(project, work, "short", opts.fixture)
            shutil.copyfile(work / f"mic-{mic}.ogg", project / "audio-input.ogg")
            shutil.copyfile(work / f"system-{system}.ogg", project / "system_audio.ogg")
            binary = opts.bins / (side + (".exe" if os.name == "nt" else ""))
            env = dict(binary_env(), CAP_GPUI_APP_DATA_DIR=str(folder / "profile"), CAP_GPUI_MUTE_AUDIO="1",
                       BENCH_CASE="short", BENCH_TURBO="0", BENCH_HEIGHT="720")
            data = subprocess.check_output([binary, project], env=env, text=True, timeout=120,
                                           stderr=subprocess.STDOUT)
            trial = json.loads(next(line for line in reversed(data.splitlines()) if line.startswith("{")))
            assert trial["streaming"] and trial["ready_tracks"] == 2 and trial["frames"] == 300
            assert all(abs(frames / 48000 - duration) < 0.12 for frames, duration in zip(trial["samples"], (mic, system)))
            expected = int(mic >= 30) + int(system >= 30) if side == "after" else 0
            assert trial["reused"] == expected, (side, mic, system, trial["reused"])
            output = project / "output/result.mp4"
            row = dict(side=side, mic_seconds=mic, system_seconds=system,
                       mic_hash=hashes[f"mic-{mic}"], system_hash=hashes[f"system-{system}"],
                       samples=trial["samples"], reused=trial["reused"], audio=decode(output, "a"), video=decode(output, "v"))
            assert row["video"]["count"] == 300 and row["audio"]["samples"] in (480000, 480256)
            outputs.append(row)
    for key in ("samples", "audio", "video"):
        assert outputs[0][key] == outputs[1][key]
    print(f"{mic}s mic and {system}s system → {outputs[1]['reused']} reused, identical outputs", flush=True)
    return outputs


def main():
    parser = argparse.ArgumentParser()
    for name in ("fixture", "bins", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    opts = parser.parse_args()
    original = opts.fixture / "content/segments/segment-0"
    with tempfile.TemporaryDirectory() as directory, opts.out.open("x") as output:
        work = Path(directory)
        (work / "ogg-20").mkdir()
        ff("-i", original / "display.mp4", "-t", "15", "-an", "-vf", "scale=-2:720,fps=30",
           "-c:v", "libx264", "-g", "60", "-bf", "0", "-preset", "fast", "-pix_fmt", "yuv420p", work / "seed.mp4")
        ff("-stream_loop", "-1", "-i", work / "seed.mp4", "-t", "32", "-c", "copy", work / "ogg-20/display.mp4")
        hashes = {}
        for kind, src in (("mic", "audio-input.ogg"), ("system", "system_audio.ogg")):
            for sec in (29, 31):
                p = work / f"{kind}-{sec}.ogg"
                ff("-stream_loop", "-1", "-i", original / src, "-t", str(sec), "-c", "copy", p)
                hashes[p.stem] = sha(p)
        for mic, system in ((29, 29), (29, 31), (31, 29), (31, 31)):
            for row in run_pair(work, opts, mic, system, hashes):
                print(json.dumps(row), file=output, flush=True)


if __name__ == "__main__":
    assert __debug__
    main()
