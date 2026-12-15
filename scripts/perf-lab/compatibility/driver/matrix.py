"""Functional check for the interaction between repeat, music and editor PCM reuse.
Uses the published driver and public sample media. No wall-clock measurements are compared.
"""

import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import media as bench

if not __debug__:
    raise RuntimeError("Run without -O so checks are enabled")
lab = Path(os.environ["WORK"]).resolve()
fixture = Path(os.environ["FIXTURE"]).resolve()
trace = False
os.chdir(lab / "combined")
case_root = lab / "test-data"
case_root.mkdir(exist_ok=True)
trial_dir = lab / "samples"
trial_dir.mkdir(exist_ok=True)
# Shorten only the looped long source for a debug functional test. Keep the cut length
# and the public source media, and leave one second after the end of the cut.
if not (case_root / "manifest.json").exists():
    opts = SimpleNamespace(
        fixture=fixture, bins=lab / "bin", plan=[("aac-tail", 1), ("tail", 1)]
    )
    data = bench.make_media(case_root, opts)
    (case_root / "manifest.json").write_text(json.dumps(data, indent=2))


def make(path, fmt, repeat, music, short):
    length = 20 if short else 60
    ext = {"aac": "m4a", "opus": "ogg"}[fmt]
    shutil.copytree(case_root / f"{ext}-{length}", path)
    meta = {
        "platform": "MacOS",
        "pretty_name": "Compatibility",
        "status": {"status": "Complete"},
        "segments": [
            {
                "display": {"path": "display.mp4", "fps": 30, "start_time": 0.0},
                "mic": {"path": "audio-input." + ext, "start_time": 0.0},
                "system_audio": {"path": "system_audio." + ext, "start_time": 0.0},
            }
        ],
    }
    (path / "recording-meta.json").write_text(json.dumps(meta))
    cfg = json.loads((fixture / "project-config.json").read_text())
    cfg["timeline"] = {
        "segments": [
            {
                "recordingSegment": 0,
                "timescale": 1,
                "start": length - 11,
                "end": length - 1,
            }
        ],
        "zoomSegments": [],
    }
    cfg["audio"].update(improve=False, mute=False)
    cfg["camera"]["hide"] = True
    cfg["clips"] = []
    if music:
        shutil.copy2(
            "apps/desktop-gpui/assets/music/lofi-study-calm-peaceful-chill-hop-fassounds.mp3",
            path / "music.mp3",
        )
        cfg["timeline"]["audioSegments"] = [
            {
                "path": "music.mp3",
                "start": 0.25,
                "end": 9.75,
                "trimStart": 0.5,
                "volumeDb": -18,
                "fadeIn": 0.5,
                "fadeOut": 0.5,
            }
        ]
    (path / "project-config.json").write_text(json.dumps(cfg))
    (path / ".disposable-benchmark").touch()
    (path / "output").mkdir()
    if repeat:
        shutil.copy2(case_root / "excerpt.mp4", path / "output/result.mp4")


def run(tag, fmt, repeat, music, short, missing):
    label = (
        f"{fmt}-"
        + ("replace" if repeat else "new")
        + ("-music" if music else "-plain")
        + ("-short" if short else "")
        + ("-no-editor" if missing else "")
    )
    target = trial_dir / f"{label}-{tag}"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "example.cap"
        make(path, fmt, repeat, music, short)
        env = dict(
            bench.binary_env(),
            CAP_GPUI_APP_DATA_DIR=str(Path(tmp) / "profile"),
            CAP_GPUI_MUTE_AUDIO="1",
            BENCH_CASE="missing" if missing else "tail",
            BENCH_TURBO="0",
            BENCH_HEIGHT="720",
        )
        binary = lab / "bin" / tag
        if trace:
            binary = lab / "bin" / ("trace-" + tag)
            for key, extension in [
                ("AUDIO_F32", ".f32"),
                ("CODEC_INPUT", ".codec"),
                ("FPCR", ".fpcr"),
            ]:
                file = target.with_suffix(extension)
                if file.exists():
                    raise FileExistsError(file)
                env["CAP_DUMP_" + key] = str(file)
        with target.with_suffix(".log").open("wb") as f:
            subprocess.run(
                [binary, path],
                stdout=f,
                stderr=subprocess.STDOUT,
                env=env,
                timeout=150,
                check=True,
            )
        log = target.with_suffix(".log").read_text(errors="replace")
        row = json.loads(
            next(s for s in reversed(log.splitlines()) if s.startswith("{"))
        )
        out = path / "output/result.mp4"
        assert sorted(i.name for i in out.parent.iterdir()) == ["result.mp4"]
        assert row["replacing"] == repeat and row["ready_tracks"] == 2
        assert row["reused"] == (
            2 if tag == "combined" and not (short or missing) else 0
        ), row
        assert row["streaming"] == (tag == "combined" or not (repeat or music)), row
        video = bench.decode(out, "v")
        audio = bench.decode(out, "a")
        assert video["count"] == row["frames"] == 300 and audio["samples"] == 480000, (
            video,
            audio,
        )
        shutil.copyfile(out, target.with_suffix(".mp4"))
        return {
            "label": label,
            "tag": tag,
            "video": video,
            "audio": audio,
            "reused": row["reused"],
            "streaming": row["streaming"],
            "replacing": row["replacing"],
        }, bench.pcm(out)


def compare_case(*args):
    base, pcm0 = run("baseline", *args)
    merged, pcm1 = run("combined", *args)
    assert base["video"] == merged["video"]
    assert base["audio"]["timing"] == merged["audio"]["timing"]
    assert len(pcm0) == len(pcm1) == 960000
    assert all(map(math.isfinite, pcm1))
    diff = max(abs(a - b) for a, b in zip(pcm0, pcm1))
    stats = {
        "baseline": base,
        "combined": merged,
        "pcm_equal": pcm0 == pcm1,
        "max_abs": diff,
    }
    if diff:
        stats["signal_to_difference_db"] = 10 * math.log10(
            math.fsum(s * s for s in pcm0)
            / math.fsum((a - b) ** 2 for a, b in zip(pcm0, pcm1))
        )
    print(
        merged["label"],
        "reused",
        merged["reused"],
        "video and timestamps matched, max audio difference",
        diff,
        flush=True,
    )
    return stats


def main():
    rows = []
    for fmt in ("aac", "opus"):
        for flags in (
            (True, True, False, False),
            (True, False, False, False),
            (False, True, False, False),
            (False, False, False, False),
            (True, True, True, False),
            (True, True, False, True),
        ):
            rows.append(compare_case(fmt, *flags))
            (lab / "results.json").write_text(json.dumps(rows, indent=2) + "\n")
    assert len(rows) == 12
    print("Matched", len(rows), "pairs. Exact PCM", sum(r["pcm_equal"] for r in rows))


if __name__ == "__main__":
    main()
