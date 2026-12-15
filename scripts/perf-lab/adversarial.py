"""Fresh disposable clips, an open headless editor, and post-decode mutations of the underlying media."""
import argparse, array, hashlib, json, math, os, platform, shutil, subprocess, sys, tempfile
from pathlib import Path


def ff(*args):
    return subprocess.check_output(['ffmpeg','-nostdin','-v','error','-xerror','-n',*args],timeout=90)


def pages(data):
    i=0
    while i<len(data):
        assert data[i:i+4]==b'OggS' and data[i+4]==0
        body=i+27+data[i+26]
        end=body+sum(data[i+27:body])
        assert i<body<=end<=len(data)
        yield i,body,end
        i=end


def ogg_crc(blob):
    crc=0
    for b in blob:
        crc^=b<<24
        for _ in range(8):
            crc=(crc<<1)^0x04C11DB7 if crc&0x80000000 else crc<<1
            crc&=0xFFFFFFFF
    return crc.to_bytes(4,'little')


def patch_page(original,alternative,out,second,damage=False):
    old=original.read_bytes()
    buf=bytearray(old)
    alt=alternative.read_bytes()
    idx=second+2
    start,body,end=list(pages(buf))[idx]
    s,b,e=list(pages(alt))[idx]
    assert buf[start+27:body]==alt[s+27:b]
    assert int.from_bytes(buf[start+6:start+14],'little')==(second+1)*48000
    assert all(x==240 for x in buf[start+27:body])
    if damage:
        buf[body:body+240]=bytes([255])*240
    else:
        buf[body:end]=alt[b:e]
    buf[start+22:start+26]=bytes(4)
    buf[start+22:start+26]=ogg_crc(buf[start:end])
    assert old!=buf and len(old)==len(buf)
    assert old[:131072]==buf[:131072] and old[-131072:]==buf[-131072:]
    out.write_bytes(buf)


def fixture(parent):
    ff('-f','lavfi','-i','testsrc2=size=320x180:rate=10:duration=64',
       '-an','-c:v','libx264','-preset','ultrafast','-g','10','-bf','0','-threads','2',
       '-pix_fmt','yuv420p',parent/'display.mp4')
    for name,hz,channels in [('audio-input',449,1),('alternate',937,1),
                             ('system_audio',661,2),('alternate-stereo',1211,2)]:
        ff('-f','lavfi','-i',f'sine=frequency={hz}:duration=64:sample_rate=48000',
           '-ac',str(channels),'-c:a','libopus','-b:a','96k','-vbr','off',
           '-frame_duration','20','-page_duration','1000000',parent/(name+'.ogg'))
    for name,base,other,t,damage in [
        ('edited','audio-input','alternate',31,False),
        ('changed-system','system_audio','alternate-stereo',31,False),
        ('unused','audio-input','alternate',48,False),
        ('tail','audio-input','alternate',48,True)
    ]:
        patch_page(parent/(base+'.ogg'),parent/(other+'.ogg'),parent/(name+'.ogg'),t,damage)
    for n in ('edited','changed-system','unused'):
        ff('-i',parent/(n+'.ogg'),'-map','0:a:0','-f','null','-')
    corrupt=subprocess.run(['ffmpeg','-nostdin','-xerror','-v','error','-i',parent/'tail.ogg',
                            '-map','0:a:0','-f','null','-'],stderr=subprocess.PIPE,timeout=30)
    assert corrupt.returncode!=0 and corrupt.stderr,'Corrupt packet must trigger a decoder error'
    print('Fixture verified. In-place mutations preserve size and both 128 KiB ends. Corruption rejected by FFmpeg.',flush=True)


def project(parent,dest,mode):
    dest.mkdir()
    for n in ('display.mp4','audio-input.ogg','system_audio.ogg'):
        shutil.copy2(parent/n,dest/n)
    replacement={'replace':'edited','rename':'edited','system':'changed-system',
                 'tail':'tail','unused':'unused','managed-stale':'edited'}.get(mode)
    if replacement:
        shutil.copy2(parent/(replacement+'.ogg'),dest/'replacement.ogg')
    if mode=='synthetic':
        shutil.copy2(parent/'alternate.ogg',dest/'different.ogg')
    (dest/'output').mkdir()
    (dest/'.disposable-benchmark').touch()
    meta=dict(platform='MacOS',pretty_name='Recheck source',status={'status':'Complete'},segments=[
        dict(display=dict(path='display.mp4',fps=10,start_time=0.0),mic=dict(path='audio-input.ogg',start_time=0.0),
             system_audio=dict(path='system_audio.ogg',start_time=0.0))])
    (dest/'recording-meta.json').write_text(json.dumps(meta),encoding='utf-8')


def decode(p,stream):
    opts=['-acodec','pcm_f32le'] if stream=='a' else ['-fps_mode','passthrough']
    frames=ff('-i',p,'-map','0:'+stream+':0',*opts,'-f','framemd5','-')
    lines=[x for x in frames.splitlines() if x and not x.startswith(b'#')]
    assert lines
    ticks=sum(int(x.split(b',')[3]) for x in lines)
    times=hashlib.sha256(b'\n'.join(x.rsplit(b',',1)[0] for x in lines)).hexdigest()
    return dict(count=len(lines),ticks=ticks,frames=hashlib.sha256(frames).hexdigest(),timing=times)


