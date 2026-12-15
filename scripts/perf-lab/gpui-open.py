"""Measure real GPUI editor opens, including project validation and paint."""
from pathlib import Path
import argparse, json, os, re, statistics, shutil, subprocess, sys, tempfile, queue, threading, time
from statistics import median
sys.path.insert(0,str(Path("scripts/proof").resolve()))
import cap_profile
parser=argparse.ArgumentParser()
for k in ('before','after','out','fixtures'):parser.add_argument('--'+k,type=Path,required=True)
parser.add_argument('--rounds',type=int,default=6)
args=parser.parse_args()
args.out.mkdir(exist_ok=False,parents=True)
def run(case,side,pair):
    with tempfile.TemporaryDirectory(prefix='editor-run-') as scratch:
        root=Path(scratch)
        profile=root/'profile'
        for subdir in ('recordings','logs'):(profile/subdir).mkdir(parents=True)
        (profile/'store').write_text(json.dumps(dict(
            general_settings=dict(hasCompletedOnboarding=True,hasCompletedStartup=True,
                enableNotifications=False,enableTelemetry=False,recordingCountdown=0),
            recording_start_safety=dict(confirmBeforeRecordingWithoutMicrophone=False))))
        cap_profile.guard(profile)
        source=args.fixtures/(case+'.cap')
        project=root/'project.cap'
        if subprocess.run(['cp','-cR',source,project],capture_output=True).returncode:
            shutil.copytree(source,project,dirs_exist_ok=True)
        env={k:v for k,v in os.environ.items() if not k.startswith('CAP_GPUI_')}
        env.update(CAP_GPUI_APP_DATA_DIR=str(profile),CAP_GPUI_RECORDINGS_DIR=str(profile/'recordings'),
            CAP_GPUI_LOG_DIR=str(profile/'logs'),CAP_GPUI_AUTO_NO_MIC='1',
            CAP_GPUI_AUTO_EDITOR=str(project),CAP_GPUI_NO_MENUS='1',CAP_GPUI_NO_TRAY='1',
            CAP_GPUI_MUTE_AUDIO='1',DYLD_LIBRARY_PATH=str(Path('target/native-deps/lib').resolve())+':'+str(Path('target/native-deps/onnxruntime/lib').resolve()))
        log=args.out/f"{case}-{pair}-{side}.log"
        rows=[]; ready=threading.Event()
        def collect(child):
            for line in child.stdout:
                rows.append(line)
                if 'CAP_PERF_MARK paint ' in line:ready.set()
            ready.set()
        started=time.monotonic()
        child=subprocess.Popen([getattr(args,side).resolve()],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace')
        reader=threading.Thread(target=collect,args=(child,),daemon=True)
        reader.start()
        try:
            ready.wait(70)
            external=(time.monotonic()-started)*1000
        finally:
            if child.poll() is None:
                child.terminate()
                try: child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            reader.join(timeout=5)
        lines=''.join(rows)
        log.write_text(lines)
        times=dict((x,int(y)/1000) for x,y in re.findall(r'CAP_PERF_MARK (\w+) (\d+)',lines))
        indexes=[(c=='true',int(k),int(t)/1000) for c,k,t in re.findall(r'CAP_PERF_INDEX (true|false) (\d+) (\d+)',lines)]
        if set(times)!=set(('window','validated','instance','arrived','paint')) or not indexes:
            print(lines[-2600:]);raise ValueError((case,side,pair,times,indexes))
        if case in ('baseline','reordered','long'):
            assert indexes[0][0]==(side=='after' or case=='baseline'),(case,side,indexes)
        r=dict(case=case,side=side,pair=pair,window_to_paint_ms=times['paint']-times['window'],
            main_to_paint_ms=times['paint'],preflight_ms=times['validated']-times['window'],
            validated_to_paint_ms=times['paint']-times['validated'],index_ms=sum(x[2] for x in indexes),
            external_ms=external,times=times,indexes=indexes)
        print(json.dumps(r),flush=True)
        with (args.out/'raw.jsonl').open('a') as f:print(json.dumps(r),file=f)
        return r
for case in ['reordered','baseline','official','long']:
    if not (args.fixtures/(case+'.cap')).is_dir():continue
    data=[]
    for i in range(args.rounds+1):
        pair=[run(case,s,i) for s in (('before','after') if i%2 else ('after','before'))]
        if i:data.extend(pair)
    summary={}
    for name in [k for k in data[0] if k.endswith('_ms')]:
        a,b=([r[name] for r in data if r['side']==s] for s in ('before','after'))
        summary[name]={'before':median(a),'after':median(b),'wins':sum(x<y for x,y in zip(b,a))}
    print("Summary",case,json.dumps(summary),flush=True)
    (args.out/(case+'.json')).write_text(json.dumps(summary,indent=2))
