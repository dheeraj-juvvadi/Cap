"""Verify a raw three-build comparison and recompute all reported medians."""

import csv
import json
import re
import sys
from collections import defaultdict
from hashlib import sha256
from itertools import permutations
from math import isclose, isfinite
from pathlib import Path
from statistics import median

if not __debug__:
    raise RuntimeError("Please run without -O so verification is enabled.")

HERE = Path(__file__).resolve().parent
BASE = "1ffb28ab4b0121ad0495eab91bd667daaf1bb176"
REVIEWED = "6e3e8bdadb5fc187fb988638eaf033fb2ccd7ce0"
VOICE = "08dbdb62400d61e51ef3bc1cb6112306c5cf253821f5f295e2b0b698d35e70f2"
FINAL = "4644f969f590937b741f189b4638f98f918effd4"
BUILDS = ["before", "original", "after"]
ORDERS = list(permutations(BUILDS))


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def audit(folder, candidate=None):
    meta = json.loads((folder / "metadata.json").read_text())
    assert meta["main"] == BASE and meta["original"] == REVIEWED
    if candidate:
        assert meta["candidate"] == candidate
        assert meta["voice_sha256"] == VOICE
    offset = int(meta.get("offset") or 0)
    groups = defaultdict(lambda: defaultdict(list))
    for row in lines(folder / "raw.jsonl"):
        key = row["fixture"] + "-" + row["mode"]
        groups[key][row["pair"]].append(row)
    summaries = lines(folder / "summary.jsonl")
    assert len(groups) == len(summaries) and summaries
    assert {row["case"] for row in summaries} == set(groups)
    results = {}
    for summary in summaries:
        case, count = summary["case"], summary["pairs"]
        blocks = groups[case]
        assert summary["builds"] == BUILDS
        assert count >= 1 and set(blocks) == set(range(count + 1))
        values = defaultdict(lambda: defaultdict(list))
        for index, block in blocks.items():
            name = (folder.name, case, index)
            assert (
                tuple(r["side"] for r in block) == ORDERS[(index - 1 + offset) % 6]
            ), name
            for key in ("audio", "video", "frames"):
                assert len({r.get(key) for r in block}) == 1, (name, key)
            for row in block:
                assert row["bytes"] > 0 and re.fullmatch("[0-9a-f]{64}", row["audio"])
                if row["mode"] == "wav":
                    assert row["bytes"] == 44 + 4 * row["frames"]
                    expected = {"dual": 600, "speech": 1670, "plain": 1670, "cut": 30}
                    if row["fixture"] in expected:
                        assert row["frames"] == expected[row["fixture"]] * 48_000
                elif row["mode"] in ("mp4", "turbo"):
                    assert re.fullmatch("[0-9a-f]{64}", row["video"])
                    assert row["frames"] > 0
                    render = row["startup_ms"] + row["frame_span_ms"] + row["finish_ms"]
                    assert isclose(row["render_ms"], render, abs_tol=0.00001)
                    start = row["duration_ms"] - render
                    assert start + 0.00001 >= row["prepare_ms"] > 0
                    assert isclose(
                        start + row["startup_ms"],
                        row["first_progress_ms"],
                        abs_tol=0.00001,
                    )
                    assert row["streaming"] == (
                        row["side"] != "before" or row["fixture"] == "control"
                    )
                else:
                    assert row["mode"] == "mp3"
                for key, number in row.items():
                    if key.endswith(("_ms", "_mib")):
                        assert isfinite(number) and number >= 0
                        if index:
                            values[key][row["side"]].append(number)
                assert row["duration_ms"] > 0 and row["peak_mib"] > 0
        assert set(values) == set(summary["medians"]), case
        stats = {}
        for key, samples in values.items():
            assert all(len(samples[build]) == count for build in BUILDS)
            medians = [median(samples[build]) for build in BUILDS]
            assert all(
                isclose(x, y, rel_tol=1e-10)
                for x, y in zip(medians, summary["medians"][key], strict=True)
            ), (case, key)
            stats[key] = medians
        results[case] = [
            {r["side"]: r for r in blocks[index]} for index in range(1, count + 1)
        ]
    return meta, results


def report(label, blocks):
    print(f"{label} ({len(blocks)} timed triplets)")
    for field in (
        "prepare_ms",
        "first_progress_ms",
        "startup_ms",
        "frame_span_ms",
        "finish_ms",
        "render_ms",
        "duration_ms",
        "peak_mib",
        "cpu_ms",
        "render_cpu_ms",
    ):
        if field not in blocks[0]["before"]:
            continue
        deltas = []
        for ref in BUILDS[:2]:
            change = [100 * (b["after"][field] / b[ref][field] - 1) for b in blocks]
            deltas.append(
                f"{median(change):+7.2f}%  ({sum(v < 0 for v in change)}/{len(change)} lower)"
            )
        medians = " / ".join(
            f"{median(b[key][field] for b in blocks):9.2f}" for key in BUILDS
        )
        print(f"  {field:19}  {medians}    " + "   ".join(deltas))


