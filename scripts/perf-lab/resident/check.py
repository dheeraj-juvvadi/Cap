"""Recalculate peak memory and elapsed time, including startup of the editor core."""
import json, hashlib
from statistics import median
from pathlib import Path
root=Path(__file__).resolve().parent
assert __debug__
for path,sha in json.loads((root/'manifest.json').read_text()).items():
    assert hashlib.sha256((root/path).read_bytes()).hexdigest()==sha
rows=[json.loads(line) for line in (root/'samples.jsonl').read_text().splitlines()]
assert len(rows)==24
for case in ['repeat','music']:
    data=[r for r in rows if r['case']==case]
    assert len(data)==12
    for pair in range(1,7):
        ab=[r for r in data if r['pair']==pair]
        a,b=ab
        assert [r['side'] for r in ab]==(['before','after'] if pair%2 else ['after','before'])
        assert a['samples']==b['samples'] and len(a['samples'])==2 and min(a['samples'])>1198*48000
        for row in ab:
            assert row['frames']==300 and row['audio']['samples']==480000 and row['video']['count']==300
            assert row['streaming']==(row['side']=='after')
            assert row['replacing']==(case=='repeat') and row['overlay_count']==int(case=='music')
            assert row['ready_mib']<=row['finish_mib']<=row['peak_mib']
            assert 0<row['prepare_ms']<=row['first_ms']<=row['total_ms']
        assert a['video']==b['video'] and a['audio']['timing']==b['audio']['timing']
        if case=='repeat':assert a['audio']==b['audio']
    print(case)
    for metric in ['ready_mib','peak_mib','prepare_ms','first_ms','total_ms','cpu_ms']:
        before,after=([r[metric] for r in data if r['side']==side] for side in ('before','after'))
        x=median(before)
        y=median(after)
        print(f"  {metric} {x:.3f} → {y:.3f}, {(y/x-1)*100:+.1f}%, {sum(b<a for a,b in zip(before,after))}/6 lower")
    matches=sum(data[i]['audio']['digest']==data[i+1]['audio']['digest'] for i in range(0,len(data),2))
    print(f"  6/6 pairs matched on video and timestamps, {matches}/6 matched on decoded PCM")
