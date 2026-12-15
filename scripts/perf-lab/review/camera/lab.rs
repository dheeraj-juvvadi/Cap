use cidre::{arc, cf, cm, cv};
use gpui::AppContext as _;
use std::{collections::HashMap, sync::{Mutex, LazyLock}, time::{Duration, Instant}};
static IDS: LazyLock<Mutex<HashMap<usize, i64>>> = LazyLock::new(Default::default);
pub fn record(buffer: &cv::PixelBuf, id: i64) {
    IDS.lock().unwrap().insert(buffer as *const _ as usize, id);
}
#[unsafe(no_mangle)]
pub extern "C" fn cap_lab_frame_id(ptr: usize) -> i64 {
    IDS.lock().unwrap().get(&ptr).copied().unwrap_or(-1)
}
fn source(width: usize, height: usize, seed: usize) -> arc::R<cv::PixelBuf> {
    let attrs = cf::Dictionary::with_keys_values(
        &[cv::pixel_buffer::keys::io_surf_props(), cv::pixel_buffer::keys::metal_compatibility()],
        &[&cf::Dictionary::new(), cf::Boolean::value_true()],
    ).unwrap();
    let mut p = cv::PixelBuf::new(width,height,cv::PixelFormat::_420V,Some(&attrs)).unwrap();
    unsafe {
        let flags = cv::pixel_buffer::LockFlags::DEFAULT;
        p.lock_base_addr(flags).result().unwrap();
        for plane in 0..2 {
            let stride = p.plane_bytes_per_row(plane);
            let base = p.plane_base_address(plane).cast_mut();
            for y in 0..p.plane_height(plane) {
                let row = std::slice::from_raw_parts_mut(base.add(y*stride),width);
                if plane == 0 {
                    row.fill(32 + ((seed * 19 + y/3) % 192) as u8);
                    let offset = (seed * width / 8) % (width - 100);
                    row[offset..offset+100].fill(230);
                } else { row.fill(128); }
            }
        }
        p.unlock_lock_base_addr(flags).result().unwrap();
    }
    p
}
fn feed(tx: flume::Sender<cap_recording::NativeCameraFrame>) {
    let args: Vec<_> = std::env::args().collect();
    let width: usize = args[1].parse().unwrap();
    let height: usize = args[2].parse().unwrap();
    let hz: i32 = args[3].parse().unwrap();
    let frames: i64 = args[4].parse().unwrap();
    let inputs: Vec<_> = (0..8).map(|s| source(width,height,s)).collect();
    let desc = cm::VideoFormatDesc::with_image_buf(&inputs[0]).unwrap();
    let start = Instant::now();
    for i in 0..frames {
        let due = start+Duration::from_secs_f64(i as f64 / f64::from(hz));
        std::thread::sleep(due.saturating_duration_since(Instant::now()));
        let timing = cm::SampleTimingInfo { duration: cm::Time::new(1,hz), pts: cm::Time::new(i,hz), dts: cm::Time::invalid() };
        let sample_buf = cm::SampleBuf::with_image_buf(&inputs[i as usize % inputs.len()],true,None,std::ptr::null(),&desc,&timing).unwrap();
        let frame = cap_recording::NativeCameraFrame {sample_buf, timestamp: cap_timestamp::Timestamp::Instant(Instant::now())};
        eprintln!("CAM source {i} {}",start.elapsed().as_micros());
        if let Err(err) = tx.try_send(frame) {
            eprintln!("CAM source_backlog {i}");
            assert!(matches!(err, flume::TrySendError::Full(_)));
        }
    }
    std::thread::sleep(Duration::from_millis(750));
}
pub fn start(cx: &mut gpui::App) {
    crate::feeds::Feeds::init(cx);
    crate::media_access::MediaAccess::init(cx);
    let state=crate::store::load().camera_window.unwrap_or_default();
    assert!(!state.mirrored && state.background_blur==crate::store::BlurMode::Off);
    let (width,height) = crate::camera_window::opening_window_size(&state,cx);
    use gpui::{WindowOptions,WindowBounds,WindowKind,Bounds,point,px,size};
    let handle = cx.open_window(
        WindowOptions {
            window_bounds: Some(WindowBounds::Windowed(Bounds {
                origin: point(px(120.0),px(120.0)),
                size: size(px(width),px(height)),
            })),
            titlebar: None, kind: WindowKind::PopUp, focus: false, show: true,
            is_resizable: false, is_minimizable: false,
            window_background: gpui::WindowBackgroundAppearance::Transparent,
            ..Default::default()
        },
        |window,cx| cx.new(|cx| crate::camera_window::CameraWindow::new(window,cx)),
    ).unwrap();
    let native = handle.update(cx, |_, window, _| {
        crate::platform::apply_panel_behavior(window,crate::platform::PanelBehavior {
            level: crate::platform::recording_controls_level(),
            join_all_spaces: true,
            shadow: false,
        });
        crate::platform::native_window(window)
    }).unwrap().unwrap();
    cx.spawn(async move |_| {
        crate::platform::remove_popup_window_chrome(&native);
        crate::platform::order_front_native(&native);
    }).detach();
    if std::env::var_os("GITHUB_ACTIONS").is_some() { cx.activate(true); }
    let (tx,rx) = flume::bounded(1);
    let producer = std::thread::spawn(move || feed(tx));
    cx.spawn(async move |cx| {
        let mut held = Vec::new();
        let force = std::env::var_os("LAB_EXHAUST").is_some();
        while let Ok(frame) = rx.recv_async().await {
            let id = frame.sample_buf.pts().value;
            eprintln!("CAM arrival {id}");
            handle.update(cx, |this,window,cx| {
                if force && (72..=89).contains(&id) {
                    if let Some(buffer) = this.lab_latest(cx) {
                        held.push(buffer);
                    }
                } else {
                    held.clear();
                }
                if id==30 {
                    eprintln!("PANEL {:?} paints={} revision={:?}", crate::platform::window_diagnostics(window),this.lab_paints(),this.lab_latest(cx).is_some());
                    assert!(crate::platform::window_is_visible(window));
                }
                this.frame_arrived(frame,window,cx);
            }).unwrap();
        }
        producer.join().unwrap();
        eprintln!("CAM finished");
        cx.update(|cx| cx.quit());
    }).detach();
}
