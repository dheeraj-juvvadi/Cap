"""Validate the result files. When media is present, recompute the hashes from that media."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("Run without -O so checks are enabled")
root = (
    Path(sys.argv[1]).resolve()
    if len(sys.argv) > 1
    else Path(__file__).resolve().parent
)
expected = {
    f"{codec}-{suffix}"
    for codec in ("aac", "opus")
    for suffix in (
        "new-plain",
        "new-music",
        "replace-plain",
        "replace-music",
        "replace-music-short",
        "replace-music-no-editor",
    )
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_media(directory, item):
    stem = directory / (item["label"] + "-" + item["tag"])
    for stream, key in (("a", "audio"), ("v", "video")):
        extra = (
            ["-acodec", "pcm_f32le"] if stream == "a" else ["-fps_mode", "passthrough"]
        )
        raw = subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-i",
                stem.with_suffix(".mp4"),
                "-map",
                f"0:{stream}:0",
                *extra,
                "-f",
                "framemd5",
                "-",
            ]
        )
        lines = [s for s in raw.splitlines() if not s.startswith(b"#")]
        assert item[key] == {
            "digest": digest(raw),
            "timing": digest(b"\n".join(s.rsplit(b",", 1)[0] for s in lines)),
            "count": len(lines),
            "samples": sum(int(s.split(b",")[3]) for s in lines),
        }, (stem, key)
    if "trace" in item:
        pcm = stem.with_suffix(".f32").read_bytes()
        assert len(pcm) == 960000 * 4
        assert digest(pcm) == item["trace"]["preencode_f32_sha256"]
        assert (
            digest(stem.with_suffix(".codec").read_bytes())
            == item["trace"]["frame_bytes_and_pts_sha256"]
        )


for report, folder in (("results.json", "samples"), ("trace-results.json", "traced")):
    samples = json.loads((root / report).read_text())
    rows = {r["combined"]["label"]: r for r in samples}
    assert len(samples) == len(expected) and set(rows) == expected
    for label, result in rows.items():
        a, b = result["baseline"], result["combined"]
        assert a["label"] == b["label"] == label
        assert a["tag"] == "baseline" and b["tag"] == "combined"
        assert a["video"] == b["video"] and a["video"]["count"] == 300
        assert a["audio"]["timing"] == b["audio"]["timing"]
        assert a["audio"]["samples"] == b["audio"]["samples"] == 480000
        assert a["replacing"] == b["replacing"] == ("-replace-" in label)
        assert a["streaming"] == label.endswith("new-plain")
        assert b["streaming"]
        assert a["reused"] == 0
        assert b["reused"] == (0 if label.endswith(("-short", "-no-editor")) else 2)
        if folder == "traced":
            assert result["trace_equal"] and a["trace"] == b["trace"], label
            assert (
                a["trace"]["frames"] > 0 and a["trace"]["samples_per_channel"] >= 480000
            )
        if (root / folder).is_dir():
            for item in [a, b]:
                verify_media(root / folder, item)
    for codec in ("aac", "opus"):
        with_music = rows[codec + "-replace-music"]["combined"]
        without_music = rows[codec + "-replace-plain"]["combined"]
        control = rows[codec + "-replace-music-no-editor"]["combined"]
        assert with_music["audio"]["digest"] != without_music["audio"]["digest"]
        if folder == "traced":
            assert with_music["trace"] == control["trace"]
            assert with_music["trace"] != without_music["trace"]
        print(
            codec,
            "decoded audio equal with reuse on vs off in the same binary:",
            with_music["audio"] == control["audio"],
        )
    print(report, "passed", len(rows), "pairs with matching video and timestamps.")
    print(
        "Identical decoded audio across binaries:",
        sum(r["pcm_equal"] for r in samples),
        "of",
        len(rows),
        "Largest absolute decoded difference:",
        max(r["max_abs"] for r in samples),
    )
