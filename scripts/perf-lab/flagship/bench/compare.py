"""Counterbalanced MP4 exports with real editor startup, source loading and first preview."""
import argparse
import array
import hashlib
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

CASES = ("head", "tail", "short", "full", "reference", "replace", "turbo", "missing", "cold")
TIMINGS = ("open_ms", "preview_ms", "ready_ms", "prepare_ms", "first_ms", "total_ms", "end_to_end_ms",
           "export_cpu_ms", "initial_to_ready_cpu_ms", "cpu_ms", "ready_mib", "peak_mib")
assert __debug__


def ff(*options):
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-n", *options], check=True)


def sha(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for part in iter(lambda: f.read(1024 * 1024), b""):
            h.update(part)
        return h.hexdigest()


def fragments(path):
    size = path.stat().st_size
    count = 0
    with path.open("rb") as f:
        while f.tell() < size:
            start = f.tell()
            raw = f.read(8)
            assert len(raw) == 8
            length = int.from_bytes(raw[:4], "big")
            if length == 1:
                length = int.from_bytes(f.read(8), "big")
            elif length == 0:
                length = size - start
            assert start + length >= f.tell() and start + length <= size
            count += raw[4:] == b"moof"
            f.seek(start + length)
    return count


def binary_env():
    lib = Path("target/native-deps").resolve()
    env = dict(os.environ)
    if sys.platform == "darwin":
        env.update(DYLD_LIBRARY_PATH=f"{lib}/lib:{lib}/onnxruntime/lib",
                   ORT_DYLIB_PATH=str(lib / "onnxruntime/lib/libonnxruntime.dylib"))
    elif sys.platform == "linux":
        env.update(LD_LIBRARY_PATH=f"{lib}/lib:{Path('target/debug').resolve()}",
                   ORT_DYLIB_PATH=str(lib / "onnxruntime/lib/libonnxruntime.so"))
    return env


def make_media(folder, options):
    seed = folder / "excerpt.mp4"
    segment = options.fixture / "content/segments/segment-0"
    source_types = set()
    for label, _ in options.plan:
        if label != "reference":
            source_types.add("m4a" if label.startswith("aac-") else "ogg")
    ff("-i", segment / "display.mp4", "-an", "-t", "15", "-vf", "scale=-2:720,fps=30", "-c:v", "libx264",
       "-preset", "fast", "-g", "60", "-bf", "0", "-pix_fmt", "yuv420p", seed)
    media = {}
    stems = (("audio-input", 1), ("system_audio", 2))
    if "m4a" in source_types:
        writer = (options.bins / ("record-aac.exe" if os.name == "nt" else "record-aac")).resolve()
        for stem, channels in stems:
            ff("-i", segment / (stem + ".ogg"), "-map", "0:a:0", "-ar", "48000", "-ac", str(channels),
               "-f", "f32le", folder / (stem + ".pcm"))
    for seconds in (20, 1200):
        display = folder / f"display-{seconds}.mp4"
        ff("-stream_loop", "-1", "-i", seed, "-t", str(seconds), "-c", "copy", display)
        duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                                  "-of", "csv=p=0", display]))
        assert abs(duration - seconds) < 0.1
        media[display.name] = dict(duration=duration, bytes=display.stat().st_size, sha256=sha(display))
        for source in sorted(source_types):
            root = folder / f"{source}-{seconds}"
            root.mkdir()
            shutil.copy2(display, root / "display.mp4")
            for stem, channels in stems:
                path = root / f"{stem}.{source}"
                recording = {}
                if source == "m4a":
                    fragment = folder / f"fragments-{seconds}-{stem}.m4a"
                    result = subprocess.check_output([writer, fragment, str(seconds), str(channels),
                                                      folder / (stem + ".pcm"), path],
                                                     env=binary_env(), timeout=300, text=True)
                    recording = json.loads(next(line for line in result.splitlines() if line.startswith("{")))
                    assert recording["channels"] == channels and recording["seconds"] == seconds
                    assert recording["finalized_bytes"] == path.stat().st_size
                    assert recording["fragmented_bytes"] == fragment.stat().st_size
                    recording["fragment_count"] = fragments(fragment)
                    recording["fragmented_sha256"] = sha(fragment)
                    assert recording["fragment_count"] >= seconds // 3
                    assert fragments(path) == 0, "Expected Cap's finalized MP4 audio container"
                    fragment.unlink()
                else:
                    ff("-stream_loop", "-1", "-i", segment / path.name, "-t", str(seconds), "-c", "copy", path)
                probed = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                    "format=duration:stream=codec_name,channels,sample_rate", "-of", "json", path]))
                length = float(probed["format"]["duration"])
                stream, = probed["streams"]
                assert abs(length - seconds) < 1, (path.name, length)
                assert stream["channels"] == channels and stream["sample_rate"] == "48000"
                assert stream["codec_name"] == ("aac" if source == "m4a" else "opus")
                media[f"{seconds}/{path.name}"] = dict(duration=length, bytes=path.stat().st_size,
                                                        sha256=sha(path), recording=recording, **stream)
    return media


