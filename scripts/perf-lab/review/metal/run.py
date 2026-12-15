"""Paired and sustained tests, with separate CPU and GPU phase times."""
from pathlib import Path
from statistics import mean,median
from power_states import Gpu
import os,sys,subprocess,json,math,random,time,collections,gzip,hashlib
here=Path(__file__).resolve().parent
native=here/'native'
exe=native/'target/debug/examples/metal-timestamps'
fixture=Path(sys.argv[1]).resolve()
out=here/sys.argv[2]
out.mkdir(exist_ok=False)
gpu=Gpu()
quick='--quick' in sys.argv
seed=5515
rng=random.Random(seed)
def run(label,plan,pair,*,scale=3840,screen=False,pace=False,verify=False):
    n=60 if quick else 360
    warmup=30
    name=f'{label}-{pair:02d}-{plan}'
    cmd=[str(exe),str(fixture),'bgra',str(scale),str(scale*9//16),str(n)]
    if pace:cmd+=['--paced']
    if screen:cmd+=['--screen-only']
    if verify:cmd+=['--verify']
    env=dict(os.environ,LAB_PLAN=plan,LAB_SEED=str(seed+pair),DYLD_LIBRARY_PATH=str(native/'target/native-deps/lib'))
    chunks=[]
    frames,commands,signals={},{},collections.defaultdict(list)
    prev = gpu.sample()
    txt=[]
    with (out/(name+'.stdout')).open('w') as f:
        child = subprocess.Popen(cmd,cwd=native,env=env,stdout=f,stderr=subprocess.PIPE,text=True)
        for line in child.stderr:
            toks=line.split()
            if not toks or toks[0] not in ('FRAME','GPU','CPU'):
                txt.append(line)
                continue
            i=int(toks[1])
            if toks[0]=='FRAME':
                frames[i]=list(map(int,toks[2:]))
                if len(frames)%30==0:
                    now=gpu.sample()
                    active={int(k.rsplit('P',1)[-1]):now[k]-prev[k] for k in prev if not k.endswith('/OFF')}
                    chunks.append([len(frames),[active[k] for k in sorted(active)]])
                    prev=now
            elif toks[0]=='GPU': signals[i].append(list(map(int,toks[2:])))
            else:commands[i]=list(map(int,toks[2:]))
        status=child.wait()
        (out/(name+'.log')).write_text(''.join(txt))
        if status:raise RuntimeError((name,status,''.join(txt)[-800:]))
    summary=json.loads((out/(name+'.stdout')).read_text().strip().splitlines()[-1])
    passes=2 if plan in ('pair','sham') else 1
    assert len(frames)==len(commands)==(n+warmup)*passes, (name,len(frames),len(commands))
    assert summary['camera_frames']==(0 if screen else n+warmup)
    if verify:
        hashes=summary['frame_hashes']
        assert len(hashes)==(n+warmup)*2
        assert hashes[::2]==hashes[1::2], 'hash mismatch'
    rows=[]
    for i,(frame,pos,variant,count,start,end,elapsed) in frames.items():
        t0,t1,t2=commands[i]
        if not signals[i]:raise RuntimeError(('missing command buffer',i))
        last=max(signals[i],key=lambda s:s[0])
        _,gs,ge,complete=last
        assert gs>0 and ge>=gs and abs(gs-t0)<1e9,(i,t0,gs,ge)
        assert (count==0 or variant and plan!='sham'),(i,variant,count)
        rows.append([frame,pos,variant,count,len(signals[i]),elapsed,t0-start,t1-t0,gs-t0,ge-gs,complete-ge,t2-ge])
    data=dict(name=name,label=label,plan=plan,pair=pair,n=n,warmup=warmup,output=summary['output'],screen=screen,pace=pace,verify=verify,camera=summary['camera_frames'],hashes=summary['frame_hashes'],states=chunks,columns=['frame','pos','bounded_label','scissors','commands','elapsed','cpu_before_submit','submit','gpu_start_delay','gpu','completion_delay','return_delay'],rows=rows)
    with gzip.open(out/(name+'.json.gz'),'wt') as f:
        json.dump(data,f,separators=(',',':'))
    summary=[]
    for variant in [0,1]:
        sample=[row for row in rows if row[0]>=warmup and row[2]==variant]
        if not sample:continue
        assert len(sample)==n
        summary.append(dict(v=variant,count=mean(r[3] for r in sample),wall=round(mean(r[5] for r in sample)/1e6,4),gpu=round(mean(r[9] for r in sample)/1e6,4),wait=round(mean(r[11] for r in sample)/1e6,4)))
    print(name,summary,flush=True)
def add(cases,label,pairs,mode,**kwargs):
    if quick:pairs=1
    for i in range(pairs):
        order=[mode] if mode else (['full','clip'] if i%2==0 else ['clip','full'])
        cases.append([(label,m,i+1,kwargs) for m in order])
cases=[]
add(cases,'sustained',12,None)
add(cases,'sustained-screen',6,None,screen=True)
add(cases,'within-frame',10,'pair')
add(cases,'same-draw',6,'sham')
add(cases,'within-frame-screen',6,'pair',screen=True)
add(cases,'full-size',6,'pair',scale=1920)
add(cases,'paced',6,None,pace=True)
rng.shuffle(cases)
(out/'order.json').write_text(json.dumps(cases,indent=1)+'\n')
run('verify','pair',0,verify=True)
for group in cases:
    for label,plan,i,opts in group:run(label,plan,i,**opts)
