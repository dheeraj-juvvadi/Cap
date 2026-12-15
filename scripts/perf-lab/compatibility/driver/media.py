"""Generate public fixture loops and hash decoded frames."""

import array
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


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
        env.update(
            DYLD_LIBRARY_PATH=f"{lib}/lib:{lib}/onnxruntime/lib",
            ORT_DYLIB_PATH=str(lib / "onnxruntime/lib/libonnxruntime.dylib"),
        )
    elif sys.platform == "linux":
        env.update(
            LD_LIBRARY_PATH=f"{lib}/lib:{Path('target/debug').resolve()}",
            ORT_DYLIB_PATH=str(lib / "onnxruntime/lib/libonnxruntime.so"),
        )
    return env


def make_media(folder, options):
    seed = folder / "excerpt.mp4"
    segment = options.fixture / "content/segments/segment-0"
    source_types = set()
    for label, _ in options.plan:
        if label != "reference":
            source_types.add("m4a" if label.startswith("aac-") else "ogg")
    ff(
        "-i",
        segment / "display.mp4",
        "-an",
        "-t",
        "15",
        "-vf",
        "scale=-2:720,fps=30",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-g",
        "60",
        "-bf",
        "0",
        "-pix_fmt",
        "yuv420p",
        seed,
    )
    media = {}
    stems = (("audio-input", 1), ("system_audio", 2))
    if "m4a" in source_types:
        writer = (
            options.bins / ("record-aac.exe" if os.name == "nt" else "record-aac")
        ).resolve()
        for stem, channels in stems:
            ff(
                "-i",
                segment / (stem + ".ogg"),
                "-map",
                "0:a:0",
                "-ar",
                "48000",
                "-ac",
                str(channels),
                "-f",
                "f32le",
                folder / (stem + ".pcm"),
            )
    for seconds in (20, 60):
        display = folder / f"display-{seconds}.mp4"
        ff("-stream_loop", "-1", "-i", seed, "-t", str(seconds), "-c", "copy", display)
        duration = float(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "csv=p=0",
                    display,
                ]
            )
        )
        assert abs(duration - seconds) < 0.1
        media[display.name] = {
            "duration": duration,
            "bytes": display.stat().st_size,
            "sha256": sha(display),
        }
        for source in sorted(source_types):
            root = folder / f"{source}-{seconds}"
            root.mkdir()
            shutil.copy2(display, root / "display.mp4")
            for stem, channels in stems:
                path = root / f"{stem}.{source}"
                recording = {}
                if source == "m4a":
                    fragment = folder / f"fragments-{seconds}-{stem}.m4a"
                    result = subprocess.check_output(
                        [
                            writer,
                            fragment,
                            str(seconds),
                            str(channels),
                            folder / (stem + ".pcm"),
                            path,
                        ],
                        env=binary_env(),
                        timeout=300,
                        text=True,
                    )
                    recording = json.loads(
                        next(
                            line for line in result.splitlines() if line.startswith("{")
                        )
                    )
                    assert (
                        recording["channels"] == channels
                        and recording["seconds"] == seconds
                    )
                    assert recording["finalized_bytes"] == path.stat().st_size
                    assert recording["fragmented_bytes"] == fragment.stat().st_size
                    recording["fragment_count"] = fragments(fragment)
                    recording["fragmented_sha256"] = sha(fragment)
                    assert recording["fragment_count"] >= seconds // 3
                    assert fragments(path) == 0, (
                        "Expected Cap's finalized MP4 audio container"
                    )
                    fragment.unlink()
                else:
                    ff(
                        "-stream_loop",
                        "-1",
                        "-i",
                        segment / path.name,
                        "-t",
                        str(seconds),
                        "-c",
                        "copy",
                        path,
                    )
                probed = json.loads(
                    subprocess.check_output(
                        [
                            "ffprobe",
                            "-v",
                            "error",
                            "-show_entries",
                            "format=duration:stream=codec_name,channels,sample_rate",
                            "-of",
                            "json",
                            path,
                        ]
                    )
                )
                length = float(probed["format"]["duration"])
                (stream,) = probed["streams"]
                assert abs(length - seconds) < 1, (path.name, length)
                assert (
                    stream["channels"] == channels and stream["sample_rate"] == "48000"
                )
                assert stream["codec_name"] == ("aac" if source == "m4a" else "opus")
                media[f"{seconds}/{path.name}"] = dict(
                    duration=length,
                    bytes=path.stat().st_size,
                    sha256=sha(path),
                    recording=recording,
                    **stream,
                )
    return media


def decode(path, kind):
    options = ["-acodec", "pcm_f32le"] if kind == "a" else ["-fps_mode", "passthrough"]
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-xerror",
            "-i",
            path,
            "-map",
            "0:" + kind + ":0",
            *options,
            "-f",
            "framemd5",
            "-",
        ]
    )
    lines = [line for line in raw.splitlines() if not line.startswith(b"#")]
    assert lines
    return {
        "count": len(lines),
        "samples": sum(int(line.split(b",")[3]) for line in lines),
        "digest": hashlib.sha256(raw).hexdigest(),
        "timing": hashlib.sha256(
            b"\n".join(line.rsplit(b",", 1)[0] for line in lines)
        ).hexdigest(),
    }


def pcm(path):
    samples = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-xerror",
            "-i",
            path,
            "-map",
            "0:a:0",
            "-f",
            "f32le",
            "-",
        ]
    )
    return array.array("f", samples)
