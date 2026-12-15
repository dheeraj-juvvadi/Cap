"""Add the same measurements to the GPUI export call on both revisions."""
from pathlib import Path
import sys
p=Path('apps/desktop-gpui/src/editor_export.rs')
source=p.read_text()
def edit(marker,new):
    global source
    assert source.count(marker)==1, (marker,source.count(marker))
    source=source.replace(marker,new)
start='let mut builder = ExporterBase::builder(project_path).with_force_ffmpeg_decoder(force);'
edit(start,'''let measured = std::time::Instant::now();
    eprintln!("CAP_METRIC settings {width} {height} {fps} {compression:?} {turbo}");
    '''+start)
mark='(PreparedBase::Mp4(base), total)'
edit(mark,'''eprintln!("CAP_METRIC prepared {} {} {}", measured.elapsed().as_micros(), base.uses_streaming_audio(), total);
        '''+mark)
edit('let progress = export_progress(total, progress_tx, cancel);','''let mut inner = export_progress(total, progress_tx, cancel);
    let mut first = true;
    let progress = move |i| {
        if first {
            eprintln!("CAP_METRIC progress {}", measured.elapsed().as_micros());
            first = false;
        }
        inner(i)
    };''')
edit('match base {\n        PreparedBase::Other(base) if cursor_only => {','let result = match base {\n        PreparedBase::Other(base) if cursor_only => {')
end='\n    }\n}\n\nfn export_progress('
edit(end,'''
    };
    eprintln!("CAP_METRIC finished {} {}", measured.elapsed().as_micros(), result.is_ok());
    result
}

fn export_progress(''')
finished='tracing::info!(path = %path.display(), "editor export completed");'
edit(finished,finished+' eprintln!("CAP_METRIC complete");')
failed='tracing::error!(error, "editor export failed");'
edit(failed,failed+' eprintln!("CAP_METRIC failed {error}");')
if '--check' not in sys.argv:
    p.write_text(source)
