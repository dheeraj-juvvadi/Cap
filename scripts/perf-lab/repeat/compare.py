"""One process per export. Only ever replace files inside a newly generated benchmark directory."""
import argparse, hashlib, os, json, platform, re, shutil, statistics, subprocess, sys, tempfile, math, array
from pathlib import Path
parser=argparse.ArgumentParser()
for k in ('out','before','after','fixture'):parser.add_argument('--'+k,type=Path,required=True)
parser.add_argument('--height',type=int,default=720)
parser.add_argument('--fps',type=int,default=30)
parser.add_argument('--rounds',type=int,default=6)
parser.add_argument('--cases',nargs='+',default=['hour','short','fresh','retimed','turbo','reference'])
parser.add_argument('--duration',type=int,default=3600)
a=parser.parse_args()
out=a.out.resolve()
out.mkdir(parents=True,exist_ok=False)
fixture=a.fixture.resolve()
segment=fixture/'content/segments/segment-0'
lib=Path('target/native-deps').resolve()
env=dict(os.environ,BENCH_FPS=str(a.fps),BENCH_HEIGHT=str(a.height),DYLD_LIBRARY_PATH=f'{lib}/lib:{lib}/onnxruntime/lib',LD_LIBRARY_PATH=f'{lib}/lib:{Path("target/debug").resolve()}',CAP_GPUI_APP_DATA_DIR=str(out/'profile'))
if sys.platform=='darwin':env['ORT_DYLIB_PATH']=f'{lib}/onnxruntime/lib/libonnxruntime.dylib'
else:env['ORT_DYLIB_PATH']=f'{lib}/onnxruntime/lib/libonnxruntime.so'
print(platform.platform(),platform.machine(),str(a),flush=True)
def run(*args):subprocess.run(args,check=True)
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for part in iter(lambda:f.read(1024*1024),b''):h.update(part)
    return h.hexdigest()
def media(*args):
    run('ffmpeg','-v','error','-nostdin','-n',*args)
def inputs(long):
    long.mkdir()
    # A real screen excerpt at the start, then a held final frame. The video and both audio tracks have the same duration.
    media('-i',segment/'display.mp4','-an','-vf',f'scale=1280:720,fps=2,tpad=stop_mode=clone:stop_duration={a.duration}','-t',str(a.duration),'-c:v','libx264','-pix_fmt','yuv420p','-preset','ultrafast','-g','30','-threads','3',long/'display.mp4')
    for name in ('audio-input.ogg','system_audio.ogg'):
        media('-stream_loop','-1','-i',segment/name,'-t',str(a.duration),'-map','0:a:0','-c','copy',long/name)
    for path in sorted(long.iterdir()):
        data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=codec_name,channels,sample_rate,duration','-of','json',str(path)]))['streams'][0]
        assert abs(float(data['duration'])-a.duration)<1,(path,data)
        print(path.name,digest(path),data,flush=True)
def prepare(case,root,long):
    root.mkdir()
    if case=='reference':
        shutil.copytree(fixture,root,dirs_exist_ok=True,ignore=shutil.ignore_patterns('output','.recovery.lock','.DS_Store'))
    else:
        source=long if case in ('hour','turbo','hourfresh') else segment
        for name in ('display.mp4','audio-input.ogg','system_audio.ogg'):
            shutil.copy2(source/name,root/name)
        meta=dict(platform='MacOS',pretty_name='Studio export sample',status=dict(status='Complete'),segments=[dict(
            display=dict(path='display.mp4',fps=2 if source==long else 59,start_time=0.),
            mic=dict(path='audio-input.ogg',start_time=0.),system_audio=dict(path='system_audio.ogg',start_time=0.))])
        (root/'recording-meta.json').write_text(json.dumps(meta))
        config=json.loads((fixture/'project-config.json').read_text())
        config['timeline']=dict(segments=[dict(recordingSegment=0,start=0.,end=10.,timescale=1.25 if case=='retimed' else 1.)],zoomSegments=[])
        config["clips"]=[]
        config["camera"]["hide"]=True
        config["audio"].update(improve=False,mute=False)
        (root/'project-config.json').write_text(json.dumps(config))
    (root/'.disposable-benchmark').touch()
    (root/'output').mkdir()
def decode(path,kind):
    codec=['-acodec','pcm_f32le'] if kind=='a' else ['-fps_mode','passthrough']
    b=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-xerror','-i',str(path),'-map',f'0:{kind}:0',*codec,'-f','framemd5','-'])
    lines=[l for l in b.splitlines() if not l.startswith(b'#')]
    assert len(lines)>0
    return dict(count=len(lines),samples=sum(int(l.split(b',')[3]) for l in lines),digest=hashlib.sha256(b).hexdigest(),
                timing=hashlib.sha256(b'\n'.join(l.rsplit(b',',1)[0] for l in b.splitlines())).hexdigest())
