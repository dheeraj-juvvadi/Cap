"""Run from any working directory with Python 3.9+. No graphics hardware needed."""
from pathlib import Path
from collections import Counter,defaultdict
import json
root=Path(__file__).resolve().parent
def load(stem):
    return [json.loads(l) for l in (root/(stem+'.jsonl')).read_text().splitlines()]
for host in ('original-warp22','original-warp25','original-m1'):
    data=load(host)
    assert len(data)==492
    assert all(r['outside']==0 for r in data)
    print(host)
    for case in ([100.25,90.75],[-8.5,52],[260.25,210.25],[322,40]):
        of=[r for r in data if r['case']==case]
        covered=[r for r in of if r['compare']=='screen vs full']
        diffs=[r for r in of if r['compare']=='full vs bounded']
        assert len(covered)==3 and len(diffs)==21
        assert all(r['changed']>0 for r in covered)
        assert all(r['changed']==0 for r in of if r['compare'] in ['full vs full','full vs aligned','restore'])
        if host!='original-warp22':assert all(r['changed']==0 for r in diffs)
        print('  ',case,'scissor xywh',covered[0]['rect'],'support xyxy (inclusive)',covered[0]['bbox'],'counts',dict(Counter(r['changed'] for r in diffs)),'max channel error',max(r['max'] for r in diffs))
for host in ('edges-warp22','edges-m1'):
    data=load(host)
    assert len(data)==3*8*50
    # 'outside' is measured against the original rect, including for deliberately
    # expanded probes. 'edges' and 'bound' use the actual rectangle for each draw.
    assert all(r['outside']==0 for r in data if r['compare']!='edges')
    for r in data:
        if r['compare']!='edges': continue
        assert r['edges'][4]==0 and sum(r['edges'])==r['changed']
        if all(v%2==0 for v in r['bound']): assert r['changed']==0
        x,y,right,bottom=r['bound']
        assert all(x<=i<right and y<=j<bottom and (i in (x,right-1) or j in (y,bottom-1)) for i,j,*_ in r['examples'])
    assert all(r['changed']==0 for r in data if r['compare'] not in ('edges','black vs camera','screen vs full'))
    print(host)
    for case in ([100.25,90.75,100],[100.25,90.75,0]):
        sample=[r for r in data if r['compare']=='edges' and r['case']==case]
        assert len(sample)==3*16
        for mask in range(16):
            group=[r for r in sample if r['sample']==mask]
            assert len(group)==3
            r=group[0]
            print('  ',case,mask,'xyxy (exclusive)',r['bound'],'changes',[q['changed'] for q in group],'first L/T/R/B/interior',r['edges'])
            assert all(sum(q['edges'])==q['changed'] and len(q['examples'])==q['changed'] for q in group)
            if host=='edges-m1' or mask==(3 if case[2]>0 else 12):assert all(q['changed']==0 for q in group)
exits=defaultdict(list)
for row in load('exits'):
    exits[row['dataset'],row['mode']].append(row['exit'])
for (test,mode),codes in sorted(exits.items()):
    print(test,mode,'failed',sum(bool(c) for c in codes),'of',len(codes))
    if test!='original-warp22':assert not any(codes)
