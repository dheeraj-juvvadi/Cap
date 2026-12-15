"""Supplementary local test only. Supply refresh callbacks for a Mac whose display is asleep."""
from pathlib import Path
root=Path.cwd()
p=root.parent/'zed-cap/crates/gpui_macos/src/window.rs'
s=p.read_text()
start='        self.0.as_ref().lock().request_frame_callback = Some(callback);'
assert s.count(start)==1
s=s.replace(start,start+'''
        if std::env::var_os("LAB_DRIVE_REFRESH").is_some() {
            let weak = Arc::downgrade(&self.0);
            let lock = self.0.as_ref().lock();
            let timer = lock.background_executor.clone();
            lock.foreground_executor.spawn(async move {
                let mut due=std::time::Instant::now();
                let interval=std::time::Duration::from_secs_f64(1.0/60.0);
                loop {
                    due+=interval;
                    let wait=due.saturating_duration_since(std::time::Instant::now());
                    timer.timer(wait).await;
                    let Some(window)=weak.upgrade() else {break;};
                    let Some(mut frame) = window.lock().request_frame_callback.take() else {continue;};
                    frame(Default::default());
                    window.lock().request_frame_callback=Some(frame);
                    if due+interval < std::time::Instant::now() { due=std::time::Instant::now(); }
                }
            }).detach();
        }
''')
p.write_text(s)
