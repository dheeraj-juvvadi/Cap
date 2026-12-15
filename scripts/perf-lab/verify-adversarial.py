"""Audit a completed adversarial run using only its two JSONL reports."""
import argparse, json, math, re
from pathlib import Path

BASE=['warm','replace','system','rename','unused','tail','missing','failed','absent','swapped','last',
      'studio','retimed','cancel','cancel-last','pre-cancel','appeared','turbo','retry']
EXTRA=['identity','closed','late-tail','late-preserve','late-edit']
DESKTOP=['synthetic','pending','managed','managed-stale']
SINGLE={'replace','system','rename','unused','tail','failed','absent','identity','synthetic','pending'}
NEVER={'closed','retimed','swapped','managed','managed-stale','managed-remux'}
STOP={'tail','missing','pre-cancel','cancel','cancel-last','appeared','late-tail','late-preserve'}


def records(root,name):
    return [json.loads(line) for line in (root/name).read_text(encoding='utf-8').splitlines() if line.strip()]


def verify(root,cases):
    rows=records(root,'raw.jsonl')
    checks=records(root,'checks.jsonl')
    assert [item['case'] for item in checks]==cases, [x['case'] for x in checks]
    assert len(rows)==len(cases)*2
    pairs=[]
    for i,mode in enumerate(cases):
        a,b=rows[2*i:2*i+2]
        check=checks[i]
        assert a['case']==b['case']==mode
        assert not a['with_hint'] and b['with_hint']
        assert a['reused']==(None if mode in ('missing','pre-cancel') else 0),(mode,a)
        assert b['reused']==check['adopted']
        if mode in ('missing','pre-cancel'):
            assert b['reused'] is None,(mode,b)
        else:
            assert b['reused']==(0 if mode in NEVER else 1 if mode in SINGLE else 2),(mode,b)
        changing=mode.startswith('late-')
        for r in (a,b):
            assert r.get('changed_during_export',False)==changing
            if r['outcome']!='ok':
                assert 'audio' not in r and 'video' not in r
                continue
            assert r['callbacks']>=60
            assert r['video']['count']==60 and r['audio']['ticks'] in (96000,96256)
            for kind in ['video','audio']:
                assert r[kind]['count']>0 and r[kind]['ticks']>0
                assert all(re.fullmatch('[0-9a-f]{64}',r[kind][k]) for k in ('timing','frames'))
        if mode=='late-edit':
            assert a['outcome']==check['plain_outcome']=='ok' and b['outcome']==check['outcome']=='source-changed'
        elif mode in STOP:
            assert a['outcome']==b['outcome']==check['outcome']==mode
        else:
            assert a['outcome']==b['outcome']==check['outcome']=='ok'
            assert a['video']==b['video'] and check['video_equal']
            assert a['audio']['timing']==b['audio']['timing']
            assert a['audio']['count']==b['audio']['count']
            assert (a['audio']==b['audio'])==check['pcm_equal']
            assert check.get('expected_silence',False)==(mode=='retimed')
            if check['pcm_equal']:
                assert check['peak']==0 and check['sdr_db'] is None
            else:
                assert 0<check['peak']<0.01 and math.isfinite(check['sdr_db']) and check['sdr_db']>45
            if mode in {'replace','rename','system','managed-stale'} and 'warm' in cases[:i]:
                assert check['mutated_peak_vs_clean']>0.03
            pairs.append(check)
    total=sum(1 for r in rows if r['outcome']=='ok')
    return dict(cases=len(cases),executions=len(rows),completed=total,
                rejected_or_cancelled=len(rows)-total,compared_outputs=len(pairs),
                matching_video_and_timing=len(pairs),matching_pcm=sum(c['pcm_equal'] for c in pairs),
                pcm_difference_cases=[c['case'] for c in pairs if not c['pcm_equal']],
                adopted_tracks=sum(c['adopted'] or 0 for c in checks))


if __name__=='__main__':
    assert __debug__
    parser=argparse.ArgumentParser()
    parser.add_argument('results',type=Path)
    parser.add_argument('--desktop',action='store_true')
    parser.add_argument('--early',action='store_true')
    parser.add_argument('--cases',nargs='+')
    a=parser.parse_args()
    selected=a.cases or (BASE+([] if a.early else EXTRA)+(DESKTOP if a.desktop else []))
    if a.desktop and not a.cases and (a.results/'aac-fixture.json').is_file():selected+=['managed-remux']
    print(json.dumps(verify(a.results,selected),indent=2))
