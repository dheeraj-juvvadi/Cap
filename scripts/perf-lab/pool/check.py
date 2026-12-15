"""Validate complete runs, then summarize. Requires Python 3.9+."""
import csv
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from statistics import median
import sys

COLUMNS = (
    "pair side width mirror blur held frames fps surfaces start_bytes end_bytes "
    "peak_bytes added_mib p50_us p95_us cpu_us overruns"
).split()
BOUNDARY_COLUMNS = "width mirror metric frame before_us after_us".split()

# Width, mirror, cap for blur, prior frame leases, timed frames, independent pairs.
SCENARIOS = [
    (1920, False, False, 2, 75, 4),
    (3840, False, False, 2, 75, 4),
    (1920, True, False, 2, 48, 2),
    (3840, True, False, 2, 48, 2),
    (1920, False, True, 2, 30, 1),
    (3840, False, False, 4, 30, 1),
]


def matrix(mode="normal"):
    conditions = {
        "normal": SCENARIOS,
        "cold": [(width, False, False, 0, 1, 8) for width in (1920, 3840)],
        "sustained": [(3840, False, False, 2, 3900, 2)],
        "confirm": [(1920, False, False, 2, 600, 4)],
    }
    for *case, count in conditions[mode]:
        for pair in range(1, count + 1):
            for side in (("before", "after") if pair % 2 else ("after", "before")):
                yield tuple(case), pair, side


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_rows(path, columns, count):
    with path.open(newline="") as source:
        reader = csv.DictReader(source)
        require(reader.fieldnames == columns, f"{path.name} has unexpected columns")
        rows = list(reader)
    require(len(rows) == count, f"{path.name} has {len(rows)} rows, expected {count}")
    for i, row in enumerate(rows, 2):
        require(None not in row and all(row.values()), f"{path.name} line {i} is incomplete")
    return rows


def check_hashes(root):
    manifest = json.loads((root / "manifest.json").read_text())
    for relative, digest in manifest["sha256"].items():
        require(sha256((root / relative).read_bytes()).hexdigest() == digest, f"Changed file {relative}")
    for path in (root / "results").glob("*-tests.txt"):
        data = path.read_text()
        count = 30 if path.name == "gpui-tests.txt" else 3
        require(
            f"test result: ok. {count} passed; 0 failed; 0 ignored;" in data,
            f"Unexpected test summary in {path.name}",
        )
    print(f"Verified {len(manifest['sha256'])} files against the manifest")


