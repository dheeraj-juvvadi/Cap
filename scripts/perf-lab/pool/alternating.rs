#![allow(dead_code)]
include!("before.rs");
include!("after.rs");
use cidre::{cf, cm, cv, mtl};
use std::{
    collections::VecDeque,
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
fn cpu_us() -> f64 {
    let mut usage: libc::rusage = unsafe { std::mem::zeroed() };
    assert_eq!(unsafe { libc::getrusage(libc::RUSAGE_SELF, &mut usage) }, 0);
    let us = |t: libc::timeval| t.tv_sec as f64 * 1e6 + t.tv_usec as f64;
    us(usage.ru_utime) + us(usage.ru_stime)
}
fn thread_us() -> f64 {
    let mut spec = libc::timespec {
        tv_sec: 0,
        tv_nsec: 0,
    };
    assert_eq!(
        unsafe { libc::clock_gettime(libc::CLOCK_THREAD_CPUTIME_ID, &mut spec) },
        0
    );
    spec.tv_sec as f64 * 1e6 + spec.tv_nsec as f64 * 1e-3
}
fn median(v: &[f64]) -> f64 {
    let mut sorted = v.to_vec();
    sorted.sort_by(f64::total_cmp);
    (sorted[sorted.len() / 2] + sorted[(sorted.len() - 1) / 2]) * 0.5
}
fn compare(width: usize, mirror: bool, n: usize) {
    let height = width * 9 / 16;
    let sources: Vec<_> = (0..4).map(|i| source(width, height, i)).collect();
    let mut old = None;
    let mut new = None;
    let device = mtl::Device::sys_default().unwrap();
    let cache = cv::MetalTextureCache::create(None, &device, None).unwrap();
    let mut held = [VecDeque::new(), VecDeque::new()];
    let mut walls = [Vec::new(), Vec::new()];
    let mut cpu = [Vec::new(), Vec::new()];
    let mut waits = [Vec::new(), Vec::new()];
    let mut start = Instant::now();
    for i in 0..n + 20 {
        if i == 20 {
            start = Instant::now();
        }
        if i >= 20 {
            let deadline = start + Duration::from_secs_f64((i - 20) as f64 / 30.);
            std::thread::sleep(deadline.saturating_duration_since(Instant::now()));
        }
        let frame = &sources[i % 4];
        for j in 0..2 {
            let side = (i + j) % 2;
            let before_proc = cpu_us();
            let before_thread = thread_us();
            let now = Instant::now();
            let out = if side == 0 {
                before::FrameConverter::convert(&mut old, frame, None, mirror, false)
                    .unwrap()
                    .buffer
            } else {
                after::FrameConverter::convert(&mut new, frame, None, mirror, false)
                    .unwrap()
                    .buffer
            };
            let elapsed = now.elapsed().as_secs_f64() * 1e6;
            let thread = thread_us() - before_thread;
            let cost = cpu_us() - before_proc;
            let tx = cache
                .texture(&out, None, mtl::PixelFormat::Bgra8UNorm, width, height, 0)
                .unwrap();
            held[side].push_back((tx, out));
            if held[side].len() > 2 {
                held[side].pop_front();
            }
            if i >= 20 {
                walls[side].push(elapsed);
                waits[side].push(cost);
                cpu[side].push(thread);
            }
        }
    }
    for (kind, values) in [("wall", walls), ("thread", cpu), ("process", waits)] {
        let [a, b] = values;
        let d: Vec<_> = a.iter().zip(&b).map(|(a, b)| b - a).collect();
        eprintln!(
            "{width} mirror={mirror} {kind}_us {:.2}->{:.2} paired median difference {:+.2}, after faster in {}/{}",
            median(&a),
            median(&b),
            median(&d),
            d.iter().filter(|&&v| v < 0.).count(),
            d.len()
        );
        for (i, (&a, &b)) in a.iter().zip(&b).enumerate() {
            println!("{width},{mirror},{kind},{i},{a:.3},{b:.3}");
        }
    }
}
fn main() {
    println!("width,mirror,metric,frame,before_us,after_us");
    for (width, mirror) in [
        (1920, false),
        (3840, true),
        (1920, true),
        (3840, false),
        (3840, true),
    ] {
        compare(width, mirror, 120);
    }
}