def trial(case,root,pair,side):
    path=root/'output/result.mp4'
    assert not path.exists()
    fresh=case in ('fresh','hourfresh')
    if not fresh:shutil.copy2(seed,path)
    mode='turbo' if case=='turbo' else 'standard'
    cmd=[getattr(a,side).resolve(),mode,root,path]
    with (out/f'{case}-{pair}-{side}.log').open('w') as log:
        child=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,env=env)
        _,status,usage=os.wait4(child.pid,0)
        child.returncode=os.waitstatus_to_exitcode(status)
    if child.returncode:
        print((out/f'{case}-{pair}-{side}.log').read_text()[-1700:])
        raise RuntimeError((case,pair,side,child.returncode))
    row=json.loads(next(l for l in reversed((out/f'{case}-{pair}-{side}.log').read_text().splitlines()) if l.startswith('{')))
    expected=case!='retimed' and (fresh or side=='after')
    assert row['streaming']==expected,(case,pair,side,row,expected)
    assert path.exists() and path.stat().st_size>0 and digest(path)!=seedhash
    row.update(side=side,pair=pair,case=case,mode=mode,peak_mib=usage.ru_maxrss/(1048576 if sys.platform=='darwin' else 1024),
      cpu_ms=(usage.ru_stime+usage.ru_utime)*1000,bytes=path.stat().st_size,audio=decode(path,'a'),video=decode(path,'v'))
    assert row['frames']==row['video']['count']
    assert sorted(p.name for p in path.parent.iterdir())==['result.mp4']
    path.rename(out/f'{case}-{pair}-{side}.mp4')
    print('Trial',json.dumps(row),flush=True)
    with (out/'raw.jsonl').open('a') as f:print(json.dumps(row),file=f)
    return row
def compare(case,pair,vals):
    x,y=vals
    for kind in ['audio','video']:
        for field in ['timing','count','samples']:
            assert x[kind][field]==y[kind][field],(case,pair,kind,field)
    paths=[out/f'{case}-{pair}-{v["side"]}.mp4' for v in vals]
    check=dict(case=case,pair=pair,video=x['video']['digest']==y['video']['digest'],audio=x['audio']['digest']==y['audio']['digest'],timing=True)
    if not check['audio']:
        left,right=[array.array('f',subprocess.check_output(['ffmpeg','-v','error','-nostdin','-i',p,'-map','0:a','-f','f32le','-'])) for p in paths]
        assert len(left)==len(right)
        signal=sum(f*f for f in left);err=sum((i-j)**2 for i,j in zip(left,right))
        check.update(peak=max(abs(i-j) for i,j in zip(left,right)),sdr_db=10*math.log10(signal/err) if err>0 and signal>0 else None)
    with (out/'checks.jsonl').open('a') as f:print(json.dumps(check),file=f)
    print('Parity',json.dumps(check),flush=True)
    if check['video'] and check['audio']:
        for p in paths:p.unlink()
    else:
        print('Output mismatch. Preserving both MP4s for investigation.',flush=True)
with tempfile.TemporaryDirectory(dir=out) as root:
    root=Path(root);seed=root/'seed.mp4'
    media('-i',segment/'display.mp4','-t','0.4','-map','0:v:0','-c','copy',seed)
    seedhash=digest(seed)
    long=root/'long'
    if set(a.cases)&{'hour','turbo','hourfresh'}:inputs(long)
    for case in a.cases:
        assert case in ('hour','hourfresh','short','fresh','retimed','turbo','reference')
        destinations={s:root/f'{case}-{s}.cap' for s in ['before','after']}
        for destination in destinations.values():prepare(case,destination,long)
        samples=[]
        for pair in range(1,a.rounds+1):
            vals=[trial(case,destinations[side],pair,side) for side in (['before','after'] if pair%2 else ['after','before'])]
            compare(case,pair,vals)
            samples.extend(vals)
        summary={}
        for metric in ('peak_mib','prepare_ms','first_ms','total_ms','cpu_ms'):
            if metric not in samples[0]:continue
            before,after=([row[metric] for row in samples if row['side']==side] for side in ['before','after'])
            summary[metric]=[statistics.median(before),statistics.median(after),sum(b>a for b,a in zip(before,after))]
        print('Medians',case,json.dumps(summary),flush=True)
        with (out/'summary.jsonl').open('a') as f:print(json.dumps(dict(case=case,rounds=a.rounds,medians=summary)),file=f)
        for folder in destinations.values():shutil.rmtree(folder)
checks=[json.loads(s) for s in (out/'checks.jsonl').read_text().splitlines()]
unequal=[row for row in checks if not row['audio'] or not row['video']]
if unequal: raise SystemExit(f'{len(unequal)} of {len(checks)} comparisons differed in decoded media')
print('All decoded samples and timestamps matched in',len(checks),'pairs')
