mod composite {
    include!(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/src/composite_frame.rs"
    ));

    pub fn draw_area(uniforms: &CompositeVideoFrameUniforms, target: wgpu::Extent3d) -> [u32; 4] {
        uniforms
            .scissor(target)
            .unwrap_or([0, 0, target.width, target.height])
    }
}

use composite::{CompositeVideoFramePipeline, CompositeVideoFrameUniforms};
use std::time::Instant;

const SOURCE: wgpu::Extent3d = wgpu::Extent3d {
    width: 1920,
    height: 1080,
    depth_or_array_layers: 1,
};

fn camera(target: wgpu::Extent3d) -> CompositeVideoFrameUniforms {
    let base = cap_project::Camera::default();
    let shadow = base.advanced_shadow.unwrap();
    let (w, h) = (target.width as f32, target.height as f32);
    let margin = 50.0 * h / 1080.0;
    let side = (w.min(h) * (base.size / 100.0) + margin).round();
    let right = w - margin;
    let bottom = h - margin;
    CompositeVideoFrameUniforms {
        frame_size: [1920.0, 1080.0],
        output_size: [w, h],
        crop_bounds: [422.0, 2.0, 1498.0, 1078.0],
        target_bounds: [right - side, bottom - side, right, bottom],
        target_size: [side, side],
        rounding_px: base.rounding / 100.0 * 0.5 * side,
        rounding_type: match base.rounding_type {
            cap_project::CornerStyle::Rounded => 0.0,
            cap_project::CornerStyle::Squircle => 1.0,
        },
        shadow: base.shadow,
        shadow_size: shadow.size,
        shadow_opacity: shadow.opacity,
        shadow_blur: shadow.blur,
        border_width: 0.0,
        ..Default::default()
    }
}

fn median(samples: &[f64]) -> f64 {
    let mut copy = samples.to_owned();
    copy.sort_by(f64::total_cmp);
    (copy[(copy.len() - 1) / 2] + copy[copy.len() / 2]) / 2.0
}

