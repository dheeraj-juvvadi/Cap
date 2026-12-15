import argparse
import hashlib
import json
import os
import platform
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
parser.add_argument("--pairs", type=int, default=5)
parser.add_argument("--modes", nargs="+", default=["speech-wav", "cut-wav", "plain-wav"])
parser.add_argument("--keep", action="store_true")
a = parser.parse_args()
a.repo = a.repo.resolve()
a.work = a.work.resolve()
a.work.mkdir(parents=True, exist_ok=False)
bins = {"before": a.before.resolve(), "after": a.after.resolve()}
music = a.repo / "apps/desktop-gpui/assets/music/lofi-study-calm-peaceful-chill-hop-fassounds.mp3"
assert hashlib.sha256(a.voice.read_bytes()).hexdigest() == "08dbdb62400d61e51ef3bc1cb6112306c5cf253821f5f295e2b0b698d35e70f2"
env = os.environ.copy()
native = a.repo / "target/native-deps"
env["DYLD_LIBRARY_PATH"] = f"{native}/lib:{native}/onnxruntime/lib"
env["LD_LIBRARY_PATH"] = f"{native}/lib:{a.repo}/target/debug:" + env.get("LD_LIBRARY_PATH","")
env["ORT_DYLIB_PATH"] = str(native / "onnxruntime/lib/libonnxruntime.dylib")
env["CAP_GPUI_APP_DATA_DIR"] = str(a.work / "profile")
print(platform.platform(), platform.machine(), flush=True)
print("Input", a.voice.stat().st_size, "bytes. Same fixture per pair, alternating AB/BA.", flush=True)


def fixture(kind, project):
    if kind in ("official", "control", "tail", "overlap"):
        shutil.copytree(a.reference, project, ignore=shutil.ignore_patterns(".DS_Store", ".recovery.lock"))
        config = json.loads((project / "project-config.json").read_text())
        length = 30.818333
    elif kind == "trim":
        project.mkdir()
        shutil.copy2(a.reference / "content/segments/segment-0/display.mp4", project / "display.mp4")
        shutil.copy2(a.voice, project / "voice.mp3")
        config = json.loads((a.reference / "project-config.json").read_text())
        meta = dict(pretty_name="Speech excerpt", platform="MacOS", segments=[
            dict(display=dict(path="display.mp4", fps=59), mic=dict(path="voice.mp3"))])
        (project / "recording-meta.json").write_text(json.dumps(meta))
        length = 15
        config["clips"] = []
        config["camera"]["hide"] = True
        config["timeline"] = dict(segments=[dict(recordingSegment=0, timescale=1, start=0, end=length)], zoomSegments=[])
    else:
        if kind not in ("speech", "cut", "plain"):
            raise ValueError(kind)
        subprocess.run([bins["before"], "setup", project, a.voice.resolve()], check=True, env=env,
                       stdout=subprocess.DEVNULL, stderr=(a.work / "setup.log").open("ab"))
        config = json.loads((project / "project-config.json").read_text())
        length = 1670 if kind in ("speech", "plain") else 30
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
                             "-map",f"0:{kind}:0","-fps_mode","passthrough","-f","framemd5","-"],
                            check=True, stdout=subprocess.PIPE)
    assert result.stdout.count(b"\n") > 10
    (path.with_suffix("."+kind+".framemd5")).write_bytes(result.stdout)
    return hashlib.sha256(result.stdout).hexdigest()


