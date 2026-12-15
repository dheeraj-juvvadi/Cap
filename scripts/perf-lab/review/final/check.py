import json,sys,statistics,math
from collections import defaultdict
d=defaultdict(lambda:defaultdict(dict))
for l in open(sys.argv[1]):
    r=json.loads(l)
    assert len(r['times_ms'])==360 and r['frames']==360 and r['warmup']==30
    assert math.isclose(statistics.mean(r['times_ms']),r['mean_ms'])
    assert math.isclose(sorted(r['times_ms'])[341],r['p95_ms'])
    group=d[r['mode'],tuple(r['output']),r['screen_only']][r['pair']]
    assert r['variant'] not in group
    group[r['variant']]=r
matched=0
print('mode, dims, screen only, pairs, means, change, wins, p95, p95 wins')
for name,x in sorted(d.items()):
    if 0 in x:
        a,b=x.pop(0).values()
        assert a['frame_hashes']==b['frame_hashes'] and a['verified'] and b['verified']
        matched+=len(a['frame_hashes'])
    if not x: continue
    pairs=[(p['before'],p['after']) for p in x.values() if len(p)==2]
    if not pairs:continue
    args=[]
    for key in ('mean_ms','p95_ms'):
        a,b=[statistics.median(p[j][key] for p in pairs) for j in range(2)]
        args.append((round(a,3),round(b,3),round(100*(b/a-1),2),sum(a[key]>b[key] for a,b in pairs)))
    print(*name,len(pairs),*args)
print('Matched output hashes:',matched)
if '--check' in sys.argv:assert matched==3120 and sum(len(p) for p in d.values())==36
