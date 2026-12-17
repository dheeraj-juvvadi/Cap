"""Add optional trace points to a disposable arm64 macOS benchmark checkout."""

import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
ref = sys.argv[sys.argv.index("--ref") + 1] if "--ref" in sys.argv else "HEAD"
codec = Path("crates/enc-ffmpeg/src/audio/base.rs")
mp4 = Path("crates/export/src/mp4.rs")
driver = Path("crates/export/examples/music-export.rs")


def patch(source, marker, insert, number):
    assert source.count(marker) == number, (marker, source.count(marker))
    return source.replace(marker, marker + insert)


def clean(path):
    assert path.read_bytes() == subprocess.check_output(
        ["git", "show", ref + ":" + path.as_posix()]
    ), path


for p in (codec, mp4):
    clean(p)
assert not driver.exists()
main = (here / "music-export.rs").read_text()
audio = (
    patch(
        codec.read_text(),
        "self.track_input_end(&frame);",
        " trace_codec_input(&frame);",
        2,
    )
    + (here / "codec-trace.rs").read_text()
)
pipeline = patch(
    mp4.read_text(),
    "let mut last_timeline_frame: Option<u32> = None;",
    r"""
                let mut dump=std::fs::File::create(std::env::var_os("CAP_DUMP_AUDIO_F32").unwrap()).unwrap();
                use std::io::Write;
                let mut capture=|frame: &ffmpeg::frame::Audio| {
                    dump.write_all(&frame.data(0)[..frame.samples()*8]).unwrap();
                };""",
    1,
)
pipeline = pipeline.replace(
    "frame.set_pts(Some(pts));", "frame.set_pts(Some(pts)); capture(&frame);", 1
)
pipeline = patch(
    pipeline, "frame.set_pts(Some(pts + offset as i64));", " capture(&frame);", 2
)
assert pipeline.count("capture(&frame)") == 3
if "--check" not in sys.argv:
    codec.write_text(audio)
    mp4.write_text(pipeline)
    driver.write_text(main)
