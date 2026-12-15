"""All six process orders twice. Each invocation uses the same fixture and 360 measured frames."""
from pathlib import Path
from power_states import Gpu
import ctypes,itertools,json,os,random,subprocess,sys
bins,project,out=map(lambda s:Path(s).resolve(),sys.argv[1:4])
assert not out.exists()
cg=ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
def asleep():
    return bool(cg.CGDisplayIsAsleep(cg.CGMainDisplayID()))
g=Gpu()
orders=list(itertools.permutations(['before','original','after']))*2
random.Random(5515).shuffle(orders)
env=dict(os.environ,DYLD_LIBRARY_PATH=str(Path('target/native-deps/lib').resolve()))
for i,order in enumerate(orders,1):
    metrics={}
    for v in order:
        setup=asleep()
        a=g.sample()
        result=subprocess.run([str(bins/('surface-'+v)),str(project),'bgra','3840','2160','360'],env=env,check=True,text=True,stdout=subprocess.PIPE)
        b=g.sample()
        data=json.loads(result.stdout.strip().splitlines()[-1])
        assert data['camera_frames']==390 and data['output']==[3328,2160] and not data['verified']
        diff={k:b[k]-a[k] for k in a}
        active={int(k.rsplit('P',1)[-1]):x for k,x in diff.items() if not k.endswith('/OFF')}
        state=sum(k*x for k,x in active.items())/sum(active.values())
        data.update(trial=i,variant=v,order=order,state=state,residency=diff,asleep=[setup,asleep()])
        with out.open('a') as f: print(json.dumps(data,separators=(',',':')),file=f)
        metrics[v]=(round(data['mean_ms'],3),round(state,2))
    print(i,metrics,flush=True)