def trial(mode, kind, side, project, pair):
    stem = f"{kind}-{mode}-{pair}-{side}"
    path = a.work / (stem + "." + ("mp4" if mode in ("mp4", "turbo", "gpui") else mode))
    command = [bins[side]] + ([] if mode=="gpui" else [mode]) + [project, path]
    log = a.work / (stem + ".log")
    with log.open("w") as report:
        child = subprocess.Popen(command, env=env, stdout=report, stderr=report)
        _, waitstatus, usage = os.wait4(child.pid,0)
        child.returncode = os.waitstatus_to_exitcode(waitstatus)
        if child.returncode:
            raise RuntimeError(f"{stem}: {child.returncode}\n"+log.read_text()[-1600:])
    payload = json.loads(next(line for line in reversed(log.read_text().splitlines()) if line.startswith("{")))
    if mode=="gpui":
        payload.update(streaming=payload["streaming_audio"],elapsed_us=payload["total_ms"]*1000,build_us=payload["build_ms"]*1000)
    if mode in ("mp4", "turbo", "gpui"):
        expected = side=="after" or kind=="control"
        if payload["streaming"] != expected:
            raise AssertionError((kind,mode,side,payload))
    row = dict(fixture=kind,mode=mode,side=side,pair=pair,peak_mib=usage.ru_maxrss/(1048576 if sys.platform=="darwin" else 1024),
               cpu_ms=1000*(usage.ru_utime+usage.ru_stime),duration_ms=payload["elapsed_us"]/1000,
               bytes=path.stat().st_size, streaming=payload.get("streaming"))
    if payload.get("build_us") is not None:
        row["prepare_ms"] = payload["build_us"]/1000
    if payload.get("first_progress_us"):
        row["first_progress_ms"] = payload["first_progress_us"]/1000
    if mode=="wav":
        with wave.open(str(path),"rb") as f:
            row["frames"]=f.getnframes()
            assert (f.getnchannels(), f.getframerate(), f.getsampwidth()) == (2,48000,2)
            if kind in ("plain","speech","cut"):
                assert f.getnframes()==(30 if kind=="cut" else 1670)*48000
        row["audio"]=checksum(path)
    else:
        row["audio"]=decode(path,"a")
        if mode in ("gpui", "mp4", "turbo"):
            row["video"]=decode(path,"v")
    if not a.keep and mode not in ("mp4","gpui","turbo"):
        path.unlink()
    print(stem,{k:round(v,2) for k,v in row.items() if k.endswith(("_ms","_mib"))},flush=True)
    with (a.work / "raw.jsonl").open("a") as f:
        print(json.dumps(row),file=f)
    return row


def av_compare(kind,mode,i):
    import array,math
    paths=[a.work/f"{kind}-{mode}-{i}-{s}.mp4" for s in ("before","after")]
    checks={}
    for stream,name in (('v','video'),('a','audio')):
        lists=[p.with_suffix('.'+stream+'.framemd5').read_bytes().splitlines() for p in paths]
        assert len(lists[0])==len(lists[1]),(kind,mode,i,'frame count',name)
        timings=[[line if line.startswith(b"#") else line.rsplit(b',',1)[0] for line in lines] for lines in lists]
        assert timings[0]==timings[1],(kind,mode,i,'pts/duration',name)
        checks[name+'_frames']=sum(not line.startswith(b"#") for line in lists[0])
        checks[name+'_changed']=sum(x!=y for x,y in zip(*lists))
        checks[name+'_timing_equal']=True
    def audio(path):
        return array.array("f",subprocess.check_output(["ffmpeg","-v","error","-nostdin","-xerror","-i",str(path),"-map","0:a:0","-f","f32le","-"]))
    first,second=map(audio,paths)
    assert len(first)==len(second)>0
    checks['samples_ch']=len(first)//2
    if first==second:
        checks.update(max_difference=0.0,identical_pcm=True)
    else:
        power=error=peak=0.0
        for x,y in zip(first,second):
            diff=x-y
            power+=x*x
            error+=diff*diff
            if abs(diff)>peak:peak=abs(diff)
        checks.update(max_difference=peak,identical_pcm=False,signal_to_difference_db=10*math.log10(power/error))
    print(kind,mode,i,"verification",json.dumps(checks),flush=True)
    with (a.work/'verification.jsonl').open('a') as dest:
        print(json.dumps(dict(kind=kind,mode=mode,pair=i,**checks)),file=dest)
    if not a.keep:
        for path in paths:
            path.unlink()


for case in a.modes:
    kind,mode=case.split("-")
    fixtures={x:a.work / (case+"-"+x+".cap") for x in bins}
    fixture(kind,fixtures["before"])
    shutil.copytree(fixtures["before"],fixtures["after"])
    rows=[]
    for i in range(1,a.pairs+1):
        pair = [trial(mode,kind,s,fixtures[s],i) for s in (["before","after"] if i%2 else ["after","before"])]
        if mode in ("mp4","gpui","turbo"):
            av_compare(kind,mode,i)
        for key in (() if mode in ("mp4","gpui","turbo") else ("audio","video","frames")):
            if pair[0].get(key)!=pair[1].get(key):
                raise AssertionError(f"{case} pair {i} differed in {key}: {pair}")
        rows.extend(pair)
    summary={k:[statistics.median(x[k] for x in rows if x["side"]==s) for s in bins]
             for k in rows[0] if k.endswith(("_ms","_mib"))}
    print(case,"medians before, after",json.dumps(summary),flush=True)
    with (a.work / "summary.jsonl").open("a") as f:
        print(json.dumps(dict(case=case,pairs=a.pairs,medians=summary)),file=f)
    for project in fixtures.values():
        shutil.rmtree(project)
