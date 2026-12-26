import hashlib
import json
import os
import platform
import shutil
import statistics
import subprocess
from pathlib import Path

if os.environ["LAB_RUNNER_TYPE"] != "github-hosted":
    raise SystemExit("Use GitHub-hosted runners")

mac = os.environ["RUNNER_OS"] == "macOS"
root = Path.cwd()
work = Path(os.environ["RUNNER_TEMP"]) / "desktop"
results = work / "results"
results.mkdir(exist_ok=True)
reference = root / "performance-fixtures/reference-recording.cap"
asset = root / "apps/desktop-gpui/assets/music/lofi-study-calm-peaceful-chill-hop-fassounds.mp3"
binaries = {name: work / "bin" / (name if mac else name + ".exe") for name in ("base", "head")}
env = dict(os.environ, CAP_RENDER_LOOP_STATS="0", CAP_GPUI_APP_DATA_DIR=str(work / "profile"), BENCH_FPS="60")
if mac:
    native = root / "target/native-deps"
    env["DYLD_LIBRARY_PATH"] = f"{native}/lib:{native}/onnxruntime/lib"
    env["ORT_DYLIB_PATH"] = str(native / "onnxruntime/lib/libonnxruntime.dylib")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(name, row):
    with (results / (name + ".jsonl")).open("a", encoding="utf-8") as output:
        print(json.dumps(row, sort_keys=True), file=output)
    print(name, row, flush=True)


def prepare(kind):
    project = work / (kind + ".cap")
    config = json.loads((reference / "project-config.json").read_text(encoding="utf-8"))
    length = 30.818333
    if kind == "trim":
        project.mkdir()
        voice = project / "voice.mp3"
        subprocess.run(["curl", "-fsSL", "--max-time", "90", "-o", str(voice),
                        "https://archive.org/download/adventures_sherlock_holmes_rg_librivox/adventuresholmes_01_doyle_64kb.mp3"], check=True)
        if digest(voice.read_bytes()) != "08dbdb62400d61e51ef3bc1cb6112306c5cf253821f5f295e2b0b698d35e70f2":
            raise ValueError("Unexpected speech fixture")
        shutil.copyfile(reference / "content/segments/segment-0/display.mp4", project / "display.mp4")
        clip = dict(display=dict(path="display.mp4", fps=59), mic=dict(path="voice.mp3"))
        meta = dict(pretty_name="Speech excerpt", platform="MacOS", segments=[clip])
        (project / "recording-meta.json").write_text(json.dumps(meta))
        length = 15
        config["clips"] = []
        config["camera"]["hide"] = True
        config["timeline"] = dict(segments=[dict(recordingSegment=0, timescale=1, start=0, end=length)], zoomSegments=[])
    else:
        shutil.copytree(reference, project, ignore=shutil.ignore_patterns(".DS_Store", ".recovery.lock"))
    config["audio"].update(mute=False, improve=False)
    if kind == "control":
        config["timeline"]["audioSegments"] = []
    else:
        shutil.copyfile(asset, project / "music.mp3")
        config["timeline"]["audioSegments"] = [
            dict(path="music.mp3", start=0.25, end=7.75, trimStart=0.5, volumeDb=-18, fadeIn=0.5, fadeOut=1.0),
            dict(path="music.mp3", start=length-6.5, end=length, trimStart=8.5, volumeDb=-21, fadeIn=0.5, fadeOut=0.5),
        ]
    (project / "project-config.json").write_text(json.dumps(config), encoding="utf-8")
    copies = {side: work / f"{kind}-{side}.cap" for side in binaries}
    for path in copies.values():
        shutil.copytree(project, path)
    shutil.rmtree(project)
    return copies


def frames(path, stream, *options):
    output = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
        "-map", f"0:{stream}:0", *options, "-f", "framemd5", "-",
    ])
    records = [line for line in output.splitlines() if line and not line.startswith(b"#")]
    if not records:
        raise ValueError(f"No {stream} frames in {path}")
    timing = [line.rsplit(b",", 1)[0] for line in records]
    return dict(count=len(records), sha256=digest(output), timing=digest(b"\n".join(timing)))


def measure(kind, project, side, height, pair, replace):
    mode = "mp4" if height else "wav"
    key = f"{kind}-{height}-{side}"
    path = work / f"{key}.{mode}"
    if not replace:
        path.unlink(missing_ok=True)
    child_env = dict(env, BENCH_HEIGHT=str(height))
    if replace:
        child_env["EXISTING_MP4"] = "1"
    log = work / f"{key}-{pair}.log"
    with log.open("wb") as file:
        run = subprocess.run([binaries[side], mode, project, path], env=child_env,
                             stdout=file, stderr=subprocess.STDOUT, timeout=2300)
    lines = log.read_text(encoding="utf-8", errors="replace")
    if run.returncode or "AudioToolbox AAC encoder unavailable" in lines:
        raise RuntimeError(f"{key} export or AAC selection failed\n{lines[-1600:]}")
    metrics = json.loads(next(line for line in reversed(lines.splitlines()) if line.startswith("{")))
    if mode == "wav":
        signature = {"wav": digest(path.read_bytes())}
    else:
        expected = 900 if kind == "trim" else 1850
        if metrics["frames"] != expected or metrics["reports"] != expected:
            raise ValueError(f"{key} did not export {expected} frames")
        if metrics["streaming"] != (side == "head" or kind == "control"):
            raise ValueError(f"{key} used an unexpected renderer")
        signature = dict(aac=frames(path, "a", "-c:a", "copy"),
                         decoded=frames(path, "a", "-c:a", "pcm_f32le"),
                         video=frames(path, "v", "-fps_mode", "passthrough"))
        if signature["video"]["count"] != expected:
            raise ValueError(f"{key} incomplete video output")
        metrics["render_us"] = metrics["elapsed_us"] - metrics["start_us"]
    write("runs", dict(kind=kind, height=height, side=side, pair=pair, replacement=replace,
                       metrics=metrics, hashes=signature))
    return metrics, signature


write("source", dict(base=env["BASE_SHA"], head=env["CANDIDATE_SHA"], workflow=env["GITHUB_SHA"],
                     os=platform.platform(), cpu=platform.processor(), cores=os.cpu_count(),
                     music_sha256=digest(asset.read_bytes())))
mismatches = []
for kind in (("control", "official") if mac else ("official", "trim")):
    projects = prepare(kind)
    for height in ((540, 1080, 0) if mac else (1080,)):
        reference_hashes = None
        timings = {name: [] for name in binaries}
        for pair in range(3 if height else 1):
            order = ("head", "base") if pair == 1 else ("base", "head")
            for side in order:
                metrics, hashes = measure(kind, projects[side], side, height, pair, mac and pair == 2)
                if reference_hashes is None:
                    reference_hashes = hashes
                for field in hashes:
                    if hashes[field] != reference_hashes[field]:
                        mismatches.append([kind, height, pair, side, field])
                if pair:
                    timings[side].append(metrics)
        if height:
            for side, samples in timings.items():
                medians = {k: statistics.median(r[k] for r in samples)
                           for k in ("elapsed_us", "render_us", "peak_mib", "cpu_ms")}
                write("medians", dict(kind=kind, height=height, side=side, **medians))
    for path in projects.values():
        shutil.rmtree(path)
write("parity", dict(mismatches=mismatches))
if mismatches:
    raise SystemExit("Export mismatches detected")
