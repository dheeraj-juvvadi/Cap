"""Verify a raw three-build comparison and recompute all reported medians."""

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
BASE = "f23d7b34a7e2a1a0b3e613d4b195cf9fb19cc090"
REVIEWED = "f69eb2aeb89cbb630b28e6036cb6e702c162d9ab"
VOICE = "08dbdb62400d61e51ef3bc1cb6112306c5cf253821f5f295e2b0b698d35e70f2"
FINAL = "ef71400a386b8712f155be3e15f08cd19bf136a9"
READ_AHEAD = "cc6d83babc6d5ac0325a71cf248127a42172de60"
RUNS = {
    50002517305: (FINAL, "b696912896a18f5dbdf6b3decea16dc6673f4e7f"),
    50001101225: (FINAL, "b696912896a18f5dbdf6b3decea16dc6673f4e7f"),
    49996882184: (READ_AHEAD, "5080b502bf22883086c8628a04aa9e6072089bc1"),
    49999661239: (READ_AHEAD, "cec725c79770ad2f9e4af96a447fab80762a8107"),
}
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
        times = values["duration_ms"]
        wins = [
            sum(a < b for a, b in zip(times["after"], times[s], strict=True))
            for s in BUILDS[:2]
        ]
        paired = [
            median(
                100 * (a / b - 1) for a, b in zip(times["after"], times[s], strict=True)
            )
            for s in BUILDS[:2]
        ]
        results[case] = {
            "n": count,
            "before_original_after": stats,
            "wins_vs_main_and_reviewed": wins,
            "median_paired_time_change_percent": paired,
        }
    return meta, results


def report(folder, candidate=None):
    meta, rows = audit(folder, candidate)
    print(
        folder.name,
        meta["os"],
        meta["profile"],
        meta["candidate"],
        "published voice" if meta["voice_sha256"] == VOICE else "alternate voice",
    )
    for case, stats in rows.items():
        metrics = stats["before_original_after"]
        t, m = metrics["duration_ms"], metrics["peak_mib"]
        print(
            f"{case:15s} {stats['n']:2d} sets | {t[0]:7.1f} {t[1]:7.1f} {t[2]:7.1f} ms | "
            f"{m[0]:6.1f} {m[1]:6.1f} {m[2]:6.1f} MiB | "
            f"{100 * (t[2] / t[0] - 1):+5.1f}% vs main | wins {stats['wins_vs_main_and_reviewed']}"
        )
    return rows


def check_mac():
    folder = HERE / "mac"
    for name in ["gpui", "turbo", "turbo-repeat"]:
        summaries = lines(folder / name / "summary.jsonl")
        rows = lines(folder / name / "raw.jsonl")
        compared = lines(folder / name / "verification.jsonl")
        assert sum(r["pairs"] for r in summaries) == len(compared) == len(rows) // 2
        for r in summaries:
            case = r["case"]
            tests = [v for v in rows if v["fixture"] + "-" + v["mode"] == case]
            for idx in range(1, r["pairs"] + 1):
                pair = [v for v in tests if v["pair"] == idx]
                assert [v["side"] for v in pair] == (
                    ["before", "after"] if idx % 2 else ["after", "before"]
                )
                (check,) = [
                    v
                    for v in compared
                    if v["kind"] + "-" + v["mode"] == case and v["pair"] == idx
                ]
                assert pair[0]["video"] == pair[1]["video"]
                for row in pair:
                    assert row["streaming"] == (
                        row["side"] == "after" or row["fixture"] == "control"
                    )
                    assert (
                        row["peak_mib"] > 0
                        and row["duration_ms"] > 0
                        and row["bytes"] > 0
                    )
                    assert re.fullmatch("[0-9a-f]{64}", row["video"])
                    assert re.fullmatch("[0-9a-f]{64}", row["audio"])
                assert (pair[0]["audio"] == pair[1]["audio"]) == (
                    check["audio_changed"] == 0
                )
                assert check["video_timing_equal"] and check["audio_timing_equal"]
                assert check["video_changed"] == 0 and check["samples_ch"] > 0
                assert check["audio_frames"] > 0 and check["video_frames"] > 0
                if check["identical_pcm"]:
                    assert check["max_difference"] == 0
                else:
                    assert check["max_difference"] > 0 and isfinite(
                        check["signal_to_difference_db"]
                    )
            for field, reported in r["medians"].items():
                measured = [
                    median(v[field] for v in tests if v["side"] == side)
                    for side in ("before", "after")
                ]
                assert all(
                    isclose(x, y) for x, y in zip(measured, reported, strict=True)
                )
        print(
            name,
            len(compared),
            "paired files with identical video and timing,",
            sum(v["identical_pcm"] for v in compared),
            "identical decoded audio",
        )
    events = json.loads((HERE / "verification/events.json").read_text())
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
    for event in events.values():
        assert event["before"] == event["original"] == event["after"]
    assert len({e["after"]["sha256"] for e in events.values()}) == 8
    print(
        "Eight distinct timing and input-sound fixtures matched across all three builds."
    )
    trace = json.loads((HERE / "verification/encoder-input.json").read_text())
    probes = lines(HERE / "verification/trace-output.jsonl")
    assert len(probes) == len(trace) == 3
    for probe in probes:
        assert (
            probe["video_changed"] == 0
            and probe["video_timing_equal"]
            and probe["audio_timing_equal"]
        )
        (item,) = [t for t in trace if t["case"] == probe["kind"] + "-mp4-1"]
        assert probe["samples_ch"] == item["stereo_sample_frames"]
    assert sum(row["encoder_frames"] for row in trace) == 3594
    assert sum(row["stereo_sample_frames"] * 2 for row in trace) == 7357120
    for row in trace:
        assert row["stereo_sample_frames"] * 8 == row["f32"]["size"]
        for kind in ("codec", "f32", "fpcr"):
            assert re.fullmatch("[a-f0-9]{64}", row[kind]["sha256"])


