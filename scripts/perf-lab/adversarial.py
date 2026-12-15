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


def packet_table(path,channels=None):
    d=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_packets','-show_entries',
        'packet=pts_time,pos,size:stream=codec_name,channels,sample_rate:format=duration','-of','json',path],
        timeout=30))
    stream,=d['streams']
    assert stream['codec_name']=='aac' and stream['sample_rate']=='48000'
    assert channels is None or stream['channels']==channels
    assert abs(float(d['format']['duration'])-64)<0.1
    rows=[(float(x['pts_time']),int(x['pos']),int(x['size'])) for x in d['packets']]
    assert len(rows)>=3000 and all(a[0]<b[0] for a,b in zip(rows,rows[1:]))
    return rows


def fragments(path):
    data=path.read_bytes()
    start=count=0
    while start<len(data):
        size=int.from_bytes(data[start:start+4],'big')
        kind=data[start+4:start+8]
        if size==1:size=int.from_bytes(data[start+8:start+16],'big')
        if size==0:size=len(data)-start
        assert size>=8 and start+size<=len(data)
        count+=kind==b'moof'
        start+=size
    return count


def make_aac(writer,parent,name,hz,channels):
    raw=parent/(name+'.f32le')
    frag=parent/('frag-'+name+'.m4a')
    final=parent/(name+'.m4a')
    ff('-f','lavfi','-i',f'sine=frequency={hz}:duration=3:sample_rate=48000',
       '-ac',str(channels),'-f','f32le',raw)
    info=json.loads(subprocess.check_output([writer,frag,'64',str(channels),raw,final],
                                            env=binary_env(writer),timeout=90))
    assert info['encoder'] in ('aac','aac_at') and info['channels']==channels
    assert info['finalized_bytes']==final.stat().st_size and info['fragmented_bytes']==frag.stat().st_size
    assert fragments(frag)>=30 and fragments(final)==0
    tables=[packet_table(path,channels) for path in (frag,final)]
    def payload(path,rows):
        src=path.read_bytes()
        return [(pts,src[start:start+size]) for pts,start,size in rows]
    assert payload(frag,tables[0])==payload(final,tables[1]),'Cap remux changed packet contents or timestamps'
    return dict(name=name,fragments=fragments(frag),packets=len(tables[0]),**info)


def patch_aac(original,alternative,out,second,damage=False):
    old=original.read_bytes()
    buf=bytearray(old)
    alt=alternative.read_bytes()
    # Matching complete AAC access units keep all MP4 sizes, timestamps, offsets,
    # sample tables and bit-rate fields exactly as recorded.
    by_size={}
    for pts,start,size in packet_table(alternative):
        if 1<pts<63:by_size[size]=alt[start:start+size]
    replaced=0
    for pts,start,size in packet_table(original):
        if not second<=pts<second+1:continue
        if damage:
            buf[start:start+size]=b'\xff'*size
            replaced=1
            break
        if size in by_size and old[start:start+size]!=by_size[size]:
            buf[start:start+size]=by_size[size]
            replaced+=1
    assert replaced>=(1 if damage else 4),(original.name,second,replaced)
    assert old!=buf and len(old)==len(buf)
    assert old[:131072]==buf[:131072] and old[-131072:]==buf[-131072:]
    out.write_bytes(buf)
    return replaced


def binary_env(binary):
    env=dict(os.environ)
    lib=Path('target/native-deps').resolve()
    if sys.platform=='darwin':
        env['DYLD_LIBRARY_PATH']=os.pathsep.join([str(lib/'lib'),str(lib/'onnxruntime/lib'),env.get('DYLD_LIBRARY_PATH','')])
        env.setdefault('ORT_DYLIB_PATH',str(lib/'onnxruntime/lib/libonnxruntime.dylib'))
    elif sys.platform.startswith('linux'):
        env['LD_LIBRARY_PATH']=os.pathsep.join([str(lib/'lib'),str(binary.parent),env.get('LD_LIBRARY_PATH','')])
    elif os.name=='nt':
        env['PATH']=os.pathsep.join([str(binary.parent),str(Path('target/ffmpeg/bin').resolve()),env['PATH']])
    return env


