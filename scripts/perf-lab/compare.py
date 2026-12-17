import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

parser = argparse.ArgumentParser()
for key in ("repo", "work", "before", "after", "voice"):
    parser.add_argument("--" + key, type=Path, required=True)
parser.add_argument("--reference", type=Path)
parser.add_argument("--original", type=Path)
parser.add_argument("--pairs", type=int, default=5)
parser.add_argument("--modes", nargs="+", default=["speech-wav", "cut-wav", "plain-wav"])
parser.add_argument("--keep", action="store_true")
a = parser.parse_args()
a.repo = a.repo.resolve()
a.work = a.work.resolve()
a.work.mkdir(parents=True, exist_ok=True)
bins = {"before": a.before.resolve(), "after": a.after.resolve()}
if a.original: bins={"before":bins["before"],"original":a.original.resolve(),"after":bins["after"]}
music = a.repo / "apps/desktop-gpui/assets/music/lofi-study-calm-peaceful-chill-hop-fassounds.mp3"
voice_hash=hashlib.sha256(a.voice.read_bytes()).hexdigest()
metadata={"voice_sha256":voice_hash,"os":platform.platform(),"cpu":platform.processor(),"cores":os.cpu_count(),"height":os.environ["BENCH_HEIGHT"],"fps":os.environ["BENCH_FPS"],"source":os.environ.get("GITHUB_SHA"),"main":os.environ.get("BASE_SHA"),"original":os.environ.get("OLD_SHA"),"candidate":os.environ.get("CANDIDATE_SHA"),"profile":os.environ.get("PROFILE"),"offset":os.environ.get("ORDER_OFFSET"),"lane":os.environ.get("LANE")}
print(metadata,flush=True)
(a.work/"metadata.json").write_text(json.dumps(metadata))
env = os.environ.copy()
env["CAP_RENDER_LOOP_STATS"] = "0"
native = a.repo / "target/native-deps"
env["DYLD_LIBRARY_PATH"] = f"{native}/lib:{native}/onnxruntime/lib"
env["LD_LIBRARY_PATH"] = f"{native}/lib:{a.repo}/target/debug:" + env.get("LD_LIBRARY_PATH","")
if sys.platform=="darwin":env["ORT_DYLIB_PATH"] = str(native / "onnxruntime/lib/libonnxruntime.dylib")
env["CAP_GPUI_APP_DATA_DIR"] = str(a.work / "profile")
print(platform.platform(), platform.machine(), flush=True)
print("Input", a.voice.stat().st_size, "bytes. Same fixture across builds, rotating order.", flush=True)