def make_project(path, folder, label, fixture):
    case = label.removeprefix("aac-")
    source = "m4a" if label.startswith("aac-") else "ogg"
    if case == "reference":
        shutil.copytree(fixture, path, ignore=shutil.ignore_patterns("output", ".recovery.lock", ".DS_Store"))
    else:
        length = 20 if case in ("short", "full") else 1200
        shutil.copytree(folder / f"{source}-{length}", path)
        origin = -1024/48000 if source == "m4a" and sys.platform == "win32" else 0.
        system = {"darwin": "MacOS", "linux": "Linux", "win32": "Windows"}[sys.platform]
        meta = dict(platform=system if source == "m4a" else "MacOS", pretty_name="Study",
                    status=dict(status="Complete"), segments=[dict(
                        display=dict(path="display.mp4", fps=30, start_time=0.),
                        mic=dict(path=f"audio-input.{source}", start_time=origin),
                        system_audio=dict(path=f"system_audio.{source}", start_time=origin))])
        (path / "recording-meta.json").write_text(json.dumps(meta))
        cfg = json.loads((fixture / "project-config.json").read_text(encoding="utf-8"))
        start = 1189 if case == "tail" else 0
        end = 20 if case == "full" else start + 10
        cfg["timeline"] = dict(segments=[dict(recordingSegment=0, timescale=1, start=start, end=end)], zoomSegments=[])
        cfg["audio"].update(improve=False, mute=False)
        cfg["camera"]["hide"] = True
        cfg["clips"] = []
        (path / "project-config.json").write_text(json.dumps(cfg))
    (path / ".disposable-benchmark").touch()
    (path / "output").mkdir()
    if case == "replace":
        shutil.copy2(folder / "excerpt.mp4", path / "output/result.mp4")


def decode(path, kind):
    options = ["-acodec", "pcm_f32le"] if kind == "a" else ["-fps_mode", "passthrough"]
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-i", path,
                                   "-map", "0:" + kind + ":0", *options, "-f", "framemd5", "-"])
    lines = [line for line in raw.splitlines() if not line.startswith(b"#")]
    assert lines
    return dict(count=len(lines), samples=sum(int(line.split(b",")[3]) for line in lines),
                digest=hashlib.sha256(raw).hexdigest(),
                timing=hashlib.sha256(b"\n".join(line.rsplit(b",", 1)[0] for line in lines)).hexdigest())


def pcm(path):
    samples = subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-i", path,
                                       "-map", "0:a:0", "-f", "f32le", "-"])
    return array.array("f", samples)


