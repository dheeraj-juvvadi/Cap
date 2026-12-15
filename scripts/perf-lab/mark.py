"""Identical lab-only clocks on both revisions. The usual auto-export runs in its own profile."""
from pathlib import Path
import argparse
parser=argparse.ArgumentParser()
parser.add_argument('side',choices=['before','after'])
parser.add_argument('--check',action='store_true')
options=parser.parse_args()
base=Path('apps/desktop-gpui/src')
def patch(path, edits):
    p=base/path
    s=p.read_text()
    for old,new in edits:
        assert s.count(old)==1,(path,old,s.count(old))
        s=s.replace(old,new)
    if not options.check:p.write_text(s)
start='let mut builder = ExporterBase::builder(project_path).with_force_ffmpeg_decoder(force);'
progress='let progress = export_progress(total, progress_tx, cancel);'
branch='match base {\n        PreparedBase::Other(base) if cursor_only => {'
mark='(PreparedBase::Mp4(base), total)'
count='base.reused_audio_tracks()' if options.side=='after' else '0usize'
done='tracing::info!(path = %path.display(), "editor export completed");'
fail='tracing::error!(error, "editor export failed");'
dispatch='view.start_export(window, cx);'
patch('editor_export.rs',[
    (start,'''let measured = std::time::Instant::now();
    println!("CAP_METRIC settings {width} {height} {fps} {compression:?} {turbo}");
    '''+start),
    (mark,'''println!("CAP_METRIC prepared {} {} {} {}", measured.elapsed().as_micros(), base.uses_streaming_audio(), total, '''+count+''');
        '''+mark),
    (progress,'''let mut inner = export_progress(total, progress_tx, cancel);
    let mut first = true;
    let progress = move |i| {
        if first {
            println!("CAP_METRIC progress {}", measured.elapsed().as_micros());
            first = false;
        }
        inner(i)
    };'''),
    (branch,'let result = '+branch),
    ('\n    }\n}\n\nfn export_progress(','''
    };
    println!("CAP_METRIC finished {} {}", measured.elapsed().as_micros(), result.is_ok());
    result
}

fn export_progress('''),
    (done,done+' println!("CAP_METRIC complete");'),
    (fail,fail+' println!("CAP_METRIC failed {error}");'),
])
patch('app_windows.rs',[
    ('drive_auto_export(handle, cx).await;', '''if std::env::var_os("CAP_BENCH_LOADED").is_some() {
            for segment in instance.segment_medias.iter() {
                for track in [&segment.audio, &segment.system_audio] {
                    let audio = track.get().await.expect("decode in editor").expect("both audio tracks");
                    println!("CAP_METRIC loaded {}", audio.sample_count());
                }
            }
        }
        drive_auto_export(handle, cx).await;'''),
    ('tracing::info!(path = %path.display(), "auto editor export requested");','''println!("CAP_METRIC selected");
        tracing::info!(path = %path.display(), "auto editor export requested");'''),
])
