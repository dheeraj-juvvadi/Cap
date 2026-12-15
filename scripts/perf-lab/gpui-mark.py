"""Add identical clocks to the benchmark builds only."""
import sys
from pathlib import Path
def inject(file, target, replacement):
    path=Path(file)
    text=path.read_text()
    assert text.count(target)==1,(path,target,text.count(target))
    path.write_text(text.replace(target,replacement))
if sys.argv[1]=="gpui":
    src='apps/desktop-gpui/src/'
    inject(src+'main.rs','fn main() {','''static BENCH_START: std::sync::OnceLock<std::time::Instant> = std::sync::OnceLock::new();
pub(crate) fn bench_open_mark(name: &str) {
    if let Some(start) = BENCH_START.get() {
        eprintln!("CAP_PERF_MARK {name} {}", start.elapsed().as_micros());
    }
}

fn main() {
    BENCH_START.set(std::time::Instant::now()).unwrap();''')
    inject(src+'app_windows.rs','"editor window opened"\n            );','"editor window opened"\n            ); crate::bench_open_mark("window");')
    inject(src+'app_windows.rs','"editor project validated"\n        );','"editor project validated"\n        ); crate::bench_open_mark("validated");')
    inject(src+'app_windows.rs','"editor instance ready");','"editor instance ready"); crate::bench_open_mark("instance");')
    inject(src+'editor_window.rs','let first_frame = self.latest_frame.is_none();','let first_frame = self.latest_frame.is_none(); if first_frame { crate::bench_open_mark("arrived"); }')
    inject(src+'editor_window.rs','paints.painted.set(frame_sequence);','''paints.painted.set(frame_sequence);
                static ONCE: std::sync::Once = std::sync::Once::new();
                ONCE.call_once(|| crate::bench_open_mark("paint"));''')
elif sys.argv[1]=="index":
    inject('crates/video-decode/src/avassetreader.rs','"Built keyframe index"\n        );','''"Built keyframe index"
        );
        eprintln!("CAP_PERF_INDEX {} {} {}", from_container, keyframes.len(), elapsed.as_micros());''')