def fixture(kind, project):
    if kind in ("official", "control", "tail", "overlap"):
        shutil.copytree(a.reference, project, ignore=shutil.ignore_patterns(".DS_Store", ".recovery.lock"))
        config = json.loads((project / "project-config.json").read_text())
        length = 30.818333
    elif kind in ("trim", "small", "late", "single"):
        project.mkdir()
        shutil.copy2(a.reference / "content/segments/segment-0/display.mp4", project / "display.mp4")
        if kind != "trim":
            small_video = a.work / "display-360p.mp4"
            if not small_video.exists():
                subprocess.run(["ffmpeg","-v","error","-nostdin","-i",str(project / "display.mp4"),"-vf","fps=30,scale=-2:360","-an","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p",str(small_video)],check=True)
            shutil.copy2(small_video, project / "display.mp4")
        shutil.copy2(a.voice, project / "voice.mp3")
        config = json.loads((a.reference / "project-config.json").read_text())
        meta = dict(pretty_name="Speech excerpt", platform="MacOS", segments=[
            dict(display=dict(path="display.mp4", fps=(59 if kind=="trim" else 30)), mic=dict(path="voice.mp3"))])
        (project / "recording-meta.json").write_text(json.dumps(meta))
        length = 15
        if kind == "single":
            length = 8
        if kind == "late":
            length = 7
        config["clips"] = []
        config["camera"]["hide"] = True
        config["timeline"] = dict(segments=[dict(recordingSegment=0, timescale=1, start=(8 if kind=="late" else 0), end=(15 if kind=="late" else length))], zoomSegments=[])
    else:
        if kind not in ("speech", "cut", "plain", "dual"):
            raise ValueError(kind)
        inputs=[a.voice.resolve()]
        if kind == "dual":
            inputs=[]
            for index,name in enumerate(["audio-input.ogg","system_audio.ogg"]):
                path=a.work/("source-"+name)
                if not path.exists():
                    source=a.reference/"content/segments/segment-0"/name
                    subprocess.run(["ffmpeg","-nostdin","-v","error","-stream_loop","-1","-i",str(source),"-t","600.1","-c:a","libopus","-ar","48000","-ac",str(index+1),str(path)],check=True)
                inputs.append(path)
        subprocess.run([bins["before"], "setup", project, *inputs], check=True, env=env,
                       stdout=subprocess.DEVNULL, stderr=(a.work / "setup.log").open("ab"))
        config = json.loads((project / "project-config.json").read_text())
        length = 600 if kind=="dual" else 1670 if kind in ("speech", "plain") else 30
        config["timeline"] = dict(segments=[dict(recordingSegment=0, timescale=1, start=0, end=length)], zoomSegments=[])
    config["audio"].update(mute=False, improve=False)
    if kind not in ("control", "plain"):
        shutil.copy2(music, project / "music.mp3")
        config["timeline"]["audioSegments"] = [
            dict(path="music.mp3", start=0.25, end=7.75, trimStart=0.5, volumeDb=-18, fadeIn=0.5, fadeOut=1.0),
            dict(path="music.mp3", start=length-6.5, end=length+(1.25 if kind=="tail" else 0), trimStart=8.5, volumeDb=-21, fadeIn=0.5, fadeOut=0.5),
        ]
    if kind == "overlap":
        config["timeline"]["audioSegments"].append(
            dict(path="music.mp3", start=3.125, end=10.125, trimStart=13.5, volumeDb=-12, fadeOut=0.375))
        config["timeline"]["textSegments"] = [dict(start=5.0,end=7.0,layout="fullscreen",content="Music test")]
    (project / "project-config.json").write_text(json.dumps(config))


def checksum(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while data := f.read(1024 * 1024):
            h.update(data)
    return h.hexdigest()


def decode(path, kind):
    result = subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-i",str(path),
                             "-map",f"0:{kind}:0",*(["-acodec","pcm_f32le"] if kind=="a" else ["-fps_mode","passthrough"]),"-f","framemd5","-"],
                            check=True, stdout=subprocess.PIPE)
    assert result.stdout.count(b"\n") > 10
    (path.with_suffix("."+kind+".framemd5")).write_bytes(result.stdout)
    return hashlib.sha256(result.stdout).hexdigest()


