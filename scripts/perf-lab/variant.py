from pathlib import Path
import subprocess,os,sys
f=Path('crates/video-decode/src/avassetreader.rs')
s=f.read_text()
old=subprocess.check_output(['git','show',os.environ['BASE_SHA']+':'+str(f)],text=True)
before=old[old.index('fn container_keyframes('):old.index('const INDEX_COVERAGE_SLACK_SECS')].replace('fn container_keyframes(','fn original_keyframes(')
before+=old[old.index('fn track_has_no_composition_offsets('):old.index('fn is_mp4_family(')]
s=s.replace('fn container_keyframes(',before+'\nfn container_keyframes(',1)
gate='let indexed = container_keyframes(path, &input, &video_stream, fps, duration_secs);'
assert s.count(gate)==1
s=s.replace(gate,'''let indexed = if std::env::var("CAP_AB_INDEX").unwrap() == "before" {
                original_keyframes(&video_stream, fps, duration_secs).filter(|_| {
                    is_mp4_family(&input) && track_has_no_composition_offsets(path, video_stream.id())
                })
            } else {
                container_keyframes(path, &input, &video_stream, fps, duration_secs)
            };''')
assert s.count('fn original_keyframes(')==s.count('fn track_has_no_composition_offsets(')==1
if '--check' not in sys.argv:f.write_text(s)