def trial(folder, label, pair, side, path, options):
    case = label.removeprefix("aac-")
    with tempfile.TemporaryDirectory(dir=folder) as root:
        project = Path(root) / "lecture.cap"
        make_project(project, folder, label, options.fixture)
        output = project / "output/result.mp4"
        env = dict(binary_env(), CAP_GPUI_APP_DATA_DIR=str(Path(root) / "profile"), CAP_GPUI_MUTE_AUDIO="1",
                   BENCH_CASE=case, BENCH_TURBO=str(int(case == "turbo")), BENCH_HEIGHT=str(options.height))
        exe = (options.bins / (side + (".exe" if os.name == "nt" else ""))).resolve()
        log = options.out / f"{label}-{pair}-{side}.log"
        with log.open("wb") as f:
            result = subprocess.run([exe, project], env=env, stdout=f, stderr=subprocess.STDOUT, timeout=300)
        text = log.read_text(encoding="utf-8", errors="replace")
        if result.returncode:
            print(text[-2400:])
            raise RuntimeError((case, pair, side, result.returncode))
        row = json.loads(next(line for line in reversed(text.splitlines()) if line.startswith("{")))
        assert row["replacing"] == (case == "replace")
        assert row["turbo"] == (case == "turbo")
        assert 0 < row["prepare_ms"] <= row["first_ms"] <= row["total_ms"] <= row["end_to_end_ms"]
        assert 0 < row["preview_ms"] <= row["ready_ms"] <= row["end_to_end_ms"]
        assert row["open_ms"] <= row["ready_ms"]
        row.update(case=label, pair=pair, side=side, video=decode(output, "v"), audio=decode(output, "a"),
                   bytes=output.stat().st_size)
        assert row["frames"] == row["video"]["count"]
        assert sorted(p.name for p in output.parent.iterdir()) == ["result.mp4"]
        if case != "reference":
            assert len(row["samples"]) == 2
            if case != "cold":
                assert min(row["samples"]) > (18 if case in ("short", "full") else 1198) * 48000
            assert row["frames"] == (600 if case == "full" else 300), row["frames"]
            samples = row["frames"] * 1600
            assert row["audio"]["samples"] in (samples, ((samples + 1023) // 1024) * 1024), row["audio"]["samples"]
        if case != "cold":
            assert row["ready_tracks"] == len(row["samples"])
        if side == "before" or case in ("missing", "reference", "full", "short"):
            assert row["reused"] == 0
        assert row["export_cpu_ms"] > 0 and row["peak_mib"] >= row["ready_mib"] > 0
        output.replace(path)
        with (options.out / "raw.jsonl").open("a") as f:
            print(json.dumps(row), file=f)
        print("Trial", label, pair, side, f"total={row['total_ms']:.2f} cpu={row['export_cpu_ms']:.2f}",
              f"reused={row['reused']} ready={row['ready_tracks']} peak={row['peak_mib']:.1f}", flush=True)
        return row


def compare(rows, paths, out):
    x, y = rows["before"], rows["after"]
    if x["case"].removeprefix("aac-") != "cold":
        assert x["samples"] == y["samples"]
    for track in ("audio", "video"):
        assert x[track]["timing"] == y[track]["timing"], (x["case"], x["pair"], track)
    check = dict(case=x["case"], pair=x["pair"], video=x["video"] == y["video"], audio=x["audio"] == y["audio"], timing=True)
    if not check["audio"]:
        a, b = pcm(paths["before"]), pcm(paths["after"])
        assert len(a) == len(b)
        energy = math.fsum(s * s for s in a)
        error = math.fsum((i - j) ** 2 for i, j in zip(a, b))
        check.update(samples=len(a), peak=max(abs(i - j) for i, j in zip(a, b)),
                     signal_to_difference_db=10 * math.log10(energy / error) if error > 0 and energy > 0 else None)
    with (out / "checks.jsonl").open("a") as f:
        print(json.dumps(check), file=f)
    print("Parity", json.dumps(check), flush=True)
    for path in paths.values():
        path.unlink()
    return check


def measure(opts):
    opts.out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        details = dict(os=platform.system(), system=platform.platform(), architecture=platform.machine(),
                       threads=os.cpu_count(), height=opts.height, python=platform.python_version(),
                       ffmpeg=subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines()[0],
                       fixtures=make_media(work, opts), cases=opts.plan)
        (opts.out / "metadata.json").write_text(json.dumps(details, indent=2))
        print("Runner", json.dumps(details), flush=True)
        checks = []
        for index, (case, count) in enumerate(opts.plan):
            data = []
            for pair in range(0, count + 1):
                order = ("before", "after") if (pair + index) % 2 else ("after", "before")
                paths = {side: work / (side + ".mp4") for side in order}
                rows = {s: trial(work, case, pair, s, paths[s], opts) for s in order}
                checks.append(compare(rows, paths, opts.out))
                if pair:
                    data.extend(rows.values())
            summary = {}
            for key in TIMINGS:
                a, b = ([r[key] for r in data if r["side"] == s] for s in ("before", "after"))
                summary[key] = [statistics.median(a), statistics.median(b), sum(x > y for x, y in zip(a, b))]
            print("Medians", case, json.dumps(summary), flush=True)
            (opts.out / (case + ".json")).write_text(json.dumps(summary, indent=2))
        print("Checks including warmup", len(checks), "pairs",
              sum(r["video"] for r in checks), "video matches", sum(r["audio"] for r in checks), "audio matches")
        assert all(r["video"] for r in checks), "inspect decoded video differences"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("fixture", "bins", "out"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--cases", nargs="+", default=["aac-head:6", "aac-tail:6", "aac-short:4", "aac-full:4", "reference:4",
                    "aac-replace:4", "aac-turbo:4", "aac-missing:4", "aac-cold:4", "head:6", "tail:4"])
    parser.add_argument("--height", type=int, default=720)
    opts = parser.parse_args()
    opts.plan = [(entry.split(":")[0], int(entry.split(":")[1])) for entry in opts.cases]
    assert len(opts.plan) == len({name for name, _ in opts.plan})
    assert all(name.removeprefix("aac-") in CASES and name != "aac-reference" and count > 0 for name, count in opts.plan)
    measure(opts)