def trial(mode, kind, side, project, pair):
    stem = f"{kind}-{mode}-{pair}-{side}"
    path = a.work / (stem + "." + ("mp4" if mode in ("mp4", "turbo", "gpui") else mode))
    command = [bins[side]] + ([] if mode=="gpui" else [mode]) + [project, path]
    log = a.work / (stem + ".log")
    print("Running",stem,flush=True)
    with log.open("w") as report:
        child = subprocess.Popen(command, env=env, stdout=report, stderr=report)
        child.wait(timeout=2100)
        if child.returncode:
            raise RuntimeError(f"{stem}: {child.returncode}\n"+log.read_text(encoding="utf-8",errors="replace")[-1600:])
    payload = json.loads(next(line for line in reversed(log.read_text(encoding="utf-8",errors="replace").splitlines()) if line.startswith("{")))
    if mode=="gpui":
        payload.update(streaming=payload["streaming_audio"],elapsed_us=payload["total_ms"]*1000,build_us=payload["build_ms"]*1000)
    if mode in ("mp4", "turbo", "gpui"):
        expected = side!="before" or kind=="control"
        if payload["streaming"] != expected:
            raise AssertionError((kind,mode,side,payload))
    row = dict(fixture=kind,mode=mode,side=side,pair=pair,peak_mib=payload["peak_mib"],
               cpu_ms=payload["cpu_ms"],duration_ms=payload["elapsed_us"]/1000,
               bytes=path.stat().st_size, streaming=payload.get("streaming"))
    if payload.get("build_us") is not None:
        row["prepare_ms"] = payload["build_us"]/1000
    if payload.get("first_progress_us"):
        row["first_progress_ms"] = payload["first_progress_us"]/1000
    if mode in ("mp4","turbo"):
        assert payload["reports"] == payload["frames"], payload
        row.update(frames=payload["frames"],render_ms=(payload["elapsed_us"]-payload["start_us"])/1000,
                   startup_ms=(payload["first_progress_us"]-payload["start_us"])/1000,
                   frame_span_ms=(payload["last_progress_us"]-payload["first_progress_us"])/1000,
                   finish_ms=(payload["elapsed_us"]-payload["last_progress_us"])/1000,
                   render_cpu_ms=payload["render_cpu_ms"])
        events = log.read_text(encoding="utf-8",errors="replace").splitlines()
        for event in events:
            if "NV12 export loop stats" in event:
                row.update({"loop_"+k:int(v) for k,v in re.findall(r"(\w+_ms)=(\d+)",event)})
    if mode=="wav":
        with wave.open(str(path),"rb") as f:
            row["frames"]=f.getnframes()
            assert (f.getnchannels(), f.getframerate(), f.getsampwidth()) == (2,48000,2)
            if kind=="dual":assert f.getnframes()==600*48000
            if kind in ("plain","speech","cut"):
                assert f.getnframes()==(30 if kind=="cut" else 1670)*48000
        row["audio"]=checksum(path)
    else:
        row["audio"]=decode(path,"a")
        if mode in ("gpui", "mp4", "turbo"):
            row["video"]=decode(path,"v")
    if not a.keep:
        path.unlink()
    print(stem,{k:round(v,2) for k,v in row.items() if k.endswith(("_ms","_mib"))},flush=True)
    with (a.work / "raw.jsonl").open("a") as f:
        print(json.dumps(row),file=f)
    return row


for case in a.modes:
    case,count=case.split(":")
    a.pairs=int(count)
    kind,mode=case.split("-")
    fixtures={x:a.work / (case+"-"+x+".cap") for x in bins}
    fixture(kind,fixtures["before"])
    for side in list(bins)[1:]:shutil.copytree(fixtures["before"],fixtures[side])
    rows=[]
    for i in range(0,a.pairs+1):
        sides=list(bins)
        if len(sides)==3:
            import itertools
            order=list(itertools.permutations(sides))[(i-1+int(os.environ.get("ORDER_OFFSET",0)))%6]
        else:
            order=sides if i%2 else sides[::-1]
        pair = [trial(mode,kind,s,fixtures[s],i) for s in order]
        for key in ("audio","video","frames"):
            if len(set(r.get(key) for r in pair))!=1:
                raise AssertionError(f"{case} pair {i} differed in {key}: {pair}")
        if i:rows.extend(pair)
    summary={k:[statistics.median(x[k] for x in rows if x["side"]==s) for s in bins]
             for k in rows[0] if k.endswith(("_ms","_mib"))}
    print(case,"medians "+" / ".join(bins),json.dumps(summary),flush=True)
    with (a.work / "summary.jsonl").open("a") as f:
        print(json.dumps(dict(case=case,pairs=a.pairs,builds=list(bins),medians=summary)),file=f)
    for project in fixtures.values():
        shutil.rmtree(project)
