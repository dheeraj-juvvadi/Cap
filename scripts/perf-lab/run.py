"""Compare distinct scene IDs and nonzero MTLDrawable presentation timestamps."""
import sys, subprocess, tempfile, os, json, collections, statistics, math
from pathlib import Path
out=Path(os.environ['RUNNER_TEMP'])/'preview'
out.mkdir(exist_ok=True)
bins=Path(sys.argv[1])
def run(side,w,h,hz,n,i,pressure=False):
    name=f'{w}-{hz}-{i}-{side}'
    log=out/(name+'.log')
    with tempfile.TemporaryDirectory() as td:
        profile=Path(td)/'profile'
        for folder in (profile,profile/'logs',profile/'recordings'):
            folder.mkdir()
        env=dict(os.environ,CAP_GPUI_APP_DATA_DIR=str(profile),CAP_GPUI_RECORDINGS_DIR=str(profile/'recordings'),CAP_GPUI_LOG_DIR=str(profile/'logs'),CAP_GPUI_NO_MENUS='1',CAP_GPUI_NO_TRAY='1',CAP_GPUI_MUTE_AUDIO='1',DYLD_LIBRARY_PATH=str(Path('target/native-deps/lib').resolve())+':'+str(Path('target/native-deps/onnxruntime/lib').resolve()))
        if pressure:env['LAB_EXHAUST']='1'
        with log.open('w') as f:
            p=subprocess.run([str(bins/('gpui-'+side)),str(w),str(h),str(hz),str(n)],env=env,stdout=f,stderr=f,timeout=45+n/hz)
    raw=log.read_text(errors='replace')
    if p.returncode or 'CAM finished' not in raw:
        print(raw[-2100:]);raise RuntimeError((name,p.returncode))
    counters=collections.defaultdict(list)
    total=set(range(hz,n-hz//2))
    visible={}
    for line in raw.splitlines():
        if not line.startswith('CAM '): continue
        row=line.split()
        if len(row)<3 or row[1]=='acquire_error': continue
        key=row[1]
        num=int(row[2])
        counters[key].append(num)
        if key=='present' and float(row[3])>0 and num in total:
            visible[num]=min(visible.get(num,1e12),float(row[3]))
    stats=dict(name=name,side=side,w=w,h=h,hz=hz,n=n,pressure=pressure,eligible=len(total),pool=raw.count('CAM use_pool'),acquire_errors=raw.count('CAM acquire_error'),failed_all=len(counters['failed']))
    for key in ('source','source_backlog','arrival','worker_backlog','converted','draw','present','failed'):
        stats[key]=len(total.intersection(counters[key]))
    seq=sorted(visible.values())
    times=sorted([(b-a)*1000 for a,b in zip(seq,seq[1:])])
    stats.update(positive_present=len(visible),missing=sorted(total-set(visible)),p95_ms=round(times[math.ceil(len(times)*0.95)-1],3) if times else None,max_ms=round(max(times),3) if times else None,later_than_1_5_intervals=sum(t>1500/hz for t in times))
    print({k:v for k,v in stats.items() if k!='missing'},flush=True)
    with (out/'summary.jsonl').open('a') as f:
        print(json.dumps(stats),file=f)
    assert stats['source']==len(total) and stats['converted'] and stats['draw']
    if side=='after':
        assert stats['pool'] and (not pressure or stats['acquire_errors']>0)
    return stats
run('after',1920,1080,30,150,'positive',True)
for i in range(4):
    cases=[(1920,1080,30),(3840,2160,30),(1920,1080,60)]
    for w,h,hz in (cases if i%2==0 else cases[::-1]):
        for side in (['before','after'] if i%2==0 else ['after','before']):
            run(side,w,h,hz,hz*12,i)
