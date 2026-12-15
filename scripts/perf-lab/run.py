import json, os, subprocess, sys, pathlib
out = pathlib.Path('lab-output')
out.mkdir(exist_ok=True)
target='cap-rendering'
cmd = ['cargo','test','--locked','-p',target,'--lib','--no-run','--message-format=json-render-diagnostics']
build=subprocess.run(cmd,stdout=subprocess.PIPE,text=True,check=True)
binary,=[m['executable'] for m in map(json.loads,build.stdout.splitlines()) if m.get('executable') and m['profile']['test']]
def run(name, test, mode='both'):
    result=subprocess.run([binary,test,'--nocapture','--test-threads=1'],env=dict(os.environ,LAB_MODE=mode),stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    text=result.stdout.decode(errors='replace')
    (out/(name+'.log')).write_text(text,encoding='utf8')
    assert 'running 1 test' in text, text[-550:]
    print(name, result.returncode,flush=True)
    for line in text.splitlines():
        if any(tag in line for tag in ('PIXEL ', 'floating, ripple=', 'clipped pixels','overlay_native_boundary', 'hidden repeat vs original', 'test result:','adapter=AdapterInfo')):
            print(line[:300],flush=True)
        if 'LAB {' in line:
            row=json.loads(line[line.index('LAB ')+4:])
            if row['sample']==0 or (row['changed']>0 and row['sample'] in [1,2]):
                print(json.dumps(dict(row,examples=row['examples'][:2])),flush=True)
    return result.returncode
original='bounded_composites_match_full_draws_and_restore_the_shared_pass'
cursor='cursor_and_ripple_pixels_follow_the_display_through_layout_changes'
exits = {}
for i in range(3):
    exits[f'original-{i}']=run(f'original-{i}',original)
    exits[f'isolate-{i}']=run(f'isolate-{i}','characterize_camera_pixels')
    for mode in (['both','full','display','camera'] if i!=1 else ['camera','display','full','both']):
        exits[f'{mode}-{i}']=run(f'{mode}-{i}',cursor,mode)
(out/'exits.json').write_text(json.dumps(exits,indent=2)+'\n')
print(exits)
assert all(exits[f'isolate-{i}']==0 for i in range(3))
if any(exits.values()):
    sys.exit('One or more of the exact pixel comparisons failed. See the logs.')
