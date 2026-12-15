"""Recompute wall and Metal phase times. Input is the unpacked combined traces or the raw output directory."""
from statistics import median,mean,correlation
from pathlib import Path
from collections import defaultdict
import sys,json,math,gzip
root=Path(sys.argv[1])
if root.is_dir():
    data=[json.load(gzip.open(p)) for p in sorted(root.glob('*.json.gz'))]
else:
    data=list(map(json.loads,root.read_text().splitlines()))
groups=defaultdict(lambda:defaultdict(dict))
pstates=defaultdict(list)
slices=defaultdict(list)
def state(rows):
    # Process-external GPU counters, aggregated over the whole machine.
    active=[sum(n) for n in zip(*rows)]
    return sum((i+1)*v for i,v in enumerate(active))/sum(active)
for d in data:
    rows=d['rows']
    pair=d['pair']
    name=d['label']
    assert all(r[4]==1 and r[5]>0 and r[9]>0 for r in rows)
    assert all(r[3]==0 for r in rows if not r[2] or d['screen'] or name=='same-draw')
    if d['verify']:
        assert d['hashes'][::2]==d['hashes'][1::2] and len(d['hashes'])==len(rows)
        print('Exact visible BGRA hash matches',len(rows)//2)
        continue
    step=30
    assert len(rows)==len(d['states'])*step
    for bound in [0,1]:
        sample=[row for row in rows if row[2]==bound and row[0]>=d['warmup']]
        if not sample:continue
        assert len(sample)==d['n'] and [x[0] for x in sample]==list(range(d['warmup'],d['warmup']+d['n']))
        if d['plan'] in ('pair','sham'):
            assert sum(r[1] for r in sample)==len(sample)//2
        used=[r[1] for r in d['states'] if r[0]>(len(rows)-len(sample)*(2 if d['plan'] in ('pair','sham') else 1))]
        metric={'wall':mean(r[5] for r in sample)/1e6,
                'gpu':mean(r[9] for r in sample)/1e6,
                'return':mean(r[11] for r in sample)/1e6,
                'other':mean(r[5]-r[9]-r[11] for r in sample)/1e6,
                'state':state(used),'p95':sorted(r[5]/1e6 for r in sample)[math.ceil(d['n']*.95)-1],
                'over':sum(r[5]>1e9/60 for r in sample)}
        assert bound not in groups[name][pair]
        groups[name][pair][bound]=metric
        if name in ('sustained','sustained-screen'):
            pstates[name,bound].append((metric['state'],metric['gpu'],metric['wall']))
            for stop,block in d['states'][1:]:
                batch=rows[stop-step:stop]
                slices[name,bound].append((state([block]),mean(r[9] for r in batch)/1e6,mean(r[5] for r in batch)/1e6))
for name in sorted(groups):
    pairs=[p for i,p in sorted(groups[name].items()) if len(p)==2]
    if not pairs:continue
    print(name,len(pairs),'pairs')
    for k in ('wall','gpu','return','other','state','p95','over'):
        a,b=[median(pair[side][k] for pair in pairs) for side in [0,1]]
        wins=sum(p[1][k]<p[0][k] for p in pairs)
        print(f'  {k:<8} {a:.3f} -> {b:.3f} ({(b/a-1)*100:+.2f}%, lower {wins}/{len(pairs)})' if a else f'  {k:<8} {a} -> {b}')
    if name=='sustained':
        for i,p in sorted(groups[name].items()):
            if len(p)==2:
                print(f"  {i:02d} "+' '.join('%s %.3f/%.3f'%(k,p[0][k],p[1][k]) for k in ('wall','gpu','return','state')))
for key,rows in sorted(pstates.items()):
    if len(rows)<3:continue
    print(key, 'state vs GPU (run, 30-frame block)', round(correlation(*zip(*[(r[0],r[1]) for r in rows])),3),round(correlation(*zip(*[(r[0],r[1]) for r in slices[key]])),3))
if '--check' in sys.argv:
    expected={'within-frame':10,'same-draw':6,'full-size':6,'within-frame-screen':6,'sustained':12,'sustained-screen':6,'paced':6}
    assert {k:len(v) for k,v in groups.items()}==expected
    assert all(len(p)==2 for g in groups.values() for p in g.values())
    assert len(data)==77
