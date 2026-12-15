"""Check that each possible order ran twice and compare per-process means."""
from collections import Counter,defaultdict
from pathlib import Path
from statistics import median
from itertools import permutations
import sys,json
root=Path(__file__).resolve().parent
runs=defaultdict(list)
variants=['before','original','after']
for line in (root/'triples.jsonl').read_text().splitlines():
    v=json.loads(line)
    runs[v['trial']].append(v)
    assert len(v['times_ms'])==360 and v['warmup']==30 and v['camera_frames']==390
    assert abs(v['mean_ms']-sum(v['times_ms'])/360)<1e-7
    assert v['output']==[3328,2160]
    active={int(k.rsplit('P',1)[-1]):n for k,n in v['residency'].items() if not k.endswith('/OFF')}
    assert abs(v['state']-sum(k*n for k,n in active.items())/sum(active.values()))<1e-8
assert Counter(tuple(v['variant'] for v in g) for g in runs.values())==Counter(list(permutations(variants))*2)
assert all(v['order']==[x['variant'] for x in g] for g in runs.values() for v in g)
def values(k,variant):
    return [next(r[k] for r in g if r['variant']==variant) for g in runs.values()]
for key in ['mean_ms','p95_ms','state']:
    for v in variants:
        data=values(key,v)
        print(key,v,'median, range',round(median(data),4),round(min(data),4),round(max(data),4))
for x,y in [('before','original'),('before','after'),('original','after')]:
    a,b=values('mean_ms',x),values('mean_ms',y)
    print(x,'to',y,round((median(b)/median(a)-1)*100,2),'%',sum(i<j for i,j in zip(b,a)),'of',len(b),'faster')
print('Asleep at start/end',Counter(tuple(r['asleep']) for g in runs.values() for r in g))
draws=defaultdict(list)
for line in (root/'draw.jsonl').read_text().splitlines():
    row=json.loads(line)
    assert row['verified_bytes']==row['output'][0]*row['output'][1]*4
    draws[row['case'],row['output'][0]].append(row)
for name,group in draws.items():
    assert len(group)==3 and all(row['pairs']==21 for row in group)
    a,b=[[x for row in group for x in row[key]] for key in ('before_samples','after_samples')]
    assert len(a)==len(b)==63
    wins=sum(x>y for x,y in zip(a,b))
    assert wins==sum(row['faster_pairs'] for row in group)
    print(name,group[0]['scissor'],round(median(a),4),round(median(b),4),wins,'of',len(a),'faster')
