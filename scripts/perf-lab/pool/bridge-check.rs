use super::{ConvertJob, ConvertSettings, run_preview_conversion};
use cidre::{cf, cm, cv, mtl};
use core_foundation::base::TCFType;
use core_video::pixel_buffer::{CVPixelBuffer, CVPixelBufferRef};
use std::collections::{HashSet, VecDeque};
use std::time::Instant;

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
#[test]
fn bounded_real_converter_bridge_recycles_completed_scenes_only() {
    let (tx, rx) = flume::bounded::<ConvertJob>(1);
    let (outputs, frames) = flume::bounded(1);
    let worker = std::thread::spawn(move || run_preview_conversion(rx, outputs));
    let sources: Vec<_> = (0..4).map(|seed| source(1920, 1080, seed)).collect();
    let device = mtl::Device::sys_default().unwrap();
    let cache = cv::MetalTextureCache::create(None, &device, None).unwrap();
    let mut index = 0usize;
    let mut send = |blur_mode, mirrored, rebuilds| {
        let frame = cap_recording::NativeCameraFrame {
            sample_buf: sources[index % 4].sample_buf.clone(),
            timestamp: cap_timestamp::Timestamp::Instant(Instant::now()),
        };
        index += 1;
        let settings = ConvertSettings {
            epoch: 1,
            blur_mode,
            mirrored,
            rebuilds,
        };
        assert!(tx.send(ConvertJob { frame, settings }).is_ok());
        let (frame, received) = frames.recv().unwrap();
        assert!(received == settings);
        frame
    };
    let mut visible = VecDeque::new();
    let mut in_flight = VecDeque::new();
    let mut ids = HashSet::new();
    for i in 0..96 {
        let converted = send(None, false, 0).expect("normal preview unexpectedly dropped");
        let id = converted.buffer.io_surf().unwrap().id();
        assert!(!in_flight.iter().any(|(held, _)| *held == id));
        assert_eq!(converted.dims, (1920, 1080));
        assert_eq!(converted.generation, 0);
        let raw = converted.buffer.as_ref() as *const cv::PixelBuf as CVPixelBufferRef;
        let wrapped = unsafe { CVPixelBuffer::wrap_under_get_rule(raw) };
        let texture = cache
            .texture(
                &converted.buffer,
                None,
                mtl::PixelFormat::Bgra8UNorm,
                1920,
                1080,
                0,
            )
            .unwrap();
        drop(converted);
        visible.push_back(wrapped);
        in_flight.push_back((id, texture));
        if visible.len() > 1 {
            visible.pop_front();
        }
        if in_flight.len() > 2 {
            in_flight.pop_front();
        }
        ids.insert(id);
        if i % 16 == 15 {
            assert_eq!(visible.len(), 1);
        }
    }
    println!("96 bridge handoffs, {} distinct IOSurfaces", ids.len());
    assert!(ids.len() <= 6);
    visible.clear();
    while in_flight.len() < 6 {
        let converted = send(None, false, 0).unwrap();
        let id = converted.buffer.io_surf().unwrap().id();
        assert!(!in_flight.iter().any(|(held, _)| *held == id));
        let texture = cache
            .texture(
                &converted.buffer,
                None,
                mtl::PixelFormat::Bgra8UNorm,
                1920,
                1080,
                0,
            )
            .unwrap();
        in_flight.push_back((id, texture));
    }
    assert!(send(None, false, 0).is_none());
    in_flight.pop_front();
    assert!(send(None, false, 0).is_some());
    in_flight.clear();
    let effect = send(Some(cap_camera_effects::BlurMode::Light), false, 0).unwrap();
    assert_eq!(effect.dims, (1280, 720));
    assert_eq!(effect.generation, 1);
    let raw = send(None, false, 0).unwrap();
    assert_eq!(raw.dims, (1920, 1080));
    assert_eq!(raw.generation, 2);
    let mirror = send(None, true, 1).unwrap();
    assert!(mirror.mirrored);
    assert_eq!(mirror.generation, 3);
    drop(tx);
    worker.join().unwrap();
}

#[test]
fn backpressured_preview_queue_keeps_older_scenes_valid() {
    let (tx, rx) = flume::bounded::<ConvertJob>(1);
    let (outputs, frames) = flume::bounded(1);
    let worker = std::thread::spawn(move || run_preview_conversion(rx, outputs));
    let device = mtl::Device::sys_default().unwrap();
    let cache = cv::MetalTextureCache::create(None, &device, None).unwrap();
    let producer = std::thread::spawn(move || {
        let sources: Vec<_> = (0..4).map(|seed| source(640, 360, seed)).collect();
        for i in 0..120 {
            let frame = cap_recording::NativeCameraFrame {
                sample_buf: sources[i % 4].sample_buf.clone(),
                timestamp: cap_timestamp::Timestamp::Instant(Instant::now()),
            };
            let settings = ConvertSettings {
                epoch: i as u64 + 1,
                blur_mode: None,
                mirrored: false,
                rebuilds: 0,
            };
            assert!(tx.send(ConvertJob { frame, settings }).is_ok());
        }
    });
    let mut recent = VecDeque::new();
    let mut last = 0;
    let mut delivered = 0;
    while let Ok((frame, settings)) = frames.recv() {
        // Holding the consumer here lets the worker queue the next conversion.
        std::thread::sleep(std::time::Duration::from_millis(2));
        let converted = frame.expect("pool exhausted while fewer than six frames were live");
        assert!(settings.epoch > last);
        last = settings.epoch;
        delivered += 1;
        let id = converted.buffer.io_surf().unwrap().id();
        assert!(!recent.iter().any(|(prior, _)| *prior == id));
        let texture = cache
            .texture(
                &converted.buffer,
                None,
                mtl::PixelFormat::Bgra8UNorm,
                640,
                360,
                0,
            )
            .unwrap();
        recent.push_back((id, texture));
        if recent.len() > 3 {
            recent.pop_front();
        }
    }
    producer.join().unwrap();
    worker.join().unwrap();
    assert_eq!(last, 120);
    println!("120 burst submissions, {delivered} latest-wins conversions, no alias or pool miss");
}
