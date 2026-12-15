"""Generate and compare audio inputs in a new temporary directory. Do not change the reference project."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("--fixture", type=Path, required=True)
parser.add_argument("--driver", type=Path, required=True)
parser.add_argument("--out", type=Path, required=True)
args = parser.parse_args()
binary = args.driver.resolve()
fixture = args.fixture.resolve() / "content/segments"
output = args.out.resolve()
output.mkdir(exist_ok=False, parents=True)


def invoke(*cmd):
    env = os.environ.copy()
    if cmd[0] == binary:
        native = Path("target/native-deps").resolve()
        env["DYLD_LIBRARY_PATH"] = f"{native}/lib:{native}/onnxruntime/lib"
    with (output / "stderr.txt").open("ab") as log:
        result = subprocess.run(cmd, check=True, timeout=75, env=env,
                                stderr=log, stdout=subprocess.PIPE, text=True)
    return result.stdout


def media(*cmd):
    invoke("ffmpeg", "-loglevel", "error", "-nostdin", "-n", *cmd)


def probe(mode, directory):
    cases = sorted(directory.iterdir())
    completed = 0
    for i in range(0, len(cases), 12):
        batch = cases[i:i + 12]
        checks = list(map(json.loads, invoke(binary, mode, *batch).splitlines()))
        assert len(checks) == len(batch)
        with (output / "results.jsonl").open("a") as result:
            for check, name in zip(checks, batch, strict=True):
                assert check["name"] == name.name
                check["sha256"] = hashlib.sha256(name.read_bytes()).hexdigest()
                check["bytes"] = name.stat().st_size
                check["group"] = directory.name
                if directory.name == "other":
                    assert not check["proof"]
                print(json.dumps(check, sort_keys=True), file=result)
                completed += 1
    print(directory.name, completed, flush=True)


def vary(original, directory, offsets):
    data = original.read_bytes()
    for i in offsets:
        damaged = bytearray(data)
        damaged[i] ^= 128
        (directory / f"{original.stem}-flip-{i}{original.suffix}").write_bytes(damaged)
        (directory / f"{original.stem}-cut-{i}{original.suffix}").write_bytes(data[:i])


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    ogg = root / "ogg"
    aac = root / "aac"
    others = root / "other"
    corrupt = root / "damaged-ogg"
    broken = root / "damaged-m4a"
    for folder in (ogg, others, corrupt, broken):
        folder.mkdir()
    for source in sorted(fixture.glob("segment-*/*.ogg")):
        target = ogg / f"{source.parent.name}-{source.name}"
        raw = source.read_bytes()
        target.write_bytes(raw)
        n = len(raw)
        vary(target, corrupt, [0, 1, 20, 56, 95, 248, 1024, n // 2, n - 48, n - 1])
        (corrupt / f"{target.stem}-trailer.ogg").write_bytes(raw + bytes([9, 12, 33, 64]) * 100)
        (corrupt / f"{target.stem}-chain.ogg").write_bytes(raw * 2)
    assert len(list(ogg.iterdir())) == 4
    for signal, codec in [("silence", "libopus"), ("tone", "libopus"),
                          ("tone", "vorbis"), ("silence", "flac"), ("tone", "alac")]:
        for channels in (1, 2):
            if codec == "vorbis" and channels == 1:
                continue
            folder = ogg if codec == "libopus" else others
            suffix = ".m4a" if codec == "alac" else ".ogg"
            inp = "sine=f=1324:r=44100" if signal == "tone" else "anullsrc=r=48000"
            media("-f", "lavfi", "-i", inp, "-ac", str(channels), "-t", "3.225", "-c:a",
                  codec, "-strict", "experimental", folder / f"{signal}-{codec}-{channels}{suffix}")
    (output / "encoders.jsonl").write_text(invoke(binary, "make-aac", aac))
    media("-i", aac / "mono-final.m4a", "-map", "0:a:0", "-map", "0:a:0",
          "-c", "copy", "-f", "mp4", others / "two-audio-tracks.m4a")
    for source in (aac / "mono.m4a", aac / "mono-final.m4a",
                   aac / "soft.m4a", aac / "soft-final.m4a"):
        n = source.stat().st_size
        vary(source, broken, [0, 7, 128, 4096, n // 2, n - 3])
    probe("packets", ogg)
    probe("packets", aac)
    probe("parity", others)
    probe("parity", corrupt)
    probe("parity", broken)
