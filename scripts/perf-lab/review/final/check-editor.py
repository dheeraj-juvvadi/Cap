from pathlib import Path
from statistics import median
import json,math
here=Path(__file__).parent
samples=[json.loads(line) for line in (here/'editor.jsonl').read_text().splitlines()]
summary=json.loads((here/'editor-summary.json').read_text())
assert len(samples)==24
for row in summary:
    quality=row['quality']
    group=[r for r in samples if r['quality']==quality]
    assert all(r['counts']['submitted']==r['target']==360 for r in group)
    print(quality)
    sides=['before','after']
    for side in sides:
        runs=[r for r in group if r['variant']==side]
        assert [r['pair'] for r in runs]==list(range(1,7))
        for name,count in row['sum_counts'][side].items():
            assert count==sum(r['counts'][name] for r in runs)
        print(side,row['sum_counts'][side])
    for name in ('render_avg_ms','render_p95_ms','callback_p95_ms','cpu_s','cpu_percent','fps'):
        a,b=[[r[name] for r in group if r['variant']==side] for side in sides]
        assert median(a)==row[name]['before'] and median(b)==row[name]['after']
        assert sum(x>y for x,y in zip(a,b))==row[name]['lower']
        assert math.isclose(100*(median(b)/median(a)-1),row[name]['change_pct'])
        print(name,round(median(a),4),round(median(b),4),row[name]['lower'],'of 6 lower')
