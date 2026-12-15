"""Verify the complete trial set and recompute wall, CPU, memory, reuse and decoded-output comparisons."""
import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

TIMINGS = ("open_ms", "preview_ms", "ready_ms", "prepare_ms", "first_ms", "total_ms", "end_to_end_ms",
           "export_cpu_ms", "initial_to_ready_cpu_ms", "cpu_ms", "ready_mib", "peak_mib")
assert __debug__


def records(file):
    return [json.loads(line) for line in file.read_text().splitlines()]


def compare_folder(folder):
    description = json.loads((folder / "metadata.json").read_text())
    if any(name.startswith("aac-") for name, _ in description["cases"]):
        for seconds in (20, 1200):
            for stem, channels in (("audio-input", 1), ("system_audio", 2)):
                source = description["fixtures"][f"{seconds}/{stem}.m4a"]
                assert source["codec_name"] == "aac" and source["channels"] == channels
                assert source["sample_rate"] == "48000" and abs(source["duration"] - seconds) < 1
                recording = source["recording"]
                assert recording["fragment_count"] >= seconds // 3
                assert recording["finalized_bytes"] == source["bytes"]
                assert recording["sample_rate"] == 48000 and recording["seconds"] == seconds
                assert len(recording["fragmented_sha256"]) == len(source["sha256"]) == 64
    records_all = records(folder / "raw.jsonl")
    parity = records(folder / "checks.jsonl")
    expected = []
    for idx, (name, rounds) in enumerate(description["cases"]):
        for turn in range(0, rounds + 1):
            order = ("before", "after") if (turn + idx) % 2 else ("after", "before")
            expected.extend((name, turn, s) for s in order)
    assert [(r["case"], r["pair"], r["side"]) for r in records_all] == expected
    assert len(parity) * 2 == len(expected)
    for i, check in enumerate(parity):
        x, y = records_all[i * 2:i * 2 + 2]
        assert x["case"] == check["case"] == y["case"] and x["pair"] == check["pair"] == y["pair"]
        assert x["height"] == y["height"] == description["height"]
        for track in ("audio", "video"):
            assert x[track]["timing"] == y[track]["timing"]
            assert x[track]["samples"] == y[track]["samples"]
            assert x[track]["count"] == y[track]["count"]
            assert check[track] == (x[track] == y[track])
        assert check["timing"] and check["video"]
        if not check["audio"]:
            assert check["samples"] > 0 and math.isfinite(check["peak"])
            print("Different PCM after decoding", check)
        if x["case"].removeprefix("aac-") != "cold":
            assert x["samples"] == y["samples"]
        for trial in (x, y):
            case = trial["case"].removeprefix("aac-")
            assert trial["frames"] == trial["video"]["count"] > 0
            assert all(math.isfinite(trial[k]) and trial[k] > 0 for k in TIMINGS)
            assert trial["open_ms"] <= trial["ready_ms"]
            assert trial["preview_ms"] <= trial["ready_ms"]
            assert trial["prepare_ms"] <= trial["first_ms"] <= trial["total_ms"] <= trial["end_to_end_ms"]
            assert trial["end_to_end_ms"] + 0.001 >= trial["ready_ms"] + trial["total_ms"]
            assert math.isclose(trial["initial_to_ready_cpu_ms"] + trial["export_cpu_ms"], trial["cpu_ms"], abs_tol=0.001)
            assert trial["ready_mib"] <= trial["peak_mib"]
            assert trial["replacing"] == (case == "replace")
            assert trial["turbo"] == (case == "turbo")
            if case != "reference":
                assert trial["frames"] == (600 if case == "full" else 300)
                samples = trial["frames"] * 1600
                assert trial["audio"]["samples"] in (samples, ((samples + 1023) // 1024) * 1024)
                assert len(trial["samples"]) == 2
                if case != "cold":
                    assert min(trial["samples"]) > (18 if case in ("short", "full") else 1198) * 48000
            else:
                assert len(trial["samples"]) == 4
            if case != "cold":
                assert trial["ready_tracks"] == len(trial["samples"])
            assert 0 <= trial["reused"] <= len(trial["samples"])
            if trial["side"] == "before" or case in ("missing", "reference", "full", "short") or not trial["streaming"]:
                assert trial["reused"] == 0
            if trial["side"] == "after" and case in ("head", "tail", "turbo"):
                assert trial["reused"] == 2, (case, "missed warm reuse", trial["reused"])
    measurements = {}
    print(description["os"], description["architecture"], "measured pairs", len(parity)-len(description["cases"]),
          "matches including warm-up", len(parity), "video,", sum(p["audio"] for p in parity), "audio")
    for case, count in description["cases"]:
        rows = [r for r in records_all if r["case"] == case and r["pair"]]
        assert len(rows) == count * 2
        expected_metrics = json.loads((folder / (case + ".json")).read_text())
        summary = {}
        taken = [r["reused"] for r in rows if r["side"] == "after"]
        ready = [r["ready_tracks"] for r in rows if r["side"] == "after"]
        print(case, "pairs", count, "tracks available", ready, "reused", taken)
        for metric in TIMINGS:
            a, b = ([r[metric] for r in rows if r["side"] == side] for side in ("before", "after"))
            x, y = statistics.median(a), statistics.median(b)
            lower = sum(left > right for left, right in zip(a, b))
            assert [x, y, lower] == expected_metrics[metric], (case, metric)
            summary[metric] = dict(before=x, after=y, change_pct=100*(y/x - 1), lower=lower,
                                   paired_median=statistics.median(right-left for left, right in zip(a, b)))
            print(f"  {metric:24s} {x:10.3f} → {y:10.3f}, {(y/x-1)*100:+.1f}%, lower {lower}/{count}")
        measurements[case] = dict(rounds=count, reused=taken, ready=ready, measurements=summary)
    return measurements


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument("data", nargs="*", type=Path)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    manifest = here / "manifest.json"
    if manifest.is_file():
        for path, digest in json.loads(manifest.read_text()).items():
            assert hashlib.sha256((here / path).read_bytes()).hexdigest() == digest, path
    data = args.data or sorted(path.parent for path in (here / "runs").glob("*/metadata.json"))
    assert data, "Expected a result folder with metadata.json, raw.jsonl and checks.jsonl."
    computed = {folder.name: compare_folder(folder) for folder in data}
    if args.summary:
        args.summary.write_text(json.dumps(computed, indent=2) + "\n")


if __name__ == "__main__":
    main()
