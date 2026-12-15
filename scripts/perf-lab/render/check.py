"""Verify and recompute local and hosted benchmark tables with Python 3.9+ and the standard library."""
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from math import ceil, isclose
import hashlib
import json

root = Path(__file__).resolve().parent
def records(name):
    return [json.loads(s) for s in (root/"runs"/(name+".jsonl")).read_text().splitlines()]

def table(label, before, after, unit="ms", dp=3):
    assert before and len(before) == len(after)
    b, a = median(before), median(after)
    wins = sum(y < x for x, y in zip(before, after))
    delta = f"{100*(a/b-1):+.1f}%" if b else "n/a"
    print(f"{label:45s} {b:.{dp}f} -> {a:.{dp}f} {unit}, {delta}, {wins}/{len(before)} lower")

def group(rows, key):
    result = defaultdict(dict)
    for row in rows:
        identity = key(row)
        pair = result[identity].setdefault(row["pair"], {})
        assert row["variant"] not in pair
        pair[row["variant"]] = row
    for identity, pairs in result.items():
        assert len(pairs) and all(set(p) == {"before", "after"} for p in pairs.values())
        yield identity, list(pairs.values())

def metric(label, pairs, field, unit="ms", dp=3):
    table(label, *[[p[v][field] for p in pairs] for v in ("before","after")], unit=unit, dp=dp)

def dims(row):
    return "x".join(map(str, row["output"]))

def validate_frames(row):
    values = row["times_ms"]
    assert row["frames"] == len(values) == 360 and row["warmup"] == 30
    assert row["camera_frames"] == (0 if row["screen_only"] else 390)
    assert isclose(mean(values), row["mean_ms"], rel_tol=1e-9)
    assert isclose(median(values), row["median_ms"], rel_tol=1e-9)
    assert isclose(sorted(values)[ceil(len(values) * .95) - 1], row["p95_ms"], rel_tol=1e-9)

def check_exports(name, n):
    print("\nStandard MP4 exports",name)
    for base, pairs in group(records(name), lambda r: r["base"]):
        assert len(pairs) == n
        ref = pairs[0]["before"]
        if name == "hosted-mp4":
            physical = next(r for r in records("mp4") if r["base"] == base)
            assert ref["streams"] == physical["streams"]
            clocks=[r["wallSecs"] for pair in pairs for r in pair.values()]
            print(f"  {base} elapsed range {min(clocks):.2f}–{max(clocks):.2f} s")
        video, audio = ref["streams"]
        assert video["codec_name"] == "h264" and int(video["nb_frames"]) == 1850
        assert video["r_frame_rate"] == "60/1"
        assert audio["codec_name"] == "aac" and audio["sample_rate"] == "48000"
        assert audio["channels"] == 2
        for pair in pairs:
            for run in pair.values():
                assert run["bytes"] > 0 and len(run["sha256"]) == 64
                assert run["loop"]["frames"] == 1849
                if name == "mp4":
                    assert run["encodedFrames"] == 1850 and run["dtsWarnings"] == 2
                assert run["mode"] == "standard" and run["fps"] == 60 and run["frames"] == 1850
                assert run["encoder"] == {"zero_copy_input": True, "hardware_video": True}
                assert run["streams"] == ref["streams"]
                assert isclose(run["frames"]/run["wallSecs"], run["exportFps"])
        metric(f"{base} elapsed", pairs, "wallSecs", "s")
        metric(f"{base} CPU", pairs, "cpuSecs", "s")
        metric(f"{base} peak RSS", pairs, "peakRssMb", "MiB", 1)
        metric(f"{base} throughput", pairs, "exportFps", "fps", 2)
        for counter in ["render_ms","encoder_send_ms"]:
            table(f"{base} {counter}", *[[pair[v]["loop"][counter] for pair in pairs] for v in ("before","after")], dp=1)
        identical = sum(p["before"]["sha256"] == p["after"]["sha256"] for p in pairs)
        print(f"  {identical}/{len(pairs)} identical file hashes")

