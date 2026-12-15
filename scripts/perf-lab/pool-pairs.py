import csv,subprocess,sys,time,os
from pathlib import Path
from statistics import median

binary,out=map(Path,sys.argv[1:3])
out.mkdir(parents=True,exist_ok=True)
fields='pair,side,width,mirror,blur,held,frames,fps,surfaces,start_bytes,end_bytes,peak_bytes,added_mib,p50_us,p95_us,cpu_us,overruns'.split(',')
runs=[]
start=time.monotonic()
with open(out/'measurements.csv','w',buffering=1) as f:
 w=csv.DictWriter(f,fieldnames=fields)
 w.writeheader()
 conditions=[(w,0,0,2,4,75) for w in (1920,3840)]+[(w,1,0,2,2,48) for w in (1920,3840)]+[(1920,0,1,2,1,30),(3840,0,0,4,1,30)]
 for width,mirror,blur,hold,pairs,n in conditions:
  print(f'{width} mirror={mirror} blur={blur} held={hold} pairs={pairs}',flush=True)
  rows=[]
  for pair in range(pairs):
   for side in (('before','after') if pair%2==0 else ('after','before')):
    command=[str(binary.resolve()),side,str(width),str(mirror),str(blur),str(hold),str(n),'30']
    raw=subprocess.check_output(command,text=True,env={**os.environ,"DYLD_LIBRARY_PATH":os.environ["CAP_NATIVE_LIBRARY_PATH"]}).strip()
    values=[pair+1]+raw.split(',')
    if len(values)!=len(fields):raise ValueError(raw)
    row=dict(zip(fields,values))
    w.writerow(row);rows.append(row);runs.append(row)
  for m in ('surfaces','added_mib','p50_us','p95_us','cpu_us','overruns'):
   b,a=[median(float(r[m]) for r in rows if r['side']==s) for s in ('before','after')]
   print(f'  {m:12s} {b:9.3f} -> {a:9.3f}', flush=True)
print(f'elapsed {time.monotonic()-start:.2f}s, runs={len(runs)}',flush=True)