def check_compatibility():
    from csv import reader

    folder = HERE / "compatibility"
    with (folder / "all-orders.csv").open() as f:
        header, *orders = reader(f)
    assert header == ["first", "second", "third", "fourth", "fifth", "tree"]
    assert len(orders) == 120
    assert {row[-1] for row in orders} == {"4d1156995f1ea0981de8939ae50151d474534119"}
    assert {tuple(row[:-1]) for row in orders} == set(
        permutations(["5503", "5515", "5523", "5530", "5565"])
    )
    for filename in ("results.json", "trace-results.json"):
        comparisons = json.loads((folder / filename).read_text())
        assert (
            len(comparisons) == len({r["baseline"]["label"] for r in comparisons}) == 12
        )
        for test in comparisons:
            a, b = test["baseline"], test["combined"]
            assert a["label"] == b["label"] and a["video"] == b["video"]
            assert a["audio"]["timing"] == b["audio"]["timing"]
            assert a["audio"]["samples"] == b["audio"]["samples"] == 480000
            assert b["streaming"]
            assert b["reused"] == (
                0 if b["label"].endswith(("-short", "-no-editor")) else 2
            )
            if filename.startswith("trace-"):
                assert test["trace_equal"] and a["trace"] == b["trace"]
    print(
        "Verified 120 merge orders and 12 combined output and encoder-input comparisons."
    )


def verify_host(folder, record):
    meta = json.loads((folder / "metadata.json").read_text())
    source, benchmark = RUNS[record["run"]]
    assert meta["candidate"] == record["candidate"] == source
    assert meta["source"] == record["source"] == benchmark
    assert meta["lane"] == record["lane"]
    assert meta["height"] == "360" and meta["profile"] == "release"
    assert meta["os"].startswith("Windows-") and meta["cpu"]
    expected_rate = 15 if source == FINAL or meta["lane"] == "reference" else 30
    assert int(meta["fps"]) == record["frames_per_second"] == expected_rate
    assert re.fullmatch("[0-9a-f]{64}", record["archive_sha256"])
    assert set(record["binary_sha256"]) == set(BUILDS)
    assert all(
        re.fullmatch("[a-f0-9]{64}", digest)
        for digest in record["binary_sha256"].values()
    )
    assert len(set(record["binary_sha256"].values())) == 3


def cut_ratios(manifest, run_id):
    """Compare within a triplet. Do not pool absolute timings across hosted VMs."""
    changes = defaultdict(list)
    ranks = []
    for name, record in manifest.items():
        if record.get("run") != run_id or not record["lane"].startswith("cut-"):
            continue
        rows = lines(HERE / "runs" / name / "raw.jsonl")
        for index in (1, 2):
            block = [r for r in rows if r["pair"] == index]
            assert all(r["fixture"] == "trim" and r["mode"] == "mp4" for r in block)
            ranks.append(tuple(r["side"] for r in block))
            by_build = {r["side"]: r for r in block}
            for field in (
                "duration_ms",
                "peak_mib",
                "cpu_ms",
                "prepare_ms",
                "first_progress_ms",
            ):
                for old in ("before", "original"):
                    changes[field, old].append(
                        100 * (by_build["after"][field] / by_build[old][field] - 1)
                    )
    assert sorted(ranks) == sorted(ORDERS), (run_id, ranks)
    for (field, old), values in changes.items():
        print(
            f"{run_id} standard MP4 {field} vs {old}, paired median {median(values):+.2f}%, "
            f"{sum(n < 0 for n in values)} of {len(values)} lower"
        )


if __name__ == "__main__":
    if sys.argv[1:]:
        for path in sys.argv[1:]:
            report(Path(path))
    else:
        for entry in (HERE / "SHA256SUMS").read_text().splitlines():
            expected, filename = entry.split("  ", 1)
            assert (
                sha256(
                    (HERE / filename).read_text(encoding="utf-8").encode()
                ).hexdigest()
                == expected
            ), filename
        manifest = json.loads((HERE / "runs.json").read_text())
        assert (
            sha256(
                (HERE / "reproduce-windows.sh")
                .read_text()
                .replace("\n", "\r\n")
                .encode()
            ).hexdigest()
            == "07fd80f552b5493aa95ba360664defa9c847b38396db0a61594b38327463890f"
        )
        counts = defaultdict(int)
        executables = {}
        for name, record in manifest.items():
            folder = HERE / "runs" / name
            if name == "mac-audio":
                assert record["candidate"] == FINAL
                assert (
                    json.loads((folder / "metadata.json").read_text())["profile"]
                    == "opt2"
                )
            else:
                verify_host(folder, record)
                job = record["build_job"]
                assert (
                    executables.setdefault(job, record["binary_sha256"])
                    == record["binary_sha256"]
                )
            results = report(folder, record["candidate"])
            for case, item in results.items():
                counts[record.get("run", "Mac"), case.split("-")[-1]] += item["n"]
        assert counts[50001101225, "wav"] == 204 and counts[50001101225, "mp3"] == 36
        assert counts[50001101225, "mp4"] == 8 and counts[50001101225, "turbo"] == 2
        assert counts[50002517305, "wav"] == 42 and counts[50002517305, "mp3"] == 6
        for run in (50001101225, 49996882184):
            cut_ratios(manifest, run)
        check_compatibility()
        check_mac()
        print(
            "Verified measured three-build comparisons by run and format (excluding warm-ups)"
        )
        for (run, mode), number in counts.items():
            print(run, mode, number)
