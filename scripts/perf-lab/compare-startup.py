import argparse
import csv
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(os.environ['FIXTURES'])
ROOT = Path.cwd()
parser = argparse.ArgumentParser()
parser.add_argument('--base', type=Path, default=HERE / 'editor-startup-base')
parser.add_argument('--head', type=Path, default=HERE / 'editor-startup-head')
parser.add_argument('--out', type=Path, default=HERE / 'startup-results')
parser.add_argument('--rounds', type=int, default=6)
parser.add_argument('--runs', type=int, default=5)
parser.add_argument('--fixtures', nargs='+', default=['ultra','reordered','baseline','official'])
parser.add_argument('--prewarm', action='store_true')
args = parser.parse_args()
assert args.rounds > 0 and args.runs > 0
assert args.base.exists() and args.head.exists()
args.out.mkdir(parents=True, exist_ok=True)
env = dict(os.environ, DYLD_LIBRARY_PATH=str(ROOT/'target/native-deps/lib'),RUST_LOG='cap_video_decode::avassetreader=info,cap_rendering::decoder=info')
runline = re.compile(r'^Run (\d+): ([\d.]+)ms preview=([\d.]+)ms meta_loaded=true',re.M)
indexline = re.compile(r'Built keyframe index .*keyframe_count=(\d+) .*from_container=(true|false) build_ms=(\d+)')
samples = []
pairs = []
def med(values):
    return round(statistics.median(values),3)
def q95(values):
    values=sorted(values)
    return values[round((len(values)-1)*0.95)]
def bench(fixture, version, pair):
    binary = args.base if version=='base' else args.head
    folder = HERE / (fixture + '.cap')
    cmd = [str(binary.resolve()), '--recording-path', str(folder.resolve()), '--runs', str(args.runs), '--fps', '60']
    if args.prewarm: cmd.append('--prewarm-renderer')
    tag = f'{fixture}-{pair:02d}-{version}'
    log = args.out / (tag+'.log')
    with log.open('w') as output:
        result = subprocess.run(cmd,stdout=output,stderr=subprocess.STDOUT,env=env,timeout=180)
    text = log.read_text()
    rows = runline.findall(text)
    indices = indexline.findall(text)
    if result.returncode != 0 or len(rows) != args.runs:
        raise RuntimeError(f'{tag} failed exit={result.returncode}, {len(rows)} runs: {text[-1800:]}')
    if fixture != 'official':
        expected = 'true' if fixture == 'baseline' or version == 'head' else 'false'
        if len(indices)!=args.runs or any(flag != expected for count,flag,ms in indices):
            raise RuntimeError(f'{tag} expected {args.runs} from_container={expected}, found {indices}')
    for run,start,preview in rows:
        samples.append(dict(fixture=fixture,pair=pair,version=version,run=int(run),startup_ms=float(start),preview_ms=float(preview),time_to_frame_ms=round(float(start)+float(preview),2)))
    trial = dict(fixture=fixture,pair=pair,version=version,preview_ms=med(float(x[2]) for x in rows),startup_ms=med(float(x[1]) for x in rows),time_to_frame_ms=med(float(x[1])+float(x[2]) for x in rows),index_ms=med(int(x[2]) for x in indices) if indices else None)
    pairs.append(trial)
    print(f'{tag}, startup {trial["startup_ms"]} ms, preview {trial["preview_ms"]} ms, combined {trial["time_to_frame_ms"]} ms',flush=True)

for pair in range(1,args.rounds+1):
    for i,fixture in enumerate(args.fixtures):
        versions = ('base','head') if (pair+i)%2 else ('head','base')
        for version in versions:
            bench(fixture,version,pair)
for key,rows in [('samples',samples),('pairs',pairs)]:
    with (args.out / f'{key}.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
final = {}
for fixture in args.fixtures:
    final[fixture]={}
    for label in ['startup_ms','preview_ms','time_to_frame_ms','index_ms']:
        if fixture=='official' and label=='index_ms':continue
        base=[r[label] for r in pairs if r['fixture']==fixture and r['version']=='base']
        head=[r[label] for r in pairs if r['fixture']==fixture and r['version']=='head']
        if any(x is None for x in base+head):continue
        ratios=[h/b for b,h in zip(base,head) if b>0]
        result=dict(base=med(base),head=med(head),base_rounds=base,head_rounds=head,fast_pairs=sum(a>b for a,b in zip(base,head)),pairs=len(base),median_change_pct=round((med(head)/med(base)-1)*100.0,2) if med(base)>0 else None,paired_ratio=med(ratios) if ratios else None)
        if label!='index_ms':
            for version in ('base','head'):
                times=[r[label] for r in samples if r['fixture']==fixture and r['version']==version]
                result[version+'_raw_p50']=med(times)
                result[version+'_raw_p95']=q95(times)
        final[fixture][label]=result
        print(fixture,label,result)
(args.out/'summary.json').write_text(json.dumps(final,indent=2)+'\n')
