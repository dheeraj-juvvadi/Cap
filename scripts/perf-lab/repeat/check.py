"""Recompute every comparison using only the included JSON lines. Python 3.9+."""
from collections import Counter
import hashlib
import json
from pathlib import Path
from statistics import median

root = Path(__file__).resolve().parent
def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()]
def compare(rows, metric):
    cols = [[x[metric] for x in rows if x["side"] == side] for side in ("before", "after")]
    left, right = map(median, cols)
    wins = sum(b < a for a, b in zip(*cols))
    return f"{left:.2f} → {right:.2f}, {100*(right/left-1):+.1f}%, {wins}/{len(cols[0])} lower"
assert __debug__, "Run the checker without -O so assertions are active"
manifest = json.loads((root / "sha256.json").read_text())
for name, sha in manifest.items():
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == sha, name
counts = {k: 6 for k in ("hour", "short", "fresh", "retimed")}
counts.update(reference=3, turbo=3, hourfresh=3)
comparisons = frames = samples = 0
for machine in ("m1-pro","macos-15","ubuntu-24.04","ubuntu-replication"):
    raw = read_jsonl(root / "runs" / (machine + ".jsonl"))
    assert Counter(x["case"] for x in raw) == {k:2*n for k,n in counts.items()}
    for case, n in counts.items():
        rows = [x for x in raw if x["case"] == case]
        for pair in range(1,n+1):
            items = [r for r in rows if r["pair"] == pair]
            assert [x["side"] for x in items] == (["before","after"] if pair%2 else ["after","before"])
            a,b = items
            assert a["audio"] == b["audio"] and a["video"] == b["video"], (machine,case,pair)
            assert a["audio"]["samples"] > 0 and a["video"]["count"] == a["frames"] == b["frames"] > 0
            assert a["height"] == b["height"] and a["fps"] == b["fps"]
            assert a["mode"] == b["mode"] == ("turbo" if case=="turbo" else "standard")
            for row in items:
                assert row["streaming"] == (case!="retimed" and (row["side"]=="after" or case in ("fresh","hourfresh")))
                assert row["bytes"] > 0 and 0 < row["prepare_ms"] <= row["first_ms"] <= row["total_ms"]
            frames += a["frames"]
            samples += a["audio"]["samples"]
            comparisons += 1
        print(machine,case)
        for metric in ("peak_mib","prepare_ms","first_ms","total_ms","cpu_ms"):
            print("   ",metric,compare(rows,metric))
print(f"{comparisons} matched pairs, {frames:,} decoded video frames and {samples:,} samples per channel on each side")