def check_surfaces(name, expected, local_hashes=None):
    print("\nNative surfaces",name)
    samples=records(name)
    hashes={}
    for row in samples:
        validate_frames(row)
    key=lambda r:(r["mode"],dims(r),r["screen_only"])
    for shape,pairs in group(samples,key):
        mode,size,control=shape
        label=f"{mode} {size} {'screen only' if control else 'camera'}"
        for pair in pairs:
            b,a=pair["before"],pair["after"]
            assert b["verified"] == a["verified"]
            if b["verified"]:
                assert b["hash"] == a["hash"]
                assert b["frame_hashes"] == a["frame_hashes"] and len(b["frame_hashes"])==390
                hashes[shape]=b["frame_hashes"]
                if local_hashes is not None:
                    assert local_hashes[shape] == b["frame_hashes"]
        timed=[p for p in pairs if not p["before"]["verified"]]
        if name == "bgra-randomized":
            assert len(timed) == (10 if size == "3328x2160" and not control else 6)
            assert sum(p["before"]["order"][0]=="before" for p in timed)==len(timed)//2
            for pair in timed:
                for run in pair.values():
                    assert run["over_budget"] == sum(t>1000/60 for t in run["times_ms"])
            metric(f"{label} over 16.67 ms",timed,"over_budget","frames",1)
        else:
            assert len(timed) == 7
        for field in ("mean_ms","median_ms","p95_ms"):
            metric(f"{label} {field}",timed,field)
    assert sum(map(len,hashes.values())) == expected
    if expected:
        print(f"  {expected} matched per-frame hashes")
    return hashes

def check_draws(name,n):
    print("\nCamera draw and controls",name)
    cases = defaultdict(list)
    for row in records(name):
        assert row["pairs"] == 21 and row["batch"] == 8
        assert row["verified_bytes"] == row["output"][0]*row["output"][1]*4
        cases[(row["case"], dims(row), row["pipeline"])].append(row)
    for case, rows in cases.items():
        assert len(rows) == n
        for row in rows:
            for side in ("before","after"):
                values=row[side+"_samples"]
                assert len(values)==row["pairs"]
                assert isclose(row[side+"_ms"],median(values))
        table(" ".join(case), *[[sample for row in rows for sample in row[key]] for key in ("before_samples", "after_samples")])

if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to keep validation checks enabled")
    checksums=json.loads((root/"manifest.json").read_text())["data_sha256"]
    assert set(checksums) == {str(p.relative_to(root).as_posix()) for p in (root/"runs").glob("*.jsonl")}
    for name, expected in checksums.items():
        assert hashlib.sha256((root/name).read_bytes()).hexdigest() == expected, name
    print("Real-time editor, native BGRA")
    for quality, pairs in group(records("editor"),lambda r:r["quality"]):
        assert len(pairs)==6
        for pair in pairs:
            for row in pair.values():
                assert row["bgra"] == row["counts"]["rendered"]
                assert row["counts"]["submitted"] >= 360
        for key in ("render_avg_ms","render_p95_ms","callback_p95_ms"):
            metric(f"{quality} {key}",pairs,key)
        metric(f"{quality} process CPU",pairs,"cpu_s","s")
        metric(f"{quality} rendered rate",pairs,"fps","fps",1)
        for side in ["before","after"]:
            totals = {name:sum(pair[side]["counts"][name] for pair in pairs) for name in pairs[0][side]["counts"]}
            print(" ",side,totals)
    check_exports("mp4",6)
    check_exports("hosted-mp4",4)
    for row in records("mp4-packets"):
        assert row["different_times"] == 0
        if row["stream"] == "h264":
            assert row["different_payloads"] == 1 and row["first_payload_differences"] == [0]
        else:
            assert row["different_payloads"] == 0
            assert row["before_packet_digest"] == row["after_packet_digest"]
        print(f"  {row['base']} first pair {row['stream']} of {row['packets']} packets, "
              f"payload differences={row['different_payloads']}, timing differences={row['different_times']}")
    local = check_surfaces("surfaces",3120)
    check_surfaces("hosted-surfaces",1560,local)
    check_surfaces("bgra-randomized",0)
    check_draws("draw",3)
    check_draws("hosted-draw",1)
    print("\nStock playback benchmark, GPU and readback")
    for resolution, pairs in group(records("playback"), lambda r: r["resolution"]):
        assert all(p["before"]["frames"] == p["after"]["frames"] == 360 for p in pairs)
        for field in ["render_p50", "render_p95", "total_p50"]:
            metric(f"{resolution} {field}", pairs, field)