def pcm(p):
    raw=ff('-i',p,'-map','0:a:0','-f','f32le','-')
    return array.array('f',raw)


def diff(x,y):
    assert len(x)==len(y)>0
    peak=max(abs(i-j) for i,j in zip(x,y))
    energy=math.fsum(s*s for s in x)
    err=math.fsum((i-j)**2 for i,j in zip(x,y))
    assert energy>0 and math.isfinite(err)
    return dict(peak=peak,sdr_db=10*math.log10(energy/err) if err else None)


def run(args,parent,mode,hint):
    side='hint' if hint else 'plain'
    name=f'{mode}-{side}'
    with tempfile.TemporaryDirectory(dir=parent) as td:
        root=Path(td)
        clip=root/'test.cap'
        project(parent,clip,mode)
        env=dict(os.environ,CAP_GPUI_APP_DATA_DIR=str(root/'profile'),CAP_GPUI_MUTE_AUDIO='1')
        lib=Path('target/native-deps').resolve()
        if sys.platform=='darwin':
            env['DYLD_LIBRARY_PATH']=os.pathsep.join([str(lib/'lib'),str(lib/'onnxruntime/lib'),env.get('DYLD_LIBRARY_PATH','')])
            env.setdefault('ORT_DYLIB_PATH',str(lib/'onnxruntime/lib/libonnxruntime.dylib'))
        elif sys.platform.startswith('linux'):
            env['LD_LIBRARY_PATH']=os.pathsep.join([str(lib/'lib'),str(args.bin.parent),env.get('LD_LIBRARY_PATH','')])
        elif os.name=='nt':
            env['PATH']=os.pathsep.join([str(args.bin.parent),str(Path('target/ffmpeg/bin').resolve()),env['PATH']])
        with (args.out/(name+'.log')).open('wb') as f:
            rc=subprocess.run([args.bin,clip,mode,side],env=env,stdout=f,stderr=subprocess.STDOUT,timeout=120)
        log=(args.out/(name+'.log')).read_text(encoding='utf-8',errors='replace')
        if rc.returncode:
            print(log[-1300:],flush=True)
            raise RuntimeError(name+' exited '+str(rc.returncode))
        row=json.loads(next(l for l in reversed(log.splitlines()) if l.startswith('{')))
        assert row['case']==mode and row['with_hint']==hint
        samples=None
        if row['outcome']=='ok':
            path=clip/'output/result.mp4'
            row.update(audio=decode(path,'a'),video=decode(path,'v'))
            assert row['video']['count']==60 and row['audio']['ticks']==96000,(name,row)
            samples=pcm(path)
        print(name,row['outcome'],'adopted',row['reused'],'callbacks',row['callbacks'],flush=True)
        with (args.out/'raw.jsonl').open('a',encoding='utf-8') as f:print(json.dumps(row),file=f)
        return row,samples


def compare(args,parent,mode):
    a,x=run(args,parent,mode,False)
    b,y=run(args,parent,mode,True)
    assert a['outcome']==b['outcome']
    report=dict(case=mode,adopted=b['reused'],outcome=b['outcome'])
    if x is not None:
        assert a['audio']['timing']==b['audio']['timing']
        assert a['video']['timing']==b['video']['timing']
        report.update(video_equal=a['video']['frames']==b['video']['frames'],
                      pcm_equal=a['audio']['frames']==b['audio']['frames'],**diff(x,y))
        assert report['video_equal'],(mode,report)
        if not report['pcm_equal']:
            assert sys.platform=='darwin' and report['peak']<0.01 and report['sdr_db']>45,(mode,report)
    return report,x


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--bin',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--desktop',action='store_true')
    parser.add_argument('--fixture-only',action='store_true')
    parser.add_argument('--cases',nargs='+')
    args=parser.parse_args()
    assert __debug__
    args.out=args.out.resolve()
    args.out.mkdir(exist_ok=False,parents=True)
    with tempfile.TemporaryDirectory(dir=args.out) as d:
        parent=Path(d)
        fixture(parent)
        if args.fixture_only:return
        args.bin=args.bin.resolve()
        assert args.bin.is_file()
        cases=['warm','replace','system','rename','unused','tail','missing','failed','absent','swapped',
               'last','studio','retimed','cancel','cancel-last','pre-cancel','appeared','turbo','retry']
        if args.desktop:cases+=['synthetic','pending','managed','managed-stale']
        rows=[]
        reference=None
        for mode in args.cases or cases:
            assert mode in cases
            report,x=compare(args,parent,mode)
            if mode=='warm':reference=x
            if mode in ('replace','rename','system','managed-stale') and reference is not None:
                delta=diff(reference,x)
                assert delta['peak']>0.03 and delta['sdr_db']<30,(mode,delta)
                report['mutated_peak_vs_clean']=delta['peak']
            rows.append(report)
            with (args.out/'checks.jsonl').open('a',encoding='utf-8') as f:print(json.dumps(report),file=f)
        print(platform.system(),platform.machine(),'passed',len(rows),'pairs. PCM differences:',
              [v['case'] for v in rows if v.get('pcm_equal') is False])


if __name__=='__main__':main()