def fixture(parent,args):
    ext=".m4a" if args.aac_writer else ".ogg"
    writers=[]
    changes={}
    ff('-f','lavfi','-i','testsrc2=size=320x180:rate=10:duration=64',
       '-an','-c:v','libx264','-preset','ultrafast','-g','10','-bf','0','-threads','2',
       '-pix_fmt','yuv420p',parent/'display.mp4')
    for name,hz,channels in [('audio-input',449,1),('alternate',937,1),
                             ('system_audio',661,2),('alternate-stereo',1211,2)]:
        if args.aac_writer:
            writers.append(make_aac(args.aac_writer,parent,name,hz,channels))
            continue
        ff('-f','lavfi','-i',f'sine=frequency={hz}:duration=64:sample_rate=48000',
           '-ac',str(channels),'-c:a','libopus','-b:a','96k','-vbr','off',
           '-frame_duration','20','-page_duration','1000000',parent/(name+'.ogg'))
    for name,base,other,t,damage in [
        ('edited','audio-input','alternate',31,False),
        ('changed-system','system_audio','alternate-stereo',31,False),
        ('unused','audio-input','alternate',48,False),
        ('tail','audio-input','alternate',48,True)
    ]:
        patch=patch_aac if args.aac_writer else patch_page
        changes[name]=patch(parent/(base+ext),parent/(other+ext),parent/(name+ext),t,damage)
    for n in ('edited','changed-system','unused'):
        ff('-i',parent/(n+ext),'-map','0:a:0','-f','null','-')
    corrupt=subprocess.run(['ffmpeg','-nostdin','-xerror','-v','error','-i',parent/('tail'+ext),
                            '-map','0:a:0','-f','null','-'],stderr=subprocess.PIPE,timeout=30)
    rejected=bool(corrupt.returncode!=0 and corrupt.stderr)
    verifier='FFmpeg command line'
    if not rejected:
        assert args.bin, 'FFmpeg CLI did not signal corruption, pass --bin to verify with Cap directly'
        binary=args.bin.resolve(strict=True)
        verified=subprocess.check_output([binary,parent/('tail'+ext),'--validate-tail'],
                                         env=binary_env(binary),timeout=45)
        assert b'corrupt source rejected by Cap at send-packet' in verified
        verifier='Cap AudioLoader::spawn'
    (args.out/'corruption.json').write_text(json.dumps(dict(cli_exit=corrupt.returncode,verifier=verifier)))
    if args.aac_writer:
        (args.out/'aac-fixture.json').write_text(json.dumps(dict(writers=writers,replaced_packets=changes),indent=2))
    print('Fixture verified. In-place mutations preserve size and both 128 KiB ends. Corruption rejected by',verifier,flush=True)


