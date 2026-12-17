"""Check forward cuts, muted recordings and missing music using the same three export drivers."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path


def ffmpeg(*args):
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-xerror", *args],
        check=True,
        stdout=subprocess.PIPE,
    ).stdout


def decode(path, stream):
    options = (
        ["-acodec", "pcm_f32le"] if stream == "a" else ["-fps_mode", "passthrough"]
    )
    data = ffmpeg("-i", path, "-map", f"0:{stream}:0", *options, "-f", "framemd5", "-")
    frames = sum(not line.startswith(b"#") for line in data.splitlines())
    assert frames > 0
    return {"frames": frames, "sha256": sha256(data).hexdigest()}


def sources(reference, project, repo):
    take = reference / "content/segments/segment-0"
    project.mkdir()
    ffmpeg(
        "-stream_loop",
        "-1",
        "-i",
        take / "display.mp4",
        "-t",
        "55",
        "-vf",
        "fps=15,scale=-2:180",
        "-pix_fmt",
        "yuv420p",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        project / "display.mp4",
    )
    for channels, name in enumerate(("audio-input.ogg", "system_audio.ogg"), 1):
        ffmpeg(
            "-stream_loop",
            "-1",
            "-i",
            take / name,
            "-t",
            "120.125",
            "-ar",
            "48000",
            "-ac",
            str(channels),
            "-c:a",
            "libopus",
            project / name,
        )
    shutil.copyfile(
        repo
        / "apps/desktop-gpui/assets/music/lofi-study-calm-peaceful-chill-hop-fassounds.mp3",
        project / "music.mp3",
    )
    track = {
        "display": {"path": "display.mp4", "fps": 15},
        "mic": {"path": "audio-input.ogg"},
        "system_audio": {"path": "system_audio.ogg"},
    }
    meta = {"platform": "MacOS", "pretty_name": "Forward cuts", "segments": [track]}
    (project / "recording-meta.json").write_text(json.dumps(meta))
    return json.loads((reference / "project-config.json").read_text())


def configure(case, project, config):
    start, end = (41.125, 47.875) if case in ("late", "enhanced") else (0.0, 15.0)
    if case in ("muted", "missing", "no-audio", "hold"):
        end = 3.875
    config["camera"]["hide"] = True
    config["clips"] = [
        {"index": 0, "offsets": {"camera": 0, "mic": -0.21, "system_audio": 0.125}}
    ]
    config["audio"].update(
        mute=case in ("muted", "no-audio"), improve=case == "enhanced"
    )
    config["timeline"] = {
        "segments": [
            {"recordingSegment": 0, "start": start, "end": end, "timescale": 1.0}
        ],
        "zoomSegments": [],
        "audioSegments": [
            {
                "path": "missing.mp3"
                if case in ("missing", "no-audio")
                else "music.mp3",
                "start": 0.25,
                "end": end - start,
                "trimStart": 1.75,
                "volumeDb": -14,
                "fadeIn": 0.5,
                "fadeOut": 0.75,
            }
        ],
    }
    if case == "hold":
        config["timeline"]["textSegments"] = [
            {"start": 1.0, "end": 2.0, "content": "Hold", "layout": "fullscreen"}
        ]
    (project / "project-config.json").write_text(json.dumps(config))


def run(case, root, binary, side):
    project = root / f"{side}.cap"
    shutil.copytree(root / "source.cap", project)
    path = root / f"{side}.mp4"
    env = dict(
        os.environ,
        CAP_GPUI_APP_DATA_DIR=str(root / side),
        BENCH_HEIGHT="180",
        BENCH_FPS="15",
    )
    trial = subprocess.run(
        [binary, "mp4", project, path],
        env=env,
        capture_output=True,
        timeout=240,
        check=False,
    )
    if trial.returncode:
        raise RuntimeError(trial.stderr[-1000:], trial.stdout[-600:])
    payload = json.loads(trial.stdout.splitlines()[-1])
    assert payload["streaming"] == (side != "before")
    video = decode(path, "v")
    assert video["frames"] == payload["frames"] == payload["reports"]
    if case == "no-audio":
        streams = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                path,
            ]
        )
        assert not streams.strip()
        audio = None
    else:
        audio = decode(path, "a")
    shutil.rmtree(project)
    path.unlink()
    return {"video": video, "audio": audio}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O.")
    parser = argparse.ArgumentParser()
    for arg in ("repo", "reference", "before", "original", "after", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        source = root / "source.cap"
        config = sources(args.reference, source, args.repo)
        results = {}
        for case in (
            "prefix",
            "late",
            "enhanced",
            "muted",
            "missing",
            "no-audio",
            "hold",
        ):
            configure(case, source, config)
            records = {
                side: run(case, root, getattr(args, side).resolve(), side)
                for side in ("before", "original", "after")
            }
            assert records["before"] == records["original"] == records["after"], (
                case,
                records,
            )
            print(case, records["after"], flush=True)
            results[case] = records
            args.output.write_text(json.dumps(results, indent=2) + "\n")
