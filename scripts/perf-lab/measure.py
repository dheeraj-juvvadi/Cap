"""Unattended GPUI editor and native save-to-file. Use only disposable projects and profiles."""
from pathlib import Path
from statistics import median
import argparse, hashlib, re, sys, os, json, shutil, subprocess, tempfile, threading, time
sys.path.insert(0,str(Path("scripts/proof").resolve()))
import cap_profile
parser=argparse.ArgumentParser()
parser.add_argument('--bins',type=Path,required=True)
parser.add_argument('--out',type=Path,required=True)
parser.add_argument('--rounds',type=int,default=6)
a=parser.parse_args()
a.out.mkdir(parents=True,exist_ok=False)
fixture=Path('performance-fixtures/reference-recording.cap')
clip=fixture/'content/segments/segment-0'
def ff(*cmd):subprocess.run(['ffmpeg','-v','error','-nostdin','-n',*cmd],check=True)
def generate(root):
    root.mkdir()
    # Loop a moving 720p30 screen excerpt and both original Opus streams to 20 minutes.
    source=root/'cycle.mp4'
    ff('-i',clip/'display.mp4','-an','-t','15','-vf','scale=-2:720,fps=30','-c:v','libx264','-preset','fast','-g','60','-bf','0','-pix_fmt','yuv420p',source)
    for name in ('display.mp4','audio-input.ogg','system_audio.ogg'):
        ff('-stream_loop','-1','-i',source if name=='display.mp4' else clip/name,'-t','1200','-c','copy',root/name)
        t=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',root/name]))
        assert abs(t-1200)<1,(name,t)
        print(name,t,(root/name).stat().st_size,flush=True)
    meta=dict(platform='MacOS',pretty_name='Lecture',status={'status':'Complete'},segments=[dict(
       display=dict(path='display.mp4',fps=30,start_time=0.),mic=dict(path='audio-input.ogg',start_time=0.),system_audio=dict(path='system_audio.ogg',start_time=0.))])
    (root/'recording-meta.json').write_text(json.dumps(meta))
    conf=json.loads((fixture/'project-config.json').read_text())
    conf['timeline']=dict(segments=[dict(recordingSegment=0,timescale=1,start=0,end=10)],zoomSegments=[])
    conf['audio'].update(improve=False,mute=False)
    conf['camera']['hide']=True
    conf['clips']=[]
    (root/'project-config.json').write_text(json.dumps(conf))
def decode(p,kind):
    args=['-acodec','pcm_f32le'] if kind=='a' else ['-fps_mode','passthrough']
    raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-xerror','-i',p,'-map','0:'+kind+':0',*args,'-f','framemd5','-'])
    unit=[line for line in raw.splitlines() if not line.startswith(b'#')]
    assert unit
    return dict(count=len(unit),samples=sum(int(line.split(b',')[3]) for line in unit),digest=hashlib.sha256(raw).hexdigest(),timing=hashlib.sha256(b'\n'.join(line.rsplit(b',',1)[0] for line in unit)).hexdigest())