def check_runs(path):
    cold = path.name.endswith("cold.csv")
    sustained = path.name.endswith("sustained.csv")
    mode = "normal"
    for tag in ("cold", "sustained", "confirm"):
        if path.name.endswith(tag + ".csv"):
            mode = tag
            break
    expected = list(matrix(mode))
    rows = read_rows(path, COLUMNS, len(expected))
    grouped = {}
    for i, ((case, pair, side), row) in enumerate(zip(expected, rows), 2):
        location = f"{path.name} line {i}"
        width, mirror, blur, held, frames = case
        expected_start = [pair, side, width, mirror, blur, held, frames, 30]
        require(
            all(row[k] == str(v).lower() for k, v in zip(COLUMNS, expected_start)),
            f"{location} has an unexpected pairing, order or condition",
        )
        for field in ("surfaces", "start_bytes", "end_bytes", "peak_bytes", "overruns"):
            row[field] = int(row[field])
        for field in ("added_mib", "p50_us", "p95_us", "cpu_us"):
            row[field] = float(row[field])
            require(isfinite(row[field]), f"{location} has non-finite {field}")
        require(0 <= row["overruns"] <= frames, f"{location} has invalid overrun count")
        require(0 < row["p50_us"] <= row["p95_us"], f"{location} has invalid quantiles")
        require(row["cpu_us"] > 0, f"{location} has invalid CPU time")
        require(0 < row["end_bytes"] <= row["peak_bytes"], f"{location} has invalid footprint")
        require(row["start_bytes"] > 0, f"{location} has invalid starting footprint")
        median_bytes = row["start_bytes"] + row["added_mib"] * 1048576
        require(
            0 < median_bytes <= row["peak_bytes"] + 525,
            f"{location} exceeds its peak even after allowing for rounding",
        )
        # This counts IDs seen throughout the run, including warmup. The pressure
        # test in the app module checks the separate simultaneous lease limit.
        require(held < row["surfaces"] <= frames + (0 if cold else 12), f"{location} has invalid surface count")
        if cold:
            require(row["p50_us"] == row["p95_us"], f"{location} should contain one conversion")
        elif side == "before" or blur:
            require(row["surfaces"] == 6, f"{location} should cycle six fixed surfaces")
        grouped.setdefault(case, {}).setdefault(pair, {})[side] = row

    print(f"\n{path.name}  {len(rows)} runs, {sum(len(v) for v in grouped.values())} pairs")
    for (width, mirror, blur, held, frames), pairs in grouped.items():
        print(f"{width} mirror={mirror} blur={blur} held={held} frames={frames} pairs={len(pairs)}")
        if sustained:
            for pair, members in pairs.items():
                for side in ("before", "after"):
                    row = members[side]
                    end = (row["end_bytes"] - row["start_bytes"]) / 1048576
                    peak = (row["peak_bytes"] - row["start_bytes"]) / 1048576
                    print(
                        f"  pair {pair} {side:6} final {end:.3f} MiB, peak {peak:.3f} MiB,"
                        f" CPU {row['cpu_us']:.3f} us/frame"
                    )
        for field in ("surfaces", "added_mib", "p50_us", "p95_us", "cpu_us", "overruns"):
            old, new = (
                [pair[side][field] for pair in pairs.values()] for side in ("before", "after")
            )
            if field == "overruns":
                print(f"  overruns     {sum(old)} -> {sum(new)} total")
                continue
            savings = [a - b for a, b in zip(old, new)]
            print(
                f"  {field:<12} {median(old):9.3f} -> {median(new):9.3f}"
                f"   paired reduction {min(savings):+.3f} to {max(savings):+.3f}"
                f"   lower in {sum(value > 0 for value in savings)}/{len(savings)}"
            )


def check_alternating(path):
    # Each block reports the same 120 frame indices for all three metrics.
    # There are two separate mirrored 4K blocks in this exact order.
    blocks = [(1920, False), (3840, True), (1920, True), (3840, False), (3840, True)]
    rows = iter(read_rows(path, BOUNDARY_COLUMNS, len(blocks) * 3 * 120))
    print(f"\n{path.name}  negative differences favor after")
    for block, (width, mirror) in enumerate(blocks, 1):
        for metric in ("wall", "thread", "process"):
            old, new = [], []
            for i in range(120):
                row = next(rows)
                expected = [str(width), str(mirror).lower(), metric, str(i)]
                require(
                    [row[key] for key in BOUNDARY_COLUMNS[:4]] == expected,
                    f"{path.name} expected block {block}, {metric}, frame {i}",
                )
                a, b = float(row["before_us"]), float(row["after_us"])
                require(
                    isfinite(a) and isfinite(b) and a >= 0 and b >= 0,
                    f"{path.name} invalid durations",
                )
                old.append(a)
                new.append(b)
            differences = [b - a for a, b in zip(old, new)]
            print(
                f"  {block} {width} mirror={str(mirror):5} {metric:7} {median(old):.2f} -> "
                f"{median(new):.2f} us, paired median {median(differences):+.2f} us,"
                f" lower in {sum(d < 0 for d in differences)}/120"
            )


def check_parity(path):
    expected = [
        f"{width}x{width * 9 // 16}: all visible BGRA bytes match, raw, mirrored and capped"
        for width in (640, 1280, 1920, 3840)
    ] + ["240 frames byte-identical"]
    require(path.read_text().splitlines() == expected, f"{path.name} parity log is incomplete")
    print(f"\n{path.name} reports all 240 frames matched")


if __name__ == "__main__":
    files = list(map(Path, sys.argv[1:]))
    if not files:
        root = Path(__file__).resolve().parent
        check_hashes(root)
        directory = root / "results"
        files = sorted(directory.glob("*.csv")) + sorted(directory.glob("*-parity.txt"))
        require(files, "No result files were found")
    for file in files:
        if file.name.endswith("alternating.csv"):
            check_alternating(file)
        elif file.name.endswith("parity.txt"):
            check_parity(file)
        elif file.suffix == ".csv":
            check_runs(file)
        else:
            raise ValueError(f"Unknown result format for {file.name}")