fn main() {
    let instance = cap_rendering::create_wgpu_instance_sync();
    let adapter =
        pollster::block_on(instance.request_adapter(&Default::default())).expect("adapter");
    let info = adapter.get_info();
    assert_eq!(info.backend, wgpu::Backend::Metal);
    let (device, queue) =
        pollster::block_on(adapter.request_device(&Default::default())).expect("device");
    let compositor = CompositeVideoFramePipeline::new_for_export(&device, &info, true);
    let texture = |size, usage| {
        device.create_texture(&wgpu::TextureDescriptor {
            label: None,
            size,
            format: wgpu::TextureFormat::Rgba8Unorm,
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            usage,
            view_formats: &[],
        })
    };
    let source = texture(
        SOURCE,
        wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
    );
    let mut pixels = Vec::with_capacity((SOURCE.width * SOURCE.height * 4) as usize);
    for y in 0..SOURCE.height {
        for x in 0..SOURCE.width {
            pixels.extend_from_slice(&[x as u8, y as u8, ((x * 13 + y * 17) % 253) as u8, 255]);
        }
    }
    queue.write_texture(
        source.as_image_copy(),
        &pixels,
        wgpu::TexelCopyBufferLayout {
            offset: 0,
            bytes_per_row: Some(SOURCE.width * 4),
            rows_per_image: Some(SOURCE.height),
        },
        SOURCE,
    );
    let source_view = source.create_view(&Default::default());
    let uniform_buffer = CompositeVideoFrameUniforms::default().to_buffer(&device);
    let group = compositor.bind_group(&device, &uniform_buffer, &source_view);
    let quick = std::env::args().any(|a| a == "--quick");
    let (pairs, batch, warmup) = if quick { (3, 1, 1) } else { (21, 8, 4) };
    for (width, height) in [(1920, 1080), (3840, 2160)] {
        let target = wgpu::Extent3d {
            width,
            height,
            depth_or_array_layers: 1,
        };
        let output = texture(
            target,
            wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
        );
        let view = output.create_view(&Default::default());
        let readback = device.create_buffer(&wgpu::BufferDescriptor {
            label: None,
            size: u64::from(width * height * 4),
            usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
            mapped_at_creation: false,
        });
        let bubble = camera(target);
        let zoom = CompositeVideoFrameUniforms {
            motion_blur_params: [2.0, 1.0, 0.06, 0.0],
            motion_blur_kernel: 1.0,
            ..bubble
        };
        let full = CompositeVideoFrameUniforms {
            crop_bounds: [2.0, 2.0, 1918.0, 1078.0],
            target_bounds: [0.0, 0.0, width as f32, height as f32],
            target_size: [width as f32, height as f32],
            rounding_px: 0.0,
            shadow: 0.0,
            ..bubble
        };
        for (name, uniforms) in [
            ("camera", bubble),
            ("full-control", full),
            ("motion-control", zoom),
        ] {
            let pipeline = compositor.pipeline_for(&uniforms);
            uniforms.write_to_buffer(&queue, &uniform_buffer);
            let draw = |pass: &mut wgpu::RenderPass<'_>| {
                pass.set_pipeline(pipeline);
                pass.set_bind_group(0, &group, &[]);
                pass.draw(0..3, 0..1);
            };
            let measure = |bounded: bool, repetitions: u32| {
                let start = Instant::now();
                let mut encoder = device.create_command_encoder(&Default::default());
                for _ in 0..repetitions {
                    let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                        color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                            view: &view,
                            resolve_target: None,
                            ops: wgpu::Operations {
                                load: wgpu::LoadOp::Clear(wgpu::Color::WHITE),
                                store: wgpu::StoreOp::Store,
                            },
                        })],
                        ..Default::default()
                    });
                    if bounded {
                        uniforms.draw_in_bounds(&mut pass, target, draw);
                    } else {
                        draw(&mut pass);
                    }
                }
                let submission = queue.submit([encoder.finish()]);
                device
                    .poll(wgpu::PollType::WaitForSubmissionIndex(submission))
                    .unwrap();
                start.elapsed().as_secs_f64() * 1000.0 / f64::from(repetitions)
            };
            let rendered_bytes = |bounded| {
                measure(bounded, 1);
                let mut encoder = device.create_command_encoder(&Default::default());
                encoder.copy_texture_to_buffer(
                    output.as_image_copy(),
                    wgpu::TexelCopyBufferInfo {
                        buffer: &readback,
                        layout: wgpu::TexelCopyBufferLayout {
                            offset: 0,
                            bytes_per_row: Some(width * 4),
                            rows_per_image: Some(height),
                        },
                    },
                    target,
                );
                queue.submit([encoder.finish()]);
                readback
                    .slice(..)
                    .map_async(wgpu::MapMode::Read, |r| r.expect("map"));
                device.poll(wgpu::PollType::Wait).unwrap();
                let pixels = readback.slice(..).get_mapped_range().to_vec();
                readback.unmap();
                pixels
            };
            let expected = rendered_bytes(false);
            assert!(expected.iter().any(|&b| b != 255), "must render the camera");
            assert!(
                expected == rendered_bytes(true),
                "pixel mismatch in {name} at {width}x{height}"
            );
            drop(expected);
            let mut before = Vec::new();
            let mut after = Vec::new();
            for i in 0..pairs + warmup {
                let (old, new) = if i % 2 == 0 {
                    (measure(false, batch), measure(true, batch))
                } else {
                    let new = measure(true, batch);
                    (measure(false, batch), new)
                };
                if i >= warmup {
                    before.push(old);
                    after.push(new);
                }
            }
            let a = median(&before);
            let b = median(&after);
            let area = composite::draw_area(&uniforms, target);
            println!(
                "{}",
                serde_json::json!({
                    "case":name,"output":[width,height],"adapter":info.name,"pipeline":if std::ptr::eq(pipeline,compositor.render_pipeline()) {"full"} else {"plain"},
                    "target_bounds":uniforms.target_bounds,"scissor":area,"raster_area_pct":100.0 * f64::from(area[2]*area[3]) / f64::from(width*height),
                    "pairs":pairs,"warmup_pairs":warmup,"batch":batch,"before_ms":a,"after_ms":b,"reduction_pct":(1.0-b/a)*100.0,
                    "faster_pairs":before.iter().zip(after.iter()).filter(|(x,y)|x>y).count(),
                    "verified_bytes":width*height*4,"before_samples":before,"after_samples":after
                })
            );
        }
    }
}