def run(case,side,pair,fixture_root):
    with tempfile.TemporaryDirectory(prefix='measure-cap-') as temp:
        tmp=Path(temp)
        profile=tmp/'profile'
        for item in ('recordings','logs'):(profile/item).mkdir(parents=True)
        (profile/'store').write_text(json.dumps(dict(general_settings=dict(hasCompletedOnboarding=True,hasCompletedStartup=True,enableNotifications=False,enableTelemetry=False,recordingCountdown=0),recording_start_safety=dict(confirmBeforeRecordingWithoutMicrophone=False))))
        cap_profile.guard(profile)
        project=tmp/'lecture.cap'
        if subprocess.run(['cp','-cR',fixture_root,project],capture_output=True).returncode:shutil.copytree(fixture_root,project,dirs_exist_ok=True)
        output=tmp/'saved.mp4'
        if case=='late':
            p=project/'project-config.json'
            c=json.loads(p.read_text())
            c['timeline']['segments'][0].update(start=1189,end=1199)
            p.write_text(json.dumps(c))
        (project/'cycle.mp4').unlink()
        env={k:v for k,v in os.environ.items() if not k.startswith('CAP_GPUI_')}
        env.update(CAP_GPUI_APP_DATA_DIR=str(profile),CAP_GPUI_RECORDINGS_DIR=str(profile/'recordings'),CAP_GPUI_LOG_DIR=str(profile/'logs'),CAP_GPUI_AUTO_NO_MIC='1',CAP_GPUI_AUTO_EDITOR=str(project),CAP_GPUI_AUTO_EXPORT=str(output),CAP_GPUI_NO_MENUS='1',CAP_GPUI_NO_TRAY='1',CAP_GPUI_MUTE_AUDIO='1',DYLD_LIBRARY_PATH=str(Path('target/native-deps/lib').resolve())+':'+str(Path('target/native-deps/onnxruntime/lib').resolve()))
        if case!='cold':env['CAP_BENCH_LOADED']='1'
        binary=(a.bins/('gpui-'+side)).resolve()
        lines=[];ready=threading.Event(); selected=[]
        def collect(child):
            for line in child.stdout:
                lines.append(line)
                if "CAP_METRIC selected" in line: selected.append(time.monotonic())
                if 'CAP_METRIC complete' in line or 'CAP_METRIC failed' in line:ready.set()
            ready.set()
        started=time.monotonic()
        child=subprocess.Popen([binary],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace')
        reader=threading.Thread(target=collect,args=(child,),daemon=True)
        reader.start()
        try:
            ready.wait(135)
            wall=(time.monotonic()-started)*1000
        finally:
            try:os.kill(child.pid,15)
            except ProcessLookupError:pass
            watchdog=threading.Timer(5,lambda: child.kill())
            watchdog.start()
            try:
                _,status,usage=os.wait4(child.pid,0)
                child.returncode=os.waitstatus_to_exitcode(status)
            finally:watchdog.cancel()
            reader.join(timeout=4)
        text=''.join(lines)
        markers=[l.strip() for l in lines if 'CAP_METRIC' in l]
        print(case,pair,side,markers,flush=True)
        if 'CAP_METRIC complete' not in text:
            print(text[-2900:])
            raise RuntimeError('GPUI export did not succeed')
        prepare,streaming,count,reused=re.search(r'CAP_METRIC prepared (\d+) (true|false) (\d+) (\d+)',text).groups()
        assert streaming=="true" and len(selected)==1,(side,streaming,selected)
        if case!="cold":
            assert int(reused)==(2 if side=="after" else 0),(case,side,reused)
            assert len(re.findall(r"CAP_METRIC loaded (\d+)",text))==2
        assert output.is_file() and output.stat().st_size>0
        w,h,fps,quality,turbo=re.search(r'CAP_METRIC settings (\d+) (\d+) (\d+) (\w+) (\w+)',text).groups()
        result=dict(case=case,pair=pair,side=side,reused=int(reused),selection_to_done_ms=wall-(selected[0]-started)*1000,streaming=streaming=='true',frames=int(count),width=int(w),height=int(h),fps=int(fps),quality=quality,turbo=turbo,prepare_ms=int(prepare)/1000,first_ms=int(re.search(r'CAP_METRIC progress (\d+)',text)[1])/1000,total_ms=int(re.search(r'CAP_METRIC finished (\d+) true',text)[1])/1000,peak_mib=usage.ru_maxrss/1048576,launch_to_done_ms=wall,cpu_ms=(usage.ru_stime+usage.ru_utime)*1000,audio=decode(output,'a'),video=decode(output,'v'))
        assert result['video']['count']==int(count) and abs(int(count)/int(fps)-10)<.1
        print('Trial',json.dumps(result),flush=True)
        with (a.out/'raw.jsonl').open('a') as f:print(json.dumps(result),file=f)
        return result
with tempfile.TemporaryDirectory() as d:
    original=Path(d)/'input.cap'
    generate(original)
    for case in ('head','late','cold'):
        rows=[]
        for pair in range(0 if case=='head' else 1,(a.rounds if case!='cold' else 2)+1):
            left,right=[run(case,s,pair,original) for s in (('before','after') if pair%2 else ('after','before'))]
            if pair:rows.extend([left,right])
            for stream in ('video','audio'):
                assert left[stream]['timing']==right[stream]['timing']
            print('Parity',json.dumps(dict(case=case,pair=pair,video=left['video']==right['video'],audio=left['audio']==right['audio'],timing=True)),flush=True)
        sums={}
        for key in ('prepare_ms','first_ms','total_ms','selection_to_done_ms','peak_mib','launch_to_done_ms','cpu_ms'):
            b,c=([r[key] for r in rows if r['side']==s] for s in ('before','after'))
            sums[key]=[median(b),median(c),sum(x>y for x,y in zip(b,c))]
        print('Medians',case,json.dumps(sums),flush=True)
        (a.out/(case+'.json')).write_text(json.dumps(sums,indent=2))
