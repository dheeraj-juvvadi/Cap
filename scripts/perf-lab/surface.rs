use cap_project::{RecordingMeta, StudioRecordingMeta, XY};
use cap_rendering::{
    FrameRenderer, ProjectRecordingsMeta, ProjectUniforms, RecordingSegmentDecoders,
    RenderVideoConstants, RendererLayers, SegmentVideoPaths, ZoomTransformTimeline,
};
use std::{
    hash::{DefaultHasher, Hasher},
    path::PathBuf,
    sync::Arc,
    time::Instant,
};

fn checksum(bytes: &[u8], width: usize, stride: usize, hash: &mut DefaultHasher) {
    for row in bytes.chunks_exact(stride) {
        hash.write(&row[..width]);
    }
}

#[tokio::main]
async fn main() {
    ffmpeg::init().unwrap();
    let args: Vec<_> = std::env::args().collect();
    assert!(
        args.len() >= 6,
        "Usage: measure-raw-composite reference-recording.cap bgra|nv12 WIDTH HEIGHT FRAMES [--verify] [--screen-only]"
    );
    let path = PathBuf::from(&args[1]);
    let mode = &args[2];
    let width: u32 = args[3].parse().unwrap();
    let height: u32 = args[4].parse().unwrap();
    let n: u32 = args[5].parse().unwrap();
    let verify = args.iter().any(|v| v == "--verify");
    let screen_only = args.iter().any(|v| v == "--screen-only");
    let fps = 60;
    let warmup = 30;
    assert!(
        n > 0 && n <= 900,
        "Stay within the reference recording's first segment"
    );
    assert!(width > 0 && height > 0);
    assert!(matches!(mode.as_str(), "bgra" | "nv12"));
    let meta = RecordingMeta::load_for_project(&path).unwrap();
    let studio = meta.studio_meta().unwrap();
    let StudioRecordingMeta::MultipleSegments { inner } = studio else {
        panic!("expected reference recording");
    };
    let segment = &inner.segments[0];
    let cursor = segment.cursor_events(&meta);
    let decoders = RecordingSegmentDecoders::new(
        &meta,
        studio,
        SegmentVideoPaths {
            display: meta.path(&segment.display.path),
            camera: segment.camera.as_ref().map(|c| meta.path(&c.path)),
        },
        0,
        false,
    )
    .await
    .unwrap();
    let recordings = ProjectRecordingsMeta::new(&path, studio).unwrap();
    let constants = RenderVideoConstants::new(&recordings.segments, meta.clone(), studio.clone())
        .await
        .unwrap();
    let mut project = meta.project_config();
    if screen_only {
        project.camera.hide = true;
    }
    let project = Arc::new(project);
    let duration = project.timeline.as_ref().unwrap().duration();
    let mut zoom = ZoomTransformTimeline::from_project(
        &project,
        &cursor,
        duration,
        constants.options.screen_size,
    );
    let mut renderer = FrameRenderer::new(&constants);
    let info = constants._adapter.get_info();
    assert_eq!(
        info.backend,
        wgpu::Backend::Metal,
        "A Metal device is required"
    );
    assert!(
        !constants.is_software_adapter,
        "A hardware adapter is required"
    );
    let mut layers = if mode == "nv12" {
        renderer.enable_nv12_surface_output();
        RendererLayers::new_for_export(&constants.device, &constants.queue, false, &info, true)
    } else {
        RendererLayers::new_for_editor(&constants.device, &constants.queue, false, &info)
    };
    let mut timed_frames = Vec::new();
    let mut checksum_all = DefaultHasher::new();
    let mut dimensions = None;
    let mut frame_cameras = 0;
    let mut frame_hashes = Vec::new();
    for number in 0..n + warmup {
        let time = number as f32 / fps as f32;
        let frames = if number == 0 {
            decoders
                .get_frames_initial(time, !screen_only, true, Default::default())
                .await
        } else {
            decoders
                .get_frames(time, !screen_only, true, Default::default())
                .await
        }
        .unwrap();
        if frames.camera_frame.is_some() {
            frame_cameras += 1;
        }
        assert!(frames.screen_frame.is_some(), "Missing screen at {number}");
        assert_eq!(
            frames.camera_frame.is_some(),
            !screen_only,
            "Camera at {number}"
        );
        zoom.ensure_precomputed_until(time + 1.0 / fps as f32);
        let uniforms = ProjectUniforms::new(
            &constants,
            &project,
            number,
            fps,
            XY::new(width, height),
            &cursor,
            &frames,
            duration,
            &zoom,
        );
        assert_eq!(
            uniforms.frame_layout().camera.is_some(),
            !screen_only,
            "Camera layout at {number}"
        );
        let mut frame_hash = DefaultHasher::new();
        let started = Instant::now();
        let elapsed = match mode.as_str() {
            "bgra" => {
                let output = renderer
                    .render_immediate_bgra_surface(frames, uniforms, &cursor, true, &mut layers)
                    .await
                    .unwrap();
                let elapsed = started.elapsed();
                assert_eq!(output.frame_number, number);
                dimensions = Some((output.width, output.height));
                if verify {
                    unsafe extern "C" {
                        fn CVPixelBufferGetBytesPerRow(buffer: *const std::ffi::c_void) -> usize;
                        fn CVPixelBufferGetBaseAddress(
                            buffer: *const std::ffi::c_void,
                        ) -> *const u8;
                    }
                    let mut buf = output.pixel_buffer.clone();
                    unsafe {
                        buf.lock_base_addr(cidre::cv::pixel_buffer::LockFlags::READ_ONLY)
                            .result()
                            .unwrap();
                        let stride = CVPixelBufferGetBytesPerRow(
                            (buf.as_ref() as *const cidre::cv::PixelBuf).cast(),
                        );
                        let base = CVPixelBufferGetBaseAddress(
                            (buf.as_ref() as *const cidre::cv::PixelBuf).cast(),
                        );
                        let row_len = output.width as usize * 4;
                        assert!(!base.is_null() && stride >= row_len);
                        for y in 0..output.height as usize {
                            frame_hash
                                .write(std::slice::from_raw_parts(base.add(y * stride), row_len));
                        }
                        buf.unlock_lock_base_addr(cidre::cv::pixel_buffer::LockFlags::READ_ONLY);
                    }
                }
                elapsed
            }
            "nv12" => {
                let output = renderer
                    .render_immediate_nv12(frames, uniforms, &cursor, true, &mut layers)
                    .await
                    .unwrap();
                let elapsed = started.elapsed();
                assert_eq!(output.frame_number, number);
                dimensions = Some((output.width, output.height));
                let surface = output.surface.expect("NV12 fell back to CPU readback");
                if verify {
                    surface
                        .with_locked_planes(|y, ys, uv, uvs| {
                            checksum(y, output.width as usize, ys, &mut frame_hash);
                            checksum(uv, output.width as usize, uvs, &mut frame_hash);
                        })
                        .unwrap();
                }
                elapsed
            }
            _ => panic!("unknown mode"),
        };
        if verify {
            let hash = frame_hash.finish();
            checksum_all.write_u64(hash);
            frame_hashes.push(format!("{hash:016x}"));
        }
        if number >= warmup {
            timed_frames.push(elapsed.as_secs_f64() * 1000.0);
        }
    }
    assert_eq!(frame_cameras, if screen_only { 0 } else { n + warmup });
    let mut times = timed_frames.clone();
    times.sort_by(f64::total_cmp);
    println!(
        "{}",
        serde_json::json!({
            "mode": mode,
            "base": [width,height],
            "output": dimensions,
            "adapter": info.name,
            "camera_frames": frame_cameras,
            "frames": n,
            "warmup": warmup,
            "screen_only": screen_only,
            "verified": verify,
            "hash": verify.then(|| format!("{:016x}",checksum_all.finish())),
            "frame_hashes": frame_hashes,
            "median_ms": (times[(times.len()-1)/2] + times[times.len()/2]) * 0.5,
            "p95_ms": times[(times.len()*95).div_ceil(100)-1],
            "mean_ms": times.iter().sum::<f64>() / f64::from(n),
            "times_ms": timed_frames,
        })
    );
}