def check_merges():
    with (HERE / "compatibility" / "all-orders.csv").open() as f:
        header, *orders = csv.reader(f)
    assert header == ["first", "second", "third", "fourth", "fifth", "tree"]
    assert len(orders) == 120
    assert {row[-1] for row in orders} == {"ba1b54a8ad3b1771e30aa40add09ae534f05ff00"}
    assert {tuple(row[:-1]) for row in orders} == set(
        permutations(["5503", "5515", "5523", "5530", "5565"])
    )


def check_output_cases():
    directory = HERE / "verification"
    events = json.loads((directory / "events.json").read_text())
    assert set(events) == {
        "base",
        "clicks",
        "keys",
        "both",
        "legacy",
        "offsets",
        "hold",
        "retimed",
    }
    assert len({row["after"]["sha256"] for row in events.values()}) == len(events)
    files = json.loads((directory / "boundaries.json").read_text())
    assert set(files) == {
        "prefix",
        "late",
        "enhanced",
        "muted",
        "missing",
        "no-audio",
        "hold",
    }
    for record in list(events.values()) + list(files.values()):
        assert set(record) == set(BUILDS)
        assert record["before"] == record["original"] == record["after"]
    for name, result in files.items():
        streams = result["after"]
        assert (streams["audio"] is None) == (name == "no-audio")
        for track in streams.values():
            if track is not None:
                assert track["frames"] > 0 and re.fullmatch(
                    "[0-9a-f]{64}", track["sha256"]
                )
    assert files["late"]["after"]["audio"] != files["enhanced"]["after"]["audio"]
    assert files["late"]["after"]["video"] == files["enhanced"]["after"]["video"]
    assert files["muted"]["after"]["audio"] != files["missing"]["after"]["audio"]
    print(
        f"Verified {len(events)} WAV comparisons and {len(files)} MP4 comparisons on Linux."
    )


def main():
    published = len(sys.argv) == 1
    if published:
        for entry in (HERE / "SHA256SUMS").read_text().splitlines():
            expected, filename = entry.split("  ", 1)
            assert (
                sha256(
                    (HERE / filename).read_text(encoding="utf-8").encode()
                ).hexdigest()
                == expected
            ), filename
        check_merges()
        check_output_cases()
        binaries = {}
        manifest = json.loads((HERE / "runs.json").read_text())
        paths = [HERE / "runs" / lane for lane in manifest]
    else:
        paths = [Path(p) for p in sys.argv[1:]]
    counts = defaultdict(int)
    cuts = []
    print(
        "Medians in main / prior PR on main / new PR order. Paired changes vs main, then prior PR."
    )
    for folder in paths:
        meta, results = audit(folder, FINAL if published else None)
        if published:
            spec = manifest[folder.name]
            assert re.fullmatch("[0-9a-f]{64}", spec["archive_sha256"])
            assert set(spec["binary_sha256"]) == set(BUILDS)
            assert all(
                re.fullmatch("[0-9a-f]{64}", digest)
                for digest in spec["binary_sha256"].values()
            )
            assert len(set(spec["binary_sha256"].values())) == 3
            assert (
                binaries.setdefault(spec["build_job"], spec["binary_sha256"])
                == spec["binary_sha256"]
            )
            assert meta["profile"] == "release"
            assert meta["source"] == spec["source"] and meta["lane"] == spec["lane"]
            assert meta["os"].startswith("Windows-" + spec["os"])
            assert (
                int(meta["height"]) == spec["height"]
                and int(meta["fps"]) == spec["fps"]
            )
            assert int(meta["offset"]) == spec["offset"]
            assert {k: len(v) for k, v in results.items()} == spec["cases"]
        for case, blocks in results.items():
            report(f"{folder.name} {case}", blocks)
            counts[case.split("-")[1]] += len(blocks)
            if folder.name in ("cut-a", "cut-b", "cut-c") and case == "trim-mp4":
                cuts.extend(blocks)
    if cuts:
        if published:
            assert sorted(tuple(b) for b in cuts) == sorted(ORDERS)
        print("15 s cut across different hosts, median within-triplet change")
        for field in (
            "prepare_ms",
            "first_progress_ms",
            "startup_ms",
            "frame_span_ms",
            "finish_ms",
            "render_ms",
            "duration_ms",
            "peak_mib",
            "cpu_ms",
            "render_cpu_ms",
        ):
            for ref in BUILDS[:2]:
                delta = [100 * (b["after"][field] / b[ref][field] - 1) for b in cuts]
                print(
                    f"  {field:19} vs {ref:9} {median(delta):+7.2f}% ({sum(v < 0 for v in delta)}/{len(delta)} lower)"
                )
    print("Verified measured triplets excluding warm-ups", dict(counts))


if __name__ == "__main__":
    main()
