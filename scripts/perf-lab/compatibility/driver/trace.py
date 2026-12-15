"""Compare audio at both sides of the Apple encoder with the same temporary probe on each side."""

import hashlib
import json
import os
import shutil
import struct
import subprocess as sp
from pathlib import Path

import matrix as m

lab = m.lab
source = (Path(__file__).with_name("codec-trace.rs")).read_text()


def tool(tag):
    root = lab / tag
    codec = root / "crates/enc-ffmpeg/src/audio/base.rs"
    export = root / "crates/export/src/mp4.rs"
    c0 = codec.read_text()
    c = c0.replace(
        "self.track_input_end(&frame);",
        "self.track_input_end(&frame); trace_codec_input(&frame);",
    )
    assert c.count("trace_codec_input") == 2
    e0 = export.read_text()
    marker = "let mut last_timeline_frame: Option<u32> = None;"
    e = e0.replace(
        marker,
        marker
        + """
                let mut dump=std::fs::File::create(std::env::var_os("CAP_DUMP_AUDIO_F32").unwrap()).unwrap();
                use std::io::Write;
                let mut capture=|frame: &ffmpeg::frame::Audio| {
                    dump.write_all(&frame.data(0)[..frame.samples()*8]).unwrap();
                };""",
    )
    for label, count in [("pts", 1), ("pts + offset as i64", 2)]:
        marker = "frame.set_pts(Some(" + label + "));"
        e = e.replace(marker, marker + " capture(&frame);", count)
    assert e.count("capture(&frame)") == 3
    try:
        codec.write_text(c + source)
        export.write_text(e)
        env = dict(
            os.environ,
            CARGO_PROFILE_DEV_DEBUG="0",
            CARGO_INCREMENTAL="0",
            CARGO_BUILD_JOBS="4",
        )
        sp.run(
            [
                "cargo",
                "build",
                "--locked",
                "-p",
                "cap-export",
                "--example",
                "resident-pair",
                "--features",
                "cap-editor/test-hooks,cap-export/test-hooks",
            ],
            cwd=root,
            env=env,
            check=True,
        )
        shutil.copy2(
            root / "target/debug/examples/resident-pair", lab / "bin" / f"trace-{tag}"
        )
    finally:
        codec.write_text(c0)
        export.write_text(e0)


if __name__ == "__main__":
    for tag in ["baseline", "combined"]:
        if not (lab / "bin" / f"trace-{tag}").exists():
            tool(tag)
    m.trace = True
    m.trial_dir = lab / "traced"
    m.trial_dir.mkdir()

    def read(name, tag):
        f = m.trial_dir / (name + "-" + tag)
        pcm = f.with_suffix(".f32").read_bytes()
        raw = f.with_suffix(".codec").read_bytes()
        assert len(pcm) == 960000 * 4, (name, tag, len(pcm))
        off = 0
        n = 0
        frames = 0
        while off < len(raw):
            _pts, length, planes, plane_bytes = struct.unpack_from("<qQQQ", raw, off)
            off += 32 + planes * plane_bytes
            n += length
            frames += 1
        assert off == len(raw) and 480000 <= n <= 481024, (n, len(raw), off)
        return {
            "preencode_f32_sha256": hashlib.sha256(pcm).hexdigest(),
            "frame_bytes_and_pts_sha256": hashlib.sha256(raw).hexdigest(),
            "frames": frames,
            "samples_per_channel": n,
        }

    checked = []
    for fmt in ["aac", "opus"]:
        for args in (
            (True, True, False, False),
            (True, False, False, False),
            (False, True, False, False),
            (False, False, False, False),
            (True, True, True, False),
            (True, True, False, True),
        ):
            r = m.compare_case(fmt, *args)
            for tag in ["baseline", "combined"]:
                r[tag]["trace"] = read(r[tag]["label"], tag)
            r["trace_equal"] = r["baseline"]["trace"] == r["combined"]["trace"]
            print("Encoder input match", r["trace_equal"], flush=True)
            checked.append(r)
            (lab / "trace-results.json").write_text(
                json.dumps(checked, indent=2) + "\n"
            )
    assert len(checked) == 12
    print(
        "Trace pairs matched",
        sum(r["trace_equal"] for r in checked),
        "of",
        len(checked),
    )
