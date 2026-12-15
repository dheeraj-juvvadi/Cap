"""Six permutations, one fresh process per arm, same reference bytes and settings."""
from pathlib import Path
import itertools,sys,json,statistics,subprocess,tempfile
from compare import make_project,decode,binary_env
fixture=Path(sys.argv[1])
bins=Path(sys.argv[2])
out=Path(sys.argv[3])
out.mkdir(parents=True,exist_ok=False)
rows=[]
for i,order in enumerate(itertools.permutations(['before','without','after'])):
    pair=[]
    for side in order:
        with tempfile.TemporaryDirectory() as d:
            project=Path(d)/'ref.cap'
            make_project(project,Path(d),'reference',fixture)
            output=project/'output/result.mp4'
            env=dict(binary_env(),CAP_GPUI_APP_DATA_DIR=str(Path(d)/'profile'),CAP_GPUI_MUTE_AUDIO='1',
                     BENCH_CASE='missing' if side=='without' else 'reference',BENCH_TURBO='0',BENCH_HEIGHT='720')
            exe=bins/('before' if side=='before' else 'after')
            with (out/f'{i}-{side}.log').open('wb') as log:
                subprocess.run([exe,project],env=env,stdout=log,stderr=subprocess.STDOUT,timeout=90,check=True)
            text=(out/f'{i}-{side}.log').read_text()
            row=json.loads(next(l for l in reversed(text.splitlines()) if l.startswith('{')))
            row.update(arm=side,index=i,video=decode(output,'v'),audio=decode(output,'a'))
            assert row['reused']==(4 if side=='after' else 0)
            with (out/'samples.jsonl').open('a') as sink: print(json.dumps(row),file=sink)
            print(i,side,' '.join(str(round(row[k],2)) for k in ('prepare_ms','first_ms','total_ms','export_cpu_ms')),flush=True)
            pair.append(row);rows.append(row)
    for key in ('video','audio'):
        assert all(row[key]==pair[0][key] for row in pair)
for side in ('before','without','after'):
    print(side,{k:round(statistics.median(row[k] for row in rows if row['arm']==side),2) for k in ('prepare_ms','first_ms','total_ms','export_cpu_ms','ready_ms','peak_mib')})
