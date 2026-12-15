"""Export with a live editor core, its first preview rendered and both source tracks resident."""
from pathlib import Path
from statistics import median
import argparse, hashlib, os, json, shutil, subprocess, tempfile
parser=argparse.ArgumentParser()
parser.add_argument('--fixture',type=Path,required=True)
parser.add_argument('--cases',nargs='+',choices=['repeat','music'],default=['repeat','music'])
parser.add_argument('--bins',type=Path,required=True)
parser.add_argument('--out',type=Path,required=True)
parser.add_argument('--rounds',type=int,default=6)
a=parser.parse_args()
a.out.mkdir(parents=True,exist_ok=False)
fixture=a.fixture.resolve()
lib=Path('target/native-deps').resolve()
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
        project=tmp/'lecture.cap'
        if subprocess.run(['cp','-cR',fixture_root,project],capture_output=True).returncode:shutil.copytree(fixture_root,project,dirs_exist_ok=True)
        (project/'.disposable-benchmark').touch()
        (project/'output').mkdir()
        output=project/'output/result.mp4'
        if case=='repeat':shutil.copy2(project/'cycle.mp4',output)
        if case=='music':
            shutil.copy2('apps/desktop-gpui/assets/music/lofi-study-calm-peaceful-chill-hop-fassounds.mp3',project/'music.mp3')
            p=project/'project-config.json'
            c=json.loads(p.read_text())
            c['timeline']['audioSegments']=[dict(path='music.mp3',start=.25,end=9.75,trimStart=.5,volumeDb=-18,fadeIn=.5,fadeOut=.5)]
            p.write_text(json.dumps(c))
        (project/'cycle.mp4').unlink()
        binary=(a.bins/('before' if side=='before' else case)).resolve()
        env=dict(os.environ, CAP_GPUI_APP_DATA_DIR=str(tmp/'profile'),CAP_GPUI_MUTE_AUDIO='1', DYLD_LIBRARY_PATH=f'{lib}/lib:{lib}/onnxruntime/lib',ORT_DYLIB_PATH=f'{lib}/onnxruntime/lib/libonnxruntime.dylib')
        log=a.out/f'{case}-{pair}-{side}.log'
        with log.open('wb') as fd:
            child=subprocess.Popen([binary,project],stdout=fd,stderr=subprocess.STDOUT,env=env)
            _,status,usage=os.wait4(child.pid,0)
            child.returncode=os.waitstatus_to_exitcode(status)
        if child.returncode!=0:
            print(log.read_text(errors="replace")[-1800:])
            raise RuntimeError((case,side,pair,child.returncode))
        result=json.loads(next(x for x in reversed(log.read_text(errors="replace").splitlines()) if x.startswith('{')))
        assert result['streaming']==(side=='after')
        result.update(side=side,pair=pair,case=case,peak_mib=usage.ru_maxrss/1048576,cpu_ms=(usage.ru_stime+usage.ru_utime)*1000,audio=decode(output,'a'),video=decode(output,'v'))
        assert result["video"]["count"]==result["frames"]==300 and result["audio"]["samples"]>470000
        assert not any(p.name!='result.mp4' for p in output.parent.iterdir())
        if (a.out/f"{case}-{pair}-{side}.mp4").exists():raise FileExistsError()
        output.rename(a.out/f"{case}-{pair}-{side}.mp4")
        print('Trial',json.dumps(result),flush=True)
        with (a.out/'raw.jsonl').open('a') as f:print(json.dumps(result),file=f)
        return result
with tempfile.TemporaryDirectory() as d:
    original=Path(d)/'input.cap'
    generate(original)
    for case in a.cases:
        rows=[]
        for pair in range(1,a.rounds+1):
            left,right=[run(case,s,pair,original) for s in (('before','after') if pair%2 else ('after','before'))]
            rows.extend([left,right])
            for stream in ('video','audio'):
                assert left[stream]['timing']==right[stream]['timing']
            print('Parity',json.dumps(dict(case=case,pair=pair,video=left['video']==right['video'],audio=left['audio']==right['audio'],timing=True)),flush=True)
        sums={}
        for key in ('prepare_ms','first_ms','total_ms','ready_mib','finish_mib','peak_mib','cpu_ms'):
            b,c=([r[key] for r in rows if r['side']==s] for s in ('before','after'))
            sums[key]=[median(b),median(c),sum(x>y for x,y in zip(b,c))]
        print('Medians',case,json.dumps(sums),flush=True)
