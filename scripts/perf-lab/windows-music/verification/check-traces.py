import hashlib
import json
import struct
import sys
from pathlib import Path

root = Path(sys.argv[1])
rows = []
for p in sorted(root.glob("*-before.mp4.f32")):
    prefix = p.name[: -len("-before.mp4.f32")]
    row = {"case": prefix}
    for kind in ("f32", "codec", "fpcr"):
        values = [
            (root / (prefix + "-" + s + ".mp4." + kind)).read_bytes()
            for s in ("before", "after")
        ]
        assert values[0] == values[1] and values[0], (prefix, kind)
        data = values[0]
        row[kind] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
        if kind == "f32":
            row["stereo_sample_frames"] = len(data) // 8
        if kind == "codec":
            n = count = 0
            while n < len(data):
                pts, frames, planes, size = struct.unpack_from("<qQQQ", data, n)
                assert frames > 0 and planes in (1, 2) and size > 0
                n += 32 + planes * size
                count += 1
            assert n == len(data)
            row["encoder_frames"] = count
        if kind == "fpcr":
            assert len(data.splitlines()) == row["encoder_frames"]
    rows.append(row)
    print(
        prefix,
        "identical",
        row["stereo_sample_frames"],
        "stereo pairs and",
        count,
        "AAC inputs incl. timestamp and layout",
    )
assert rows
(root / "trace.json").write_text(json.dumps(rows, indent=2) + "\n")
