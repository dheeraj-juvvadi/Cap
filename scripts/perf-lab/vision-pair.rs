#![allow(dead_code)]
#[path = "mask-candidate.rs"]
mod mask_refinement;
#[path = "mask-before.rs"]
mod reference_refiner;

use cidre::objc;
use std::io::Read;
use std::time::Instant;
fn now() -> f64 {
    let mut stamp = libc::timespec {
        tv_sec: 0,
        tv_nsec: 0,
    };
    assert_eq!(
        unsafe { libc::clock_gettime(libc::CLOCK_THREAD_CPUTIME_ID, &mut stamp) },
        0
    );
    stamp.tv_sec as f64 * 1e6 + stamp.tv_nsec as f64 * 1e-3
}

macro_rules! run {
    () => {
        pub(super) struct Runner(Session, VisionJob);
        impl Runner {
            pub(super) fn new() -> Self {
                Self(Session::new(), VisionJob::new())
            }
            pub(super) fn step(
                &mut self,
                frame: &arc::R<cv::PixelBuf>,
                bgra: Option<&[u8]>,
                reset: bool,
            ) -> [f64; 2] {
                if reset {
                    self.0.reset();
                }
                if let Some(input) = bgra {
                    self.1.bgra.clear();
                    self.1.bgra.extend_from_slice(input);
                    self.1.dimensions = (frame.width() as u32, frame.height() as u32);
                    self.1.input = VisionInput::Pixels;
                } else {
                    self.1.input = VisionInput::PixelBuffer(SharedPixelBuffer(frame.clone()));
                }
                let cpu = super::now();
                let wall = super::Instant::now();
                self.0.segment(&mut self.1).unwrap();
                [super::now() - cpu, wall.elapsed().as_secs_f64() * 1e6]
            }
            pub(super) fn dims(&self) -> (u32, u32) {
                self.1.mask_dimensions
            }
            pub(super) fn mask(&self) -> &[u8] {
                &self.1.mask
            }
            pub(super) fn f32_bits(&self) -> impl Iterator<Item = u32> {
                self.0.cleanup.previous.iter().copied().map(f32::to_bits)
            }
        }
    };
}
mod reference {
    include!("before-pair.rs");
    run!();
}
mod candidate {
    include!("after.rs");
    run!();
    pub(super) fn frame(w: usize, h: usize) -> arc::R<cv::PixelBuf> {
        create_input(w, h).unwrap()
    }
    pub(super) fn write(frame: &mut cv::PixelBuf, data: &[u8]) {
        write_bgra(frame, data, frame.width(), frame.height()).unwrap()
    }
    impl Runner {
        pub(super) fn instances(&self) -> usize {
            if let Request::Instances(request) = &self.0.request {
                request
                    .results()
                    .and_then(|r| r.first().map(|o| o.all_instances().len() + 1))
                    .unwrap_or(0)
            } else {
                0
            }
        }
    }
}
fn main() {
    let (width, height) = (960, 540);
    let mut data = vec![0u8; width * height * 4];
    let mut frame = candidate::frame(width, height);
    let mut input = std::io::stdin().lock();
    let mut old = reference::Runner::new();
    let mut new = candidate::Runner::new();
    let mut counts = [0; 4];
    let mut pairs = vec![];
    let mut n = 0;
    let pixels = std::env::var_os("PIXELS").is_some();
    while input.read_exact(&mut data).is_ok() {
        n += 1;
        objc::ar_pool(|| {
            candidate::write(&mut frame, &data);
            let data = pixels.then_some(data.as_slice());
            let mut timing = [[0.0; 2]; 2];
            for step in 0..2 {
                let reset = n == 32 || n == 64;
                let i = (n + step) % 2;
                timing[i] = if i == 0 {
                    old.step(&frame, data, reset)
                } else {
                    new.step(&frame, data, reset)
                };
            }
            counts[new.instances().min(3)] += 1;
            assert_eq!(old.dims(), new.dims());
            let count = old
                .mask()
                .iter()
                .zip(new.mask())
                .filter(|(a, b)| a != b)
                .count();
            assert!(
                old.mask() == new.mask(),
                "frame {n} has {count} inconsistent u8 values"
            );
            assert!(
                old.f32_bits().eq(new.f32_bits()),
                "frame {n} f32 outputs differ"
            );
            if n > 4 {
                pairs.push(timing)
            }
        })
    }
    assert_eq!(
        n,
        std::env::args().nth(1).unwrap().parse::<usize>().unwrap()
    );
    let kind = std::env::args().nth(2).unwrap();
    match kind.as_str() {
        "single" => assert!(counts[2] > 0, "no single-person observation"),
        "multi" => assert!(counts[3] > 0, "no multi-person observation"),
        "empty" => assert_eq!(counts[2] + counts[3], 0),
        "fallback" => assert_eq!(
            std::env::var("CAP_CAMERA_SEGMENTATION").unwrap(),
            "vision-segmentation"
        ),
        _ => panic!("unknown scene {kind}"),
    }
    println!(
        "frames={n} no observation,empty,single,multi={counts:?} pixels={pixels} f32 and u8 identical"
    );
    for k in 0..2 {
        for v in 0..2 {
            let mut times = pairs.iter().map(|p| p[v][k]).collect::<Vec<_>>();
            times.sort_by(f64::total_cmp);
            let n = times.len();
            println!(
                "{} {} mean={:.2}us p10={:.2} p50={:.2} p90={:.2} n={n}",
                ["cpu", "wall"][k],
                ["before", "after"][v],
                times.iter().sum::<f64>() / (n as f64),
                times[n / 10],
                times[n / 2],
                times[n * 9 / 10]
            );
        }
    }
}