def project(parent,dest,mode):
    dest.mkdir()
    ext='.m4a' if (parent/'audio-input.m4a').exists() else '.ogg'
    shutil.copy2(parent/'display.mp4',dest/'display.mp4')
    for stem in ('audio-input','system_audio'):
        n=stem+ext
        if mode=='managed-remux':
            shutil.copy2(parent/('frag-'+n),dest/n)
            shutil.copy2(parent/n,dest/('final-'+n))
        else:
            shutil.copy2(parent/n,dest/n)
    replacement={'replace':'edited','rename':'edited','identity':'audio-input','system':'changed-system',
                 'late-tail':'tail','late-preserve':'tail','late-edit':'unused',
                 'tail':'tail','unused':'unused','managed-stale':'edited'}.get(mode)
    if replacement:
        shutil.copy2(parent/(replacement+ext),dest/('replacement'+ext))
    if mode=='synthetic':
        shutil.copy2(parent/('alternate'+ext),dest/('different'+ext))
    (dest/'output').mkdir()
    (dest/'.disposable-benchmark').touch()
    origin=-1024/48000 if ext=='.m4a' and sys.platform=='win32' else 0.0
    host={'darwin':'MacOS','linux':'Linux','win32':'Windows'}[sys.platform]
    meta=dict(platform=host if ext=='.m4a' else 'MacOS',pretty_name='Recheck source',status={'status':'Complete'},segments=[
        dict(display=dict(path='display.mp4',fps=10,start_time=0.0),mic=dict(path='audio-input'+ext,start_time=origin),
             system_audio=dict(path='system_audio'+ext,start_time=origin))])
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
        env=dict(binary_env(args.bin),CAP_GPUI_APP_DATA_DIR=str(root/'profile'),CAP_GPUI_MUTE_AUDIO='1')
        with (args.out/(name+'.log')).open('wb') as f:
            rc=subprocess.run([args.bin,clip,mode,side],env=env,stdout=f,stderr=subprocess.STDOUT,timeout=120)
        log=(args.out/(name+'.log')).read_text(encoding='utf-8',errors='replace')
        if rc.returncode:
            print(log[-1300:],flush=True)
            raise RuntimeError(name+' exited '+str(rc.returncode))
        row=json.loads(next(l for l in reversed(log.splitlines()) if l.startswith('{')))
        assert row['case']==mode and row['with_hint']==hint
        if args.aac_writer:assert row['mic']=='audio-input.m4a'
        samples=None
        if row['outcome']=='ok':
            path=clip/'output/result.mp4'
            row.update(audio=decode(path,'a'),video=decode(path,'v'))
            assert row['video']['count']==60 and row['audio']['ticks'] in (96000,96256),(name,row)
            samples=pcm(path)
        print(name,row['outcome'],'adopted',row['reused'],'callbacks',row['callbacks'],flush=True)
        with (args.out/'raw.jsonl').open('a',encoding='utf-8') as f:print(json.dumps(row),file=f)
        return row,samples


def compare(args,parent,mode):
    a,x=run(args,parent,mode,False)
    b,y=run(args,parent,mode,True)
    if mode=='late-edit':
        assert a['outcome']=='ok' and b['outcome']=='source-changed'
        return dict(case=mode,adopted=b['reused'],outcome=b['outcome'],plain_outcome=a['outcome']),x
    assert a['outcome']==b['outcome']
    report=dict(case=mode,adopted=b['reused'],outcome=b['outcome'])
    if x is not None:
        assert a['audio']['timing']==b['audio']['timing']
        assert a['video']['timing']==b['video']['timing']
        if mode=='retimed':
            # ClipSpeedAudioMode defaults to Mute on a changed timescale.
            assert len(x)==len(y)>0 and x==y and not any(x), 'retimed default must be silent'
            metrics=dict(peak=0.0,sdr_db=None,expected_silence=True)
        else:
            metrics=diff(x,y)
        report.update(video_equal=a['video']['frames']==b['video']['frames'],
                      pcm_equal=a['audio']['frames']==b['audio']['frames'],**metrics)
        assert report['video_equal'],(mode,report)
        if not report['pcm_equal']:
            assert sys.platform=='darwin' and report['peak']<0.01 and report['sdr_db']>45,(mode,report)
    return report,x


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--bin',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--desktop',action='store_true')
    parser.add_argument('--aac-writer',type=Path,help='Use Cap FragmentedAudioFile and remux_file for an AAC/M4A recording')
    parser.add_argument('--fixture-only',action='store_true')
    parser.add_argument('--cases',nargs='+')
    args=parser.parse_args()
    assert __debug__
    args.out=args.out.resolve()
    args.out.mkdir(exist_ok=False,parents=True)
    with tempfile.TemporaryDirectory(dir=args.out) as d:
        parent=Path(d)
        if args.aac_writer:args.aac_writer=args.aac_writer.resolve(strict=True)
        fixture(parent,args)
        if args.fixture_only:return
        args.bin=args.bin.resolve()
        assert args.bin.is_file()
        cases=['warm','replace','system','rename','unused','tail','missing','failed','absent','swapped',
               'last','studio','retimed','cancel','cancel-last','pre-cancel','appeared','turbo','retry',
               'identity','closed','late-tail','late-preserve','late-edit']
        if args.desktop:cases+=['synthetic','pending','managed','managed-stale']
        if args.desktop and args.aac_writer:cases+=['managed-remux']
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
