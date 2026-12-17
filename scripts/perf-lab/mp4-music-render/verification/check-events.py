"""Exercise clicks, keys, offsets and legacy timing repairs against the old audio path."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

if not __debug__:
    raise RuntimeError("Run without -O.")
parser = argparse.ArgumentParser()
for key in ("repo", "reference", "before", "original", "after", "output"):
    parser.add_argument("--" + key, type=Path, required=True)
args = parser.parse_args()
native = args.repo.resolve() / "target/native-deps"
music = (
    args.repo.resolve()
    / "apps/desktop-gpui/assets/music/lofi-study-calm-peaceful-chill-hop-fassounds.mp3"
)
cases = ("base", "clicks", "keys", "both", "legacy", "offsets", "hold", "retimed")
results = {}
for case in cases:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        project = root / "reference.cap"
        shutil.copytree(args.reference, project)
        shutil.copyfile(music, project / "music.mp3")
        meta = json.loads((project / "recording-meta.json").read_text())
        config = json.loads((project / "project-config.json").read_text())
        timeline = config["timeline"]
        timeline["audioSegments"] = [
            {
                "path": "music.mp3",
                "start": 0.25,
                "end": 7.75,
                "trimStart": 0.5,
                "volumeDb": -18,
                "fadeIn": 0.5,
                "fadeOut": 1.0,
            },
            {
                "path": "music.mp3",
                "start": 20.2,
                "end": 30.5,
                "trimStart": 8.5,
                "volumeDb": -21,
                "fadeIn": 0.5,
                "fadeOut": 0.5,
            },
        ]
        config["audio"].update(improve=False, mute=False)
        config["cursor"].update(clickSounds=case not in ("base", "keys"), hide=False)
        config["keyboard"] = {
            "settings": {
                "enabled": True,
                "keySounds": case not in ("base", "clicks"),
                "showTyping": True,
            }
        }
        timeline["keyboardSegments"] = [
            {"id": "captured", "start": 0.0, "end": 30.0, "displayText": "K"}
        ]
        for index, segment in enumerate(meta["segments"]):
            path = f"keys-{index}.json"
            segment["keyboard"] = path
            presses = [
                {"key": "K", "keyCode": "KeyK", "timeMs": t, "down": down}
                for t, down in [
                    (1400.0, True),
                    (1540.0, False),
                    (5220.5, True),
                    (5410.0, False),
                ]
            ]
            (project / path).write_text(json.dumps({"presses": presses}))
        if case == "legacy":
            log = (
                "segment{index=0}:mic-out: Dropping overlapping audio frame frame_count=1 overlap_ms=100\n"
                "segment{index=1}:system-audio-out: Dropping overlapping audio frame frame_count=1 overlap_ms=50\n"
            )
            (project / "recording-logs.log").write_text(log * 3)
        if case == "offsets":
            config["clips"] = [
                {
                    "index": 0,
                    "offsets": {"mic": -0.21, "system_audio": 0.15, "camera": 0.0},
                },
                {
                    "index": 1,
                    "offsets": {"mic": 0.18, "system_audio": -0.12, "camera": 0.0},
                },
            ]
        if case == "hold":
            timeline["textSegments"] = [
                {"start": 5.0, "end": 7.0, "layout": "fullscreen", "content": "Pause"}
            ]
        if case == "retimed":
            timeline["segments"][0]["timescale"] = 1.25
        (project / "project-config.json").write_text(json.dumps(config))
        (project / "recording-meta.json").write_text(json.dumps(meta))
        results[case] = {}
        for build in ("before", "original", "after"):
            output = root / f"{build}.wav"
            env = dict(
                os.environ,
                DYLD_LIBRARY_PATH=f"{native}/lib:{native}/onnxruntime/lib",
                ORT_DYLIB_PATH=os.environ.get(
                    "ORT_DYLIB_PATH",
                    str(native / "onnxruntime/lib/libonnxruntime.dylib"),
                ),
                CAP_GPUI_APP_DATA_DIR=str(root / build),
            )
            proc = subprocess.run(
                [getattr(args, build).resolve(), "wav", project, output],
                capture_output=True,
                check=False,
                env=env,
                timeout=120,
            )
            if proc.returncode:
                raise RuntimeError(proc.stderr[-600:], proc.stdout[-600:])
            with wave.open(str(output), "rb") as f:
                assert (
                    f.getframerate() == 48000
                    and f.getnchannels() == f.getsampwidth() == 2
                )
                results[case][build] = {
                    "frames": f.getnframes(),
                    "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                }
        entry = results[case]
        assert entry["before"] == entry["original"] == entry["after"], case
        print(case, entry["before"], flush=True)
# A disabled or ignored option cannot quietly pass a comparison.
assert len({row["before"]["sha256"] for row in results.values()}) == len(cases)
args.output.write_text(json.dumps(results, indent=2) + "\n")
