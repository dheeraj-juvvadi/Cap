"""Recalculate medians from the individual opens and check pair order, controls and read counts."""
import csv
import json
import hashlib
from pathlib import Path
from statistics import median
from math import isclose

root=Path(__file__).resolve().parent
assert __debug__
for name,digest in json.loads((root/'manifest.json').read_text()).items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,name

def read(name):
    with (root/name).open(newline='') as f:
        return list(csv.DictReader(f))

def report(name,x,y):
    assert len(x)==len(y) and min(x)>0 and min(y)>0
    a,b=median(x),median(y)
    print(f"{name:30s} {a:10.3f} → {b:10.3f} ({(b/a-1)*100:+.2f}%), lower in {sum(i>j for i,j in zip(x,y))}/{len(x)} pairs")

for label in ('ultra30','ultra10'):
    samples=read(label+'-samples.csv')
    pairs=read(label+'-pairs.csv')
    assert len(samples)==72 and len(pairs)==24
    assert set(r['fixture'] for r in samples)=={label,'baseline'}
    for offset,case in enumerate((label,'baseline')):
        blocks=[r for r in pairs if r['fixture']==case]
        for i in range(1,7):
            selected=[r for r in blocks if int(r['pair'])==i]
            assert [r['version'] for r in selected]==(['base','head'] if (i+offset)%2 else ['head','base'])
            for process in selected:
                runs=[r for r in samples if all(r[k]==process[k] for k in ('fixture','pair','version'))]
                assert len(runs)==3 and len({r['run'] for r in runs})==3
                for r in runs:
                    assert isclose(float(r['startup_ms'])+float(r['preview_ms']),float(r['time_to_frame_ms']),abs_tol=0.01)
                for metric in ('startup_ms','preview_ms','time_to_frame_ms'):
                    assert isclose(median(float(row[metric]) for row in runs),float(process[metric]),abs_tol=0.01)
        print(label,case)
        for metric in ('startup_ms','preview_ms','time_to_frame_ms','index_ms'):
            report(metric,*([float(r[metric]) for r in blocks if r['version']==s] for s in ('base','head')))
    before,after=[row for row in read('reads.csv') if row['fixture']==label]
    assert before['version']=='before' and before['indexed']=='false'
    assert after['version']=='after' and after['indexed']=='true'
    assert before['key_count']==after['key_count'] and before['file_bytes']==after['file_bytes']
    for row in (before,after):
        assert int(row['ffmpeg_bytes'])+int(row['direct_bytes'])==int(row['total_bytes'])
    print('Logical bytes',before['total_bytes'],'→',after['total_bytes'],'for',before['key_count'],'equal keyframes')
