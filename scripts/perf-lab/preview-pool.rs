#![allow(dead_code)]
include!("before.rs");
include!("after.rs");
use cidre::{cf, cm, cv, mtl};
use std::{
    collections::{HashSet, VecDeque},
    time::{Duration, Instant},
};

fn source(width: usize, height: usize, seed: usize) -> cap_recording::NativeCameraFrame {
    let attrs = cf::Dictionary::with_keys_values(
        &[
            cv::pixel_buffer::keys::io_surf_props(),
            cv::pixel_buffer::keys::metal_compatibility(),
        ],
        &[&cf::Dictionary::new(), cf::Boolean::value_true()],
    )
    .unwrap();
    let mut p = cv::PixelBuf::new(width, height, cv::PixelFormat::_420V, Some(&attrs)).unwrap();
    unsafe {
        let flags = cv::pixel_buffer::LockFlags::DEFAULT;
        p.lock_base_addr(flags).result().unwrap();
        for plane in 0..2 {
            let stride = p.plane_bytes_per_row(plane);
            let base = p.plane_base_address(plane).cast_mut();
            for y in 0..p.plane_height(plane) {
                let row = std::slice::from_raw_parts_mut(base.add(y * stride), width);
                for (x, v) in row.iter_mut().enumerate() {
                    *v = 16 + ((y * 7 + x * 3 + seed * 31 + plane * 11) % 220) as u8;
                }
            }
        }
        p.unlock_lock_base_addr(flags).result().unwrap();
    }
    let format = cm::VideoFormatDesc::with_image_buf(&p).unwrap();
    let timing = cm::SampleTimingInfo {
        duration: cm::Time::new(1, 30),
        pts: cm::Time::new(seed as i64, 30),
        dts: cm::Time::invalid(),
    };
    cap_recording::NativeCameraFrame {
        sample_buf: cm::SampleBuf::with_image_buf(
            &p,
            true,
            None,
            std::ptr::null(),
            &format,
            &timing,
        )
        .unwrap(),
        timestamp: cap_timestamp::Timestamp::Instant(Instant::now()),
    }
}
fn footprint() -> u64 {
    let mut info: libc::rusage_info_v2 = unsafe { std::mem::zeroed() };
    assert_eq!(
        unsafe {
            libc::proc_pid_rusage(
                libc::getpid(),
                libc::RUSAGE_INFO_V2,
                (&mut info as *mut libc::rusage_info_v2).cast(),
            )
        },
        0
    );
    info.ri_phys_footprint
}
fn cpu_us() -> f64 {
    let mut usage: libc::rusage = unsafe { std::mem::zeroed() };
    assert_eq!(unsafe { libc::getrusage(libc::RUSAGE_SELF, &mut usage) }, 0);
    let us = |t: libc::timeval| t.tv_sec as f64 * 1e6 + t.tv_usec as f64;
    us(usage.ru_utime) + us(usage.ru_stime)
}
fn visible_pixels(buf: &mut cv::PixelBuf) -> Vec<u8> {
    unsafe extern "C" {
        fn CVPixelBufferGetBaseAddress(buf: &cv::PixelBuf) -> *const u8;
        fn CVPixelBufferGetBytesPerRow(buf: &cv::PixelBuf) -> usize;
    }
    let width = buf.width() * 4;
    let height = buf.height();
    let mut bytes = Vec::with_capacity(width * height);
    unsafe {
        let flags = cv::pixel_buffer::LockFlags::READ_ONLY;
        buf.lock_base_addr(flags).result().unwrap();
        let base = CVPixelBufferGetBaseAddress(buf);
        let stride = CVPixelBufferGetBytesPerRow(buf);
        assert!(!base.is_null() && stride >= width);
        for y in 0..height {
            bytes.extend_from_slice(std::slice::from_raw_parts(base.add(y * stride), width));
        }
        buf.unlock_lock_base_addr(flags).result().unwrap();
    }
    bytes
}
fn verify() {
    let mut old = None;
    let mut new = None;
    let mut total = 0;
    for width in [640, 1280, 1920, 3840] {
        let height = width * 9 / 16;
        let frames: Vec<_> = (0..4).map(|seed| source(width, height, seed)).collect();
        for (mirror, blur) in [
            (false, false),
            (true, false),
            (false, true),
            (true, true),
            (false, false),
        ] {
            let dims = blur.then_some((1280, 720));
            for i in 0..12 {
                let src = &frames[i % 4];
                let rebuild = i == 8;
                let mut a =
                    before::FrameConverter::convert(&mut old, src, dims, mirror, rebuild).unwrap();
                let mut b =
                    after::FrameConverter::convert(&mut new, src, dims, mirror, rebuild).unwrap();
                assert_eq!(a.dims, b.dims);
                assert_eq!(a.mirrored, b.mirrored);
                let x = visible_pixels(&mut a.buffer);
                let y = visible_pixels(&mut b.buffer);
                assert!(
                    x == y,
                    "mismatch: {width}x{height} mirror={mirror} blur={blur} i={i}"
                );
                total += 1;
            }
        }
        println!("{width}x{height}: all visible BGRA bytes match, raw, mirrored and capped");
    }
    println!("{total} frames byte-identical");
}
fn main() {
    let a: Vec<_> = std::env::args().collect();
    let side = a[1].as_str();
    if side == "verify" {
        verify();
        return;
    }
    let width = a[2].parse::<usize>().unwrap();
    let height = width * 9 / 16;
    let mirror = a[3].parse::<usize>().unwrap() == 1;
    let blur = a[4].parse::<usize>().unwrap() == 1;
    let hold = a[5].parse::<usize>().unwrap();
    let n = a[6].parse::<usize>().unwrap();
    let fps = a[7].parse::<u32>().unwrap();
    let max_dims = blur.then_some((1280, 720));
    let source_frames: Vec<_> = (0..4).map(|i| source(width, height, i)).collect();
    let dev = mtl::Device::sys_default().unwrap();
    let cache = cv::MetalTextureCache::create(None, &dev, None).unwrap();
    let mut before = None;
    let mut after = None;
    let mut retained = VecDeque::new();
    let mut surfaces = HashSet::new();
    let mut times = Vec::new();
    let mut samples = Vec::new();
    let warmup = 12;
    let mut start = Instant::now();
    let mut cpu = 0.;
    let mut overruns = 0;
    let initial = footprint();
    for i in 0..(warmup + n) {
        if i == warmup {
            start = Instant::now();
            cpu = cpu_us();
        }
        if fps > 0 && i >= warmup {
            let delta = Duration::from_secs_f64((i - warmup) as f64 / f64::from(fps));
            std::thread::sleep((start + delta).saturating_duration_since(Instant::now()));
        }
        let input = &source_frames[i % source_frames.len()];
        let clock = Instant::now();
        let (p, dims, mirrored) = match side {
            "before" => {
                let f =
                    before::FrameConverter::convert(&mut before, input, max_dims, mirror, false)
                        .expect("baseline frame");
                (f.buffer, f.dims, f.mirrored)
            }
            "after" => {
                let f = after::FrameConverter::convert(&mut after, input, max_dims, mirror, false)
                    .expect("candidate frame");
                (f.buffer, f.dims, f.mirrored)
            }
            _ => panic!("invalid side"),
        };
        let us = clock.elapsed().as_secs_f64() * 1e6;
        assert_eq!(dims, max_dims.unwrap_or((width, height)));
        assert_eq!(mirrored, mirror);
        let id = p.io_surf().unwrap().id();
        assert!(
            retained.iter().all(|(prior, _, _)| *prior != id),
            "overwrote retained surface"
        );
        surfaces.insert(id);
        let texture = cache
            .texture(
                &p,
                None,
                mtl::PixelFormat::Bgra8UNorm,
                p.width(),
                p.height(),
                0,
            )
            .unwrap();
        retained.push_back((id, p, texture));
        if retained.len() > hold {
            retained.pop_front();
        }
        if i >= warmup {
            if fps > 0 && us > (1e6 / f64::from(fps)) {
                overruns += 1;
            }
            times.push(us);
            samples.push(footprint());
        }
    }
    let used = (cpu_us() - cpu) / n as f64;
    let steady = *samples.last().unwrap();
    let peak = *samples.iter().max().unwrap();
    let surfaces = surfaces.len();
    times.sort_by(f64::total_cmp);
    samples.sort();
    println!(
        "{side},{width},{mirror},{blur},{hold},{n},{fps},{surfaces},{initial},{steady},{peak},{:.3},{:.3},{:.3},{:.3},{overruns}",
        (samples[n / 2] as f64 - initial as f64) / 1048576.,
        times[n / 2],
        times[n * 95 / 100],
        used
    );
    std::hint::black_box((retained, before, after));
}
