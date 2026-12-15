"""Run non-activating CameraWindow with the native display link on an active Mac."""
import ctypes,sys,os,json
from pathlib import Path
lab=Path(__file__).resolve().parent
app=lab/'local/Cap'
os.chdir(app)
bins=app/'apps/desktop-gpui/target/debug'
assert 'LAB_DRIVE_REFRESH' not in os.environ and 'GITHUB_ACTIONS' not in os.environ
assert 'LAB_EXHAUST' not in os.environ
result=lab/'m1'
result.mkdir(exist_ok=True)
os.environ['RUNNER_TEMP']=str(result)
sys.argv[1:]=[str(bins)]
cg=ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
def active():
    screen=cg.CGMainDisplayID()
    return bool(cg.CGDisplayIsActive(screen)) and not bool(cg.CGDisplayIsAsleep(screen))
s=(lab/'run.py').read_text()
exec(s[:s.index("run('after',1920")])
def measured(*args):
    assert active(),'No active display'
    stats=run(*args)
    status=dict(name=stats['name'],active_start=True,active_end=active())
    with (result/'display.jsonl').open('a') as f:print(json.dumps(status),file=f)
    assert status['active_end'] and stats['positive_present']>0,'Display timestamps unavailable'
for i in range(2):
    cases=[(1920,1080,30),(3840,2160,30),(1920,1080,60)]
    for w,h,hz in (cases if i==0 else cases[::-1]):
        for side in (['before','after'] if i==0 else ['after','before']):
            measured(side,w,h,hz,hz*12,i)
measured('after',1920,1080,30,150,'positive',True)
