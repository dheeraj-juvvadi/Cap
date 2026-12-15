"""Compare packet hashes and decode every frame in the retained first MP4 pair at each size."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys

def digest(lines):
    return hashlib.sha256(("\n".join(lines)+"\n").encode()).hexdigest()

def read(path, remove_sei=False, decode=False):
    bsf = ["-bsf:v","filter_units=remove_types=6"] if remove_sei else []
    output = (["-threads", "1", "-fps_mode", "passthrough", "-f", "framemd5"] if decode else
              ["-c", "copy", *bsf, "-f", "framehash", "-hash", "sha256"])
    result = subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-threads", "2", "-i", str(path),
        "-map", "0:v:0", "-map", "0:a:0", *output, "pipe:1"
    ], stdout=subprocess.PIPE, check=True, text=True)
    streams = [[],[]]
    for line in result.stdout.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        stream, dts, pts, duration, size, payload, *_ = [s.strip() for s in line.split(",")]
        streams[int(stream)].append((dts,pts,duration,size,payload))
    assert len(streams[0]) == 1850 and len(streams[1]) > 0
    return streams

if __name__ == "__main__":
    directory = Path(sys.argv[1])
    for base in ("1920x1080","3840x2160"):
        files = [directory/f"export-{base}-01-{v}.mp4" for v in ("before","after")]
        before, after = [read(path) for path in files]
        video_a,video_b = [read(path, remove_sei=True)[0] for path in files]
        left,right = [read(path, decode=True) for path in files]
        for codec, a, b in [
            ("h264",before[0],after[0]),("aac",before[1],after[1]),("h264_no_sei",video_a,video_b),
            ("decoded_video",left[0],right[0]),("decoded_audio",left[1],right[1])
        ]:
            if len(a) != len(b):
                raise RuntimeError(f"Packet count mismatch for {base} {codec}")
            different_data = [i for i,(x,y) in enumerate(zip(a,b)) if x[4] != y[4]]
            different_time = [i for i,(x,y) in enumerate(zip(a,b)) if x[:3] != y[:3]]
            print(json.dumps({
                "base":base, "pair":1, "stream":codec, "packets":len(a),
                "different_payloads":len(different_data), "different_times":len(different_time),
                "first_payload_differences":different_data[:12],
                "first_timing_differences":different_time[:12],
                "before_packet_digest":digest([",".join(r) for r in a]),
                "after_packet_digest":digest([",".join(r) for r in b])
            },separators=(",",":")),flush=True)
