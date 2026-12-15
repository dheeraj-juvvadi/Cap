"""Lab-only main and observability for Cap's macOS CameraWindow."""
from pathlib import Path
import sys, shutil
app=Path('apps/desktop-gpui/src')
side=sys.argv[1]
def patch(text, a, b):
    assert text.count(a)==1,(a,text.count(a))
    return text.replace(a,b)
if side=='before':
    shutil.copyfile(Path(__file__).with_name('lab.rs'),app/'lab.rs')
    p=app/'main.rs'
    p.write_text(patch(p.read_text(),'fn main() {','''mod lab;
fn main() {
    assert!(std::env::var_os("CAP_GPUI_APP_DATA_DIR").is_some());
    let runtime = app_runtime();
    let handle = runtime.handle().clone();
    gpui_platform::application().with_assets(Assets).run(move |cx: &mut App| {
        gpui_tokio::init_from_handle(cx, handle);
        let _ = Assets.load_fonts(cx);
        let settings = crate::store::GeneralSettings::load();
        crate::i18n::init(settings.ui_language.as_deref());
        crate::streaming_mode::init(settings.streaming_mode);
        crate::theme::init(settings.theme, cx);
        lab::start(cx);
    });
}
#[allow(dead_code)]
fn stock_main() {'''))
    p=app/'feeds.rs'
    s=p.read_text()
    a=s.index('    pub(crate) fn camera_preview_epoch(&self) -> Option<u64> {')
    b=s.index('    pub(crate) fn accepts_camera_preview(',a)
    p.write_text(s[:a]+'    pub(crate) fn camera_preview_epoch(&self) -> Option<u64> { Some(1) }\n'+s[b:])
    p=app/'media_access.rs'
    p.write_text(patch(p.read_text(),'            this.refresh(cx);\n            this\n','            this\n'))
    p=Path('../zed-cap/crates/gpui_macos/src/metal_renderer.rs')
    p.write_text(patch(p.read_text(),'                    if self.presents_with_transaction {','''
                    if let Some(surface) = scene.surfaces.first() {
                        unsafe extern "C" { fn cap_lab_frame_id(ptr: usize) -> i64; }
                        let id = unsafe { cap_lab_frame_id(surface.image_buffer.as_concrete_TypeRef() as usize) };
                        eprintln!("CAM draw {id}");
                        let handler = ConcreteBlock::new(move |d: &metal::DrawableRef| {
                            eprintln!("CAM present {id} {:.9}", d.presented_time());
                        }).copy();
                        drawable.add_presented_handler(&handler);
                    }
                    if self.presents_with_transaction {'''))
p=app/'camera_window.rs'
s=p.read_text()
s=patch(s,'                        paints.fetch_add(1, Ordering::Relaxed);','''                        eprintln!("CAM paint {}", crate::lab::cap_lab_frame_id(core_foundation::base::TCFType::as_concrete_TypeRef(&buffer) as usize));
                        paints.fetch_add(1, Ordering::Relaxed);''')
s=patch(s,'converted: flume::Sender<(Option<frame::Converted>, ConvertSettings)>,','converted: flume::Sender<(Option<frame::Converted>, ConvertSettings, i64)>,')
s=patch(s,'if converted.send((result, settings)).is_err() {','''let id = job.frame.sample_buf.pts().value;
        if result.is_none() { eprintln!("CAM failed {id}"); }
        if converted.send((result, settings, id)).is_err() {''')
s=patch(s,'while let Ok((converted, settings)) = out_rx.recv_async().await {','''while let Ok((converted, settings, id)) = out_rx.recv_async().await {
                    if let Some(out) = &converted {
                        crate::lab::record(out.buffer.as_ref(), id);
                        eprintln!("CAM converted {id}");
                    }''')
s=patch(s,'Ok(()) | Err(flume::TrySendError::Full(_)) => {}','''Ok(()) => {},
                Err(flume::TrySendError::Full(job)) => { eprintln!("CAM worker_backlog {}",job.frame.sample_buf.pts().value); }''')
s+='''
impl CameraWindow {
    pub fn lab_paints(&self) -> u32 {self.paints.load(Ordering::Relaxed)}
    pub fn lab_latest(&self, cx: &gpui::App) -> Option<core_video::pixel_buffer::CVPixelBuffer> {
        self.preview.read(cx).latest_frame.clone()
    }
}
'''
if side=='after':
    s=patch(s,'                pool\n            } else {\n                OutputBuffers::Ring','                eprintln!("CAM use_pool");\n                pool\n            } else {\n                OutputBuffers::Ring')
    s=patch(s,'                    if status.is_err() {\n                        return None;','                    if status.is_err() {\n                        eprintln!("CAM acquire_error {status:?}");\n                        return None;')
p.write_text(s)
