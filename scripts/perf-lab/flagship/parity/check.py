"""Check the integrity and expected outcomes of a source-parity capture."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import re
import sys


def read(name):
    return [json.loads(line) for line in (root / name).read_text().splitlines()]


if not __debug__:
    raise RuntimeError("Run this checker with Python assertions enabled")
root = Path(sys.argv[1]) if len(sys.argv) == 2 else Path(__file__).resolve().parent
if (root / "manifest.json").exists():
    for filename, expected in json.loads((root / "manifest.json").read_text()).items():
        actual = hashlib.sha256((root / filename).read_bytes()).hexdigest()
        assert actual == expected, filename
tracks = read("encoders.jsonl")
assert Counter(t["name"] for t in tracks) == Counter(["mono", "stereo", "soft", "big"])
assert all(t["codec"] in ("aac", "aac_at") for t in tracks)
checks = read("results.jsonl")
counts = Counter(t["group"] for t in checks)
assert counts == {"ogg": 8, "aac": 8, "other": 6, "damaged-ogg": 88, "damaged-m4a": 48}
assert len({(t["group"], t["name"]) for t in checks}) == len(checks)
for row in checks:
    assert row["bytes"] >= 0 and re.fullmatch("[a-f0-9]{64}", row["sha256"]), row
    positive = row["group"] in ("ogg", "aac")
    if positive:
        assert row["proof"] and row["packets"] > 0 and row["values"] > 0, row
    else:
        assert row["packets"] is None, row
        if row["group"] == "other":
            assert not row["proof"], row
    if row["result"] == "identical":
        assert isinstance(row["values"], int) and row["values"] >= 0, row
    else:
        assert row["result"] == "both rejected" and row["group"].startswith("damaged-"), row
        assert not row["proof"] and row["values"] is None, row
print(len(checks), "files", dict(Counter(row["result"] for row in checks)))
print(sum(row["values"] or 0 for row in checks), "f32 values compared")
print(sum(row["packets"] or 0 for row in checks), "packets compared on 16 intact inputs")
