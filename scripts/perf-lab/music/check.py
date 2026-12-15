"""Check all retained samples without a build, network access or a media decoder."""
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import median
root = Path(__file__).resolve().parent
assert __debug__, "Run without -O to enable verification"
def load(name):
    return [json.loads(line) for line in (root / "runs" / (name+".jsonl")).read_text().splitlines()]
for path, digest in json.loads((root/"sha256.json").read_text()).items():
    assert hashlib.sha256((root/path).read_bytes()).hexdigest()==digest,path
pairs=Counter()
for name in ("macos-15","ubuntu-24.04","m1-pro","ubuntu-final","macos-final"):
    if name.endswith("-final") and not (root/"runs/ubuntu-final.jsonl").is_file():
        continue
    rows=load(name)
    comparisons=load(name+"-verification") if not name.endswith("-final") else []
    expected={"speech-wav":5,"cut-wav":5,"plain-wav":5,"trim-mp4":5,
              "official-mp4":1,"control-mp4":1,"overlap-mp4":1,"tail-turbo":1}
    if name=="m1-pro":
        expected={k+"-gpui":5 for k in ("trim","official","control")}
    if name.endswith("-final"):
        expected={k:6 for k in ("speech-wav","cut-wav","plain-wav","cut-mp3")}
    assert Counter(r["fixture"]+"-"+r["mode"] for r in rows)=={k:2*v for k,v in expected.items()}
    assert len(comparisons)==sum(n for k,n in expected.items() if not k.endswith(("-wav","-mp3")))
    for key,n in expected.items():
        case,mode=key.split("-")
        selected=[v for v in rows if v["fixture"]==case and v["mode"]==mode]
        for j in range(1,n+1):
            sample=[row for row in selected if row["pair"]==j]
            assert [r["side"] for r in sample]==(["before","after"] if j%2 else ["after","before"])
            a,b=sample
            assert a["bytes"]>0 and b["bytes"]>0 and a["audio"] and b["audio"]
            if mode in ("wav","mp3"):
                assert a["audio"]==b["audio"],(name,key,j)
                if mode=="wav":
                    assert a["frames"]==b["frames"]==(30 if case=="cut" else 1670)*48000
                    assert a["bytes"]==b["bytes"]
            else:
                for row in sample:
                    assert row["streaming"]==(case=="control" or row["side"]=="after")
                verify,=[v for v in comparisons if (v["kind"],v["mode"],v["pair"])==(case,mode,j)]
                assert verify["video_timing_equal"] and verify["audio_timing_equal"]
                assert verify["video_frames"]>0 and verify["samples_ch"]>0
                assert verify["video_changed"]==0 and a["video"]==b["video"]
                if name!="m1-pro":
                    assert verify["audio_changed"]==0 and verify["identical_pcm"] and a["audio"]==b["audio"]
                else:
                    assert verify["max_difference"]<=0.004255 and verify["signal_to_difference_db"]>=57
            pairs[mode]+=1
        print(name,key)
        for metric in ("peak_mib","prepare_ms","first_progress_ms","duration_ms","cpu_ms"):
            if metric not in selected[0]:continue
            before,after=([r[metric] for r in selected if r["side"]==s] for s in ("before","after"))
            a,b=median(before),median(after)
            print(f"  {metric:<18} {a:.2f} → {b:.2f}, {100*(b/a-1):+.1f}%, {sum(x>y for x,y in zip(before,after))}/{n} lower")
        if name=="m1-pro":
            checks=[v for v in comparisons if v["kind"]==case]
            print(f"  Decoded AAC peak difference {max(c['max_difference'] for c in checks):.7f}, minimum signal-to-difference {min(c['signal_to_difference_db'] for c in checks):.2f} dB")
trace=load("m1-pro-pre-encode")
assert {r["case"] for r in trace}=={"trim","official","control"}
for row in trace:
    for field in ("mix","codec_input"):
        assert row[field]["before"]==row[field]["after"] and row[field]["identical"]
    assert row["codec_input"]["frames"][0]==row["codec_input"]["frames"][1]
proof=json.loads((root/"apple-aac/proof.json").read_text())
assert len(proof)==3
for row in trace:
    case=proof[row["case"]]
    assert case["trace_sha256"]==row["codec_input"]["before"]
    assert case["input_blocks"]==row["codec_input"]["frames"][0]
    assert case["samples_per_channel"]*2==row["mix"]["samples"]
    assert case["second_trace_verified"] and case["distinct_outputs"]>=2
    for side in ("before","after"):
        assert case["matched"][side]
        assert case["outputs"][case["expected"][side]]["matching_packets"][side]==case["retained_packets"]
print("AAC packets reproduced in each build",sum(r["retained_packets"] for r in proof.values()))
print("Paired exports by format",dict(pairs))
print("Identical pre-encode interleaved f32 samples",sum(row["mix"]["samples"] for row in trace))
print("Identical timestamped codec input frames",sum(row["codec_input"]["frames"][0] for row in trace))
