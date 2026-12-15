"""Usage: python3 pairs.py /path/to/binary-pair reference-recording.cap output.jsonl
Run from Cap with native libraries installed. Requires surface-before and surface-after.
"""
from pathlib import Path
from statistics import median
import random,json,subprocess,os,sys
bins,project,dest=map(lambda s:Path(s).resolve(),sys.argv[1:4])
assert not dest.exists()
samples=[]
env=dict(os.environ,DYLD_LIBRARY_PATH=str(Path('target/native-deps/lib').resolve()))
rng=random.Random(94)
variants=['before','after']
def run(mode,w,h,hidden,i,v,verify):
    flags=(['--screen-only'] if hidden else [])+(['--verify'] if verify else [])
    res=subprocess.run([str(bins/('surface-'+v)),str(project),mode,str(w),str(h),'360',*flags],env=env,check=True,text=True,stdout=subprocess.PIPE)
    row=json.loads(res.stdout.strip().splitlines()[-1])
    assert row['camera_frames']==(0 if hidden else 390) and row['frames']==360
    assert row['screen_only']==hidden and row['verified']==verify
    row.update(pair=i,variant=v)
    with dest.open('a') as f:print(json.dumps(row,separators=(',',':')),file=f)
    samples.append(row)
    return row
jobs=[]
for mode in ['bgra','nv12']:
    for w,h in [(1920,1080),(3840,2160)]:
        for hidden in [False,True]:
            if hidden and not (mode=='bgra' and w==3840):continue
            for i in range(1,(12 if mode=='bgra' and w==3840 and not hidden else 6)+1):
                jobs.append((mode,w,h,hidden,i))
rng.shuffle(jobs)
for mode,w,h,hidden,i in jobs:
    for v in (variants if i%2 else variants[::-1]):
        run(mode,w,h,hidden,i,v,False)
    print('timed',mode,w,hidden,i,flush=True)
for mode in ['bgra','nv12']:
    for w,h in [(1920,1080),(3840,2160)]:
        for hidden in [False,True]:
            a,b=[run(mode,w,h,hidden,0,v,True) for v in variants]
            assert a['frame_hashes']==b['frame_hashes'] and len(a['frame_hashes'])==390
            print('verified',mode,w,hidden,390,flush=True)
