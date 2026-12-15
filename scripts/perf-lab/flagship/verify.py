"""Check all published reports offline using the Python standard library."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parent
assert __debug__


def check(*args):
    subprocess.run([sys.executable, *args], cwd=root, check=True)


def records(path):
    return [json.loads(line) for line in (root / path).read_text().splitlines()]


manifest = json.loads((root / "checksums.json").read_text())
for file, expected in manifest.items():
    assert hashlib.sha256((root / file).read_bytes()).hexdigest() == expected, file
with tempfile.TemporaryDirectory() as tmp:
    before = Path(tmp) / "before.rs"
    check("bench/baseline.py", "bench/resident.rs", before)
    assert before.read_bytes() == (root / "bench/before.rs").read_bytes()
check("bench/check.py")
check("parity/check.py")
for codec in ("aac", "opus"):
    check("correctness/verify-adversarial.py", "correctness/runs/" + codec, "--desktop")
rows = records("threshold.jsonl")
assert len(rows) == 8
for i, counts in enumerate(((29, 29), (29, 31), (31, 29), (31, 31))):
    before, after = rows[i * 2:i * 2 + 2]
    assert before["side"] == "before" and after["side"] == "after"
    for field in ("mic_hash", "system_hash", "samples", "audio", "video", "mic_seconds", "system_seconds"):
        assert before[field] == after[field]
    assert (after["mic_seconds"], after["system_seconds"]) == counts
    assert before["reused"] == 0 and after["reused"] == sum(n >= 30 for n in counts)
    assert all(abs(x / 48000 - n) < .12 for x, n in zip(after["samples"], counts))
    assert after["video"]["count"] == 300
    assert after["audio"]["samples"] in (480000, 480256)
reference = records("diagnosis/samples.jsonl")
assert len(reference) == 18
for i in range(6):
    group = reference[3 * i:3 * i + 3]
    assert all(row["index"] == i for row in group)
    assert {row["arm"] for row in group} == {"before", "without", "after"}
    for key in ("audio", "video", "samples"):
        assert all(row[key] == group[0][key] for row in group)
print("All stored results and driver inputs passed the offline audit.")
