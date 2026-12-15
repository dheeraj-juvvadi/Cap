#[path = "../src/composite_frame.rs"]
mod composite_frame;
use composite_frame::{CompositeVideoFramePipeline, CompositeVideoFrameUniforms};
use std::time::Instant;

const WIDTH: u32 = 256;
const HEIGHT: u32 = 160;
const FRAMES: usize = 1024;
const TARGET: wgpu::Extent3d = wgpu::Extent3d {
    width: WIDTH,
    height: HEIGHT,
    depth_or_array_layers: 1,
};

fn main() {
    let started = Instant::now();
    let instance = cap_rendering::create_wgpu_instance_sync();
    let adapter =
        pollster::block_on(instance.request_adapter(&Default::default())).expect("adapter");
    let info = adapter.get_info();
    assert_ne!(info.backend, wgpu::Backend::Noop);
    let (device, queue) =
        pollster::block_on(adapter.request_device(&Default::default())).expect("device");
    let pipelines = CompositeVideoFramePipeline::new_for_export(&device, &info, true);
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
        TARGET,
        wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
    );
    let mut seed = 0x56B832AAC35Au64;
    let mut random = || {
        seed = seed
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        (seed >> 40) as f32 / (1u32 << 24) as f32
    };
    let pixels = (0..WIDTH * HEIGHT * 4)
        .map(|_| (random() * 256.0) as u8)
        .collect::<Vec<_>>();
    let layout = wgpu::TexelCopyBufferLayout {
        offset: 0,
        bytes_per_row: Some(WIDTH * 4),
        rows_per_image: Some(HEIGHT),
    };
    queue.write_texture(source.as_image_copy(), &pixels, layout, TARGET);
    let view = source.create_view(&Default::default());
    let uniforms = CompositeVideoFrameUniforms::default().to_buffer(&device);
    let group = pipelines.bind_group(&device, &uniforms, &view);
    let targets: [_; 2] = std::array::from_fn(|_| {
        texture(
            TARGET,
            wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
        )
    });
    let views = targets
        .each_ref()
        .map(|texture| texture.create_view(&Default::default()));
    let stride = u64::from(WIDTH * HEIGHT * 4);
    let readback = device.create_buffer(&wgpu::BufferDescriptor {
        label: None,
        size: 2 * stride,
        usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
        mapped_at_creation: false,
    });
    let mut full = 0;
    let mut plain = 0;
    let mut visible = 0;
    let mut skipped = 0;
    let mut motion = 0;
    for id in 0..FRAMES {
        let (w, h) = match id % 8 {
            0 => (1.0 + random() * 20.0, 1.0 + random() * 20.0),
            1 => (WIDTH as f32, HEIGHT as f32),
            2 => (
                WIDTH as f32 * random() * 2.0,
                HEIGHT as f32 * random() * 2.0,
            ),
            _ => (40.0 + random() * 95.0, 20.0 + random() * 105.0),
        };
        let (l, t) = match id % 13 {
            0 => (0.0, 0.0),
            1 => (-w - 2.0, 45.0),
            2 => (WIDTH as f32 + 3.0, 30.0),
            3 => (WIDTH as f32 - w, HEIGHT as f32 - h),
            4 => (WIDTH as f32 * 4.0, 30.0),
            _ => (
                (WIDTH as f32 + w) * random() - w,
                (HEIGHT as f32 + h) * random() - h,
            ),
        };
        let mut u = CompositeVideoFrameUniforms {
            crop_bounds: [0.0, 0.0, WIDTH as f32, HEIGHT as f32],
            frame_size: [WIDTH as f32, HEIGHT as f32],
            output_size: [WIDTH as f32, HEIGHT as f32],
            target_bounds: [l, t, l + w, t + h],
            target_size: [w, h],
            border_enabled: if id % 3 != 0 { 1.0 } else { 0.0 },
            border_color: [random(), random(), random(), random()],
            border_width: random() * 28.0,
            rounding_px: random() * w.min(h) * 0.5,
            rounding_type: (id % 2) as f32,
            corner_radii: if id % 5 == 0 {
                [0.0, 0.0, 1.0, 1.0]
            } else {
                [1.0; 4]
            },
            shadow: if id % 7 < 2 { 0.0 } else { random() * 100.0 },
            shadow_size: random() * 100.0,
            shadow_blur: random() * 100.0,
            shadow_opacity: random() * 100.0,
            preserve_source_alpha: (id % 2) as f32,
            opacity: random(),
            mirror_x: ((id / 5) % 2) as f32,
            ..Default::default()
        };
        if id % 12 == 0 {
            u.motion_blur_params = [if id % 24 == 0 { 1.0 } else { 2.0 }, 1.0, 0.13, 0.0];
            u.motion_blur_vector = [random() * 0.25 - 0.125, random() * 0.25 - 0.125];
            u.motion_blur_kernel = ((id / 24) % 2) as f32;
            u.border_enabled = 0.0;
            motion += 1;
        }
        if id % 7 == 4 {
            u.grain_params = [random(), (id % 600) as f32, 1.0, 0.0];
            u.color_adjust_a = [0.1, -0.75, 0.6, 0.25];
        }
        let chosen = if id % 3 == 0 {
            pipelines.render_pipeline()
        } else {
            pipelines.pipeline_for(&u)
        };
        if std::ptr::eq(chosen, pipelines.render_pipeline()) {
            full += 1;
        } else {
            plain += 1;
        }
        u.write_to_buffer(&queue, &uniforms);
        let mut encoder = device.create_command_encoder(&Default::default());
        for (idx, view) in views.iter().enumerate() {
            {
                let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                    color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                        view,
                        resolve_target: None,
                        ops: wgpu::Operations {
                            load: wgpu::LoadOp::Clear(wgpu::Color {
                                r: 1.0,
                                g: 0.0,
                                b: 1.0,
                                a: 1.0,
                            }),
                            store: wgpu::StoreOp::Store,
                        },
                    })],
                    ..Default::default()
                });
                let draw = |pass: &mut wgpu::RenderPass<'_>| {
                    pass.set_pipeline(chosen);
                    pass.set_bind_group(0, &group, &[]);
                    pass.draw(0..3, 0..1);
                };
                if idx == 0 {
                    draw(&mut pass);
                } else {
                    let mut drawn = false;
                    u.draw_in_bounds(&mut pass, TARGET, |pass| {
                        drawn = true;
                        draw(pass);
                    });
                    if !drawn {
                        skipped += 1;
                    }
                }
            }
            encoder.copy_texture_to_buffer(
                targets[idx].as_image_copy(),
                wgpu::TexelCopyBufferInfo {
                    buffer: &readback,
                    layout: wgpu::TexelCopyBufferLayout {
                        offset: stride * idx as u64,
                        ..layout
                    },
                },
                TARGET,
            );
        }
        queue.submit([encoder.finish()]);
        readback
            .slice(..)
            .map_async(wgpu::MapMode::Read, |r| r.expect("map"));
        device.poll(wgpu::PollType::Wait).unwrap();
        {
            let bytes = readback.slice(..).get_mapped_range();
            let (expected, actual) = bytes.split_at(stride as usize);
            if let Some(at) = expected.iter().zip(actual.iter()).position(|(a, b)| a != b) {
                panic!(
                    "case {id}, byte {at}, actual {}, expected {}, uniforms {u:?}",
                    actual[at], expected[at]
                );
            }
            if expected.chunks_exact(4).any(|p| p != [255, 0, 255, 255]) {
                visible += 1;
            }
        }
        readback.unmap();
    }
    assert!(
        visible > FRAMES / 2 && skipped > 0,
        "visible={visible}, skipped={skipped}"
    );
    println!(
        "adapter={} cases={FRAMES} full={full} plain={plain} motion={motion} visible={visible} skipped={skipped} matched_bytes={} elapsed_ms={:.1}",
        info.name,
        stride * FRAMES as u64,
        started.elapsed().as_secs_f64() * 1000.0
    );
}
