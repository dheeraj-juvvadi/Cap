"""Time real EditorInstance + MP4 export and independently decode each output."""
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
from pathlib import Path

assert __debug__
parser = argparse.ArgumentParser()
for key in ('fixture','bins','out'):
    parser.add_argument('--'+key, type=Path, required=True)
parser.add_argument('--cases', nargs='+', default=['head','short','tail','replace','reference','turbo'])
parser.add_argument('--rounds', type=int, default=6)
parser.add_argument('--height', type=int, default=720)
parser.add_argument('--smoke', action='store_true')
args = parser.parse_args()
args.out.mkdir(parents=True, exist_ok=False)
fixture = args.fixture.resolve()
segment = fixture/'content/segments/segment-0'
lib = Path('target/native-deps').resolve()
exe = '.exe' if os.name=='nt' else ''
print('Runner', platform.platform(), platform.machine(), 'CPUs', os.cpu_count(), 'resolution base', args.height, 'Python', platform.python_version(), flush=True)
def ff(*opts):
    subprocess.run(['ffmpeg','-v','error','-nostdin','-n',*opts],check=True)

def make_media(folder):
    seed = folder/'excerpt.mp4'
    ff('-i',segment/'display.mp4','-an','-t','15','-vf','scale=-2:720,fps=30','-c:v','libx264','-preset','fast','-g','60','-bf','0','-pix_fmt','yuv420p',seed)
    for seconds in (20,1200):
        root = folder/str(seconds)
        root.mkdir()
        for name in ('display.mp4','audio-input.ogg','system_audio.ogg'):
            ff('-stream_loop','-1','-i',seed if name=='display.mp4' else segment/name,'-t',str(seconds),'-c','copy',root/name)
            length = float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',root/name]))
            assert abs(length-seconds)<1, (name,length)
            print('Media',seconds,name,length,(root/name).stat().st_size,flush=True)

def project_for(path,folder,case):
    if case=='reference':
        shutil.copytree(fixture,path,ignore=shutil.ignore_patterns('output','.recovery.lock','.DS_Store'))
    else:
        shutil.copytree(folder/('20' if case=='short' else '1200'),path)
        meta=dict(platform='MacOS',pretty_name='Study',status={'status':'Complete'},segments=[dict(
            display=dict(path='display.mp4',fps=30,start_time=0.),mic=dict(path='audio-input.ogg',start_time=0.),system_audio=dict(path='system_audio.ogg',start_time=0.))])
        (path/'recording-meta.json').write_text(json.dumps(meta))
        cfg=json.loads((fixture/'project-config.json').read_text(encoding='utf-8'))
        start=1189 if case=='tail' else 0
        cfg['timeline']=dict(segments=[dict(recordingSegment=0,timescale=1,start=start,end=start+10)],zoomSegments=[])
        cfg['audio'].update(improve=False,mute=False)
        cfg['camera']['hide']=True
        cfg['clips']=[]
        (path/'project-config.json').write_text(json.dumps(cfg))
    (path/'.disposable-benchmark').touch()
    (path/'output').mkdir()
    if case=='replace':
        shutil.copy2(folder/'excerpt.mp4', path/'output/result.mp4')

def decode(path,kind):
    opts=['-acodec','pcm_f32le'] if kind=='a' else ['-fps_mode','passthrough']
    raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-xerror','-i',path,'-map','0:'+kind+':0',*opts,'-f','framemd5','-'])
    lines=[line for line in raw.splitlines() if not line.startswith(b'#')]
    assert lines
    return dict(count=len(lines),samples=sum(int(line.split(b',')[3]) for line in lines),
                digest=hashlib.sha256(raw).hexdigest(),timing=hashlib.sha256(b'\n'.join(line.rsplit(b',',1)[0] for line in lines)).hexdigest())

def wait_for(child):
    if sys.platform!='win32':
        _,status,usage=os.wait4(child.pid,0)
        child.returncode=os.waitstatus_to_exitcode(status)
        return (usage.ru_utime+usage.ru_stime)*1000,usage.ru_maxrss/(1048576 if sys.platform=='darwin' else 1024)
    import ctypes as c
    from ctypes import wintypes as w
    child.wait()
    class Counters(c.Structure):
        _fields_ = [('cb',w.DWORD),('faults',w.DWORD)]+[(name,c.c_size_t) for name in ('peak','current','pp','p','pnp','np','file','pfile')]
    mem=Counters()
    mem.cb=c.sizeof(mem)
    handle=w.HANDLE(int(child._handle))
    assert c.windll.psapi.GetProcessMemoryInfo(handle,c.byref(mem),mem.cb)
    times=[c.c_ulonglong() for _ in range(4)]
    assert c.windll.kernel32.GetProcessTimes(handle,*(c.byref(t) for t in times))
    return sum(x.value for x in times[2:])/10000, mem.peak/1048576

