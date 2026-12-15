"""Recompute the distinct input IDs reaching each stage of the GPUI camera window."""
import math,sys,json,statistics as stats
from pathlib import Path
from collections import defaultdict
root=Path(__file__).resolve().parent
def load(name):
    return [json.loads(l) for l in (root/(name+'.jsonl')).read_text().splitlines()]
for host in sys.argv[1:] or [h for h in ['driven','hosted','hosted-apple','m1'] if (root/(h+'.jsonl')).is_file()]:
    results=load(host)
    events={log['name']:log['events'] for log in load(host+'-events')}
    if host=='m1':
        display=load('m1-display')
        assert len(results)==len(display)==13
        assert all(x['active_start'] and x['active_end'] for x in display)
        assert {r['name'] for r in display}=={r['name'] for r in results}
    assert len(results)==len(events) and len([r for r in results if r['pressure']])==1
    summary=defaultdict(list)
    for row in results:
        label=row['name']
        hz=row['hz']
        delivered=defaultdict(set)
        counts=defaultdict(int)
        presented={}
        included=set(range(hz,row['n']-hz//2))
        for line in events[label]:
            words=line.split()
            key=words[0]
            counts[key]+=1
            if key in ('finished','use_pool','acquire_error'):continue
            i=int(words[1])
            if i in included:delivered[key].add(i)
            if key=='present' and float(words[2])>0:
                presented[i]=min(presented.get(i,1e99),float(words[2]))
        row['shown_all']=len(presented)
        assert counts['finished']==1 and counts['source']==row['n']
        assert counts['acquire_error']==row['acquire_errors'] and counts['failed']==row['failed_all']
        assert (row['side']=='after')==bool(counts['use_pool'])
        for key in ('source','arrival','converted','present','draw','source_backlog','worker_backlog','failed'):
            assert len(delivered[key])==row[key],(row['name'],key)
        assert delivered['present']<=delivered['draw']<=delivered['paint']<=delivered['converted']<=delivered['arrival']<=delivered['source']
        assert sorted(included-set(presented))==row['missing']
        assert len(included-set(row['missing']))==row['positive_present']
        times=sorted(presented[i] for i in included.intersection(presented))
        gaps=sorted((b-a)*1000 for a,b in zip(times,times[1:]))
        if gaps:
            assert abs(row['p95_ms']-gaps[math.ceil(len(gaps)*.95)-1])<.001
            assert row['later_than_1_5_intervals']==sum(round(x*1e6)*hz>1_500_000_000 for x in gaps)
        if row['pressure']:
            assert counts['acquire_error']>0 and counts['failed']>=counts['acquire_error']
            draw_after=[i for i in delivered['draw'] if i>=90]
            assert draw_after and max(draw_after)>=row['n']-hz//2-2
            errors=[l for l in events[label] if l.startswith('acquire_error ')]
            assert all(e=='acquire_error -6689' for e in errors)
            print(host,'induced pressure',len(errors),'threshold returns. First draw after release',min(draw_after))
            if presented:
                assert max(presented)>=row['n']-2
                print('First positive-time presentation after release',min(i for i in presented if i>=90))
            else:
                print('No positive presentation timestamps. Visibility cannot be inferred.')
        else:
            summary[row['w'],hz,row['side']].append(row)
    print(host,'w, fps, variant, runs, eligible, reached window, converted, sent for drawing, unique presented, acquisition failures (all), median per-run p95 gap ms, gaps > 1.5 intervals')
    for group,rows in sorted(summary.items()):
        metrics=[sum(r[k] for r in rows) for k in ('eligible','arrival','converted','draw','positive_present','acquire_errors')]
        gaps=[r['p95_ms'] for r in rows if r['p95_ms'] is not None]
        print(*group,len(rows),*metrics,round(stats.median(gaps),3) if gaps else 'n/a',sum(r['later_than_1_5_intervals'] for r in rows),'including startup and end',sum(r['shown_all'] for r in rows),'/',sum(r['n'] for r in rows))
