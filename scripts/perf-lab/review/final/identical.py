"""Independent process pairs using the exact same executable and arguments twice."""
from pathlib import Path
from collections import defaultdict
from statistics import median,correlation
import hashlib,json,random,sys,os,subprocess
if len(sys.argv)==4:
    from power_states import Gpu
    exe,fixture,output=map(lambda p:Path(p).resolve(),sys.argv[1:])
    assert not output.exists()
    gpu=Gpu()
    env=dict(os.environ,DYLD_LIBRARY_PATH=str(Path('target/native-deps/lib').resolve()))
    flips=[True,False]*8
    random.Random(5528).shuffle(flips)
    digest=hashlib.sha256(exe.read_bytes()).hexdigest()
    for i,flip in enumerate(flips,1):
        for label in (['X','Y'] if flip else ['Y','X']):
            assert hashlib.sha256(exe.read_bytes()).hexdigest()==digest
            a=gpu.sample()
            result=subprocess.run([str(exe),str(fixture),'bgra','3840','2160','360'],env=env,text=True,stdout=subprocess.PIPE,check=True)
            b=gpu.sample()
            d=json.loads(result.stdout.strip().splitlines()[-1])
            deltas={k:b[k]-a[k] for k in a}
            active={int(k.rsplit('P',1)[-1]):n for k,n in deltas.items() if not k.endswith('/OFF')}
            d.update(trial=i,label=label,sha256=digest,residency=deltas,state=sum(k*n for k,n in active.items())/sum(active.values()))
            with output.open('a') as f:print(json.dumps(d,separators=(',',':')),file=f)
        print('Finished pair',i,flush=True)
else:
    output=Path(sys.argv[1])
rows=[json.loads(line) for line in output.read_text().splitlines()]
assert len(rows)==32 and len(set(r['sha256'] for r in rows))==1
pairs=defaultdict(dict)
for r in rows:
    assert r['frames']==360 and r['output']==[3328,2160] and r['camera_frames']==390
    assert abs(sum(r['times_ms'])/360-r['mean_ms'])<1e-7
    pairs[r['trial']][r['label']]=r
assert len(pairs)==16 and sum(list(g)==['X','Y'] for g in pairs.values())==8
x,y=[[g[k]['mean_ms'] for g in pairs.values()] for k in ['X','Y']]
pct=[(b/a-1)*100 for a,b in zip(x,y)]
print('SHA-256',rows[0]['sha256'])
print('Median means, X and Y',median(x),median(y),'Y faster',sum(v<0 for v in pct))
print('Range, %',min(pct),max(pct),'median absolute %',median(map(abs,pct)))
print('Slowest to fastest run ratio',max(x+y)/min(x+y))
print('Correlation between state and elapsed',correlation([r['state'] for r in rows],[r['mean_ms'] for r in rows]))
for t,g in pairs.items():
    print(t,*[(k, round(row['mean_ms'],3), round(row['state'],2)) for k,row in g.items()])