def trial(folder,case,pair,side):
    with tempfile.TemporaryDirectory(dir=folder) as root:
        project=Path(root)/'lecture.cap'
        project_for(project,folder,case)
        output=project/'output/result.mp4'
        env=dict(os.environ,CAP_GPUI_APP_DATA_DIR=str(Path(root)/'profile'),CAP_GPUI_MUTE_AUDIO='1',BENCH_TURBO=str(int(case=='turbo')),BENCH_HEIGHT=str(args.height))
        if sys.platform=='darwin':
            env.update(DYLD_LIBRARY_PATH=f'{lib}/lib:{lib}/onnxruntime/lib',ORT_DYLIB_PATH=str(lib/'onnxruntime/lib/libonnxruntime.dylib'))
        elif sys.platform=='linux':
            env.update(LD_LIBRARY_PATH=f'{lib}/lib:{Path("target/debug").resolve()}',ORT_DYLIB_PATH=str(lib/'onnxruntime/lib/libonnxruntime.so'))
        path=(args.bins/(side+exe)).resolve()
        log=args.out/f'{case}-{pair}-{side}.log'
        with log.open('wb') as f:
            child=subprocess.Popen([path,project],env=env,stdout=f,stderr=subprocess.STDOUT)
            cpu,peak=wait_for(child)
        text=log.read_text(encoding='utf-8',errors='replace')
        if child.returncode:
            print(text[-2400:])
            raise RuntimeError((case,pair,side,child.returncode))
        row=json.loads(next(line for line in reversed(text.splitlines()) if line.startswith('{')))
        assert row['replacing']==(case=='replace')
        assert row['turbo']==(case=='turbo')
        assert 0<row['prepare_ms']<=row['first_ms']<=row['total_ms']<=row['end_to_end_ms']
        assert 0<row['preview_ms']<=row['ready_ms']<=row['end_to_end_ms']
        assert row['open_ms']<=row['ready_ms']
        row.update(case=case,pair=pair,side=side,cpu_ms=cpu,peak_mib=peak,video=decode(output,'v'),audio=decode(output,'a'),bytes=output.stat().st_size)
        assert row['frames']==row['video']['count']
        assert sorted(p.name for p in output.parent.iterdir())==['result.mp4']
        if case!='reference':
            assert len(row['samples'])==2 and min(row['samples'])>(18 if case=='short' else 1198)*48000
            assert row['frames']==300 and row['audio']['samples']==480000
        assert cpu>0 and peak>0
        with (args.out/'raw.jsonl').open('a') as f:
            print(json.dumps(row),file=f)
        print('Trial',json.dumps(row),flush=True)
        return row

with tempfile.TemporaryDirectory() as d:
    work=Path(d)
    make_media(work)
    for idx,case in enumerate(args.cases):
        assert case in ('head','short','reference','tail','replace','turbo')
        if args.smoke:
            trial(work,case,0,'before')
            continue
        data=[]
        for pair in range(1,args.rounds+1):
            order=('before','after') if (pair+idx)%2 else ('after','before')
            x,y=[trial(work,case,pair,s) for s in order]
            assert x['samples']==y['samples']
            for track in ('audio','video'):
                assert x[track]['timing']==y[track]['timing'],(case,pair,track)
            print('Match',case,pair,'video',x['video']==y['video'],'audio',x['audio']==y['audio'],flush=True)
            data.extend([x,y])
        summary={}
        for key in ('open_ms','preview_ms','ready_ms','prepare_ms','first_ms','total_ms','end_to_end_ms','peak_mib','cpu_ms'):
            a,b=([r[key] for r in data if r['side']==s] for s in ('before','after'))
            summary[key]=[statistics.median(a),statistics.median(b),sum(x>y for x,y in zip(a,b))]
        print('Medians',case,json.dumps(summary),flush=True)
        (args.out/(case+'.json')).write_text(json.dumps(summary,indent=2)+'\n')
