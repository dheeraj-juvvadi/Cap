#![allow(dead_code, unused_imports)]
#[path = "mask-before.rs"]
mod baseline;
#[path = "mask-candidate.rs"]
mod candidate;

use std::{
    hint::black_box,
    time::{Duration, Instant},
};

struct Frame {
    mask: Vec<f32>,
    bgra: Vec<u8>,
}

fn frames(w: usize, h: usize, noise: bool) -> Vec<Frame> {
    let mut state = 0x34de1745u32;
    let mut random = || {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        state as u8
    };
    (0..24)
        .map(|step| {
            let mut mask = Vec::with_capacity(w * h);
            let mut bgra = Vec::with_capacity(w * h * 4);
            let cx = 0.5 + 0.08 * (step as f32 * 0.31).sin();
            for y in 0..h {
                let sy = y as f32 / h as f32;
                for x in 0..w {
                    let sx = x as f32 / w as f32 - cx;
                    let ellipse = |x: f32, y: f32, a: f32, b: f32| {
                        (1.0 - (x / a).powi(2) - (y / b).powi(2)) * 7.0
                    };
                    let head = ellipse(sx, sy - 0.35, 0.155, 0.29);
                    let body = ellipse(sx, sy - 1.04, 0.35, 0.49);
                    let hand = ellipse(sx + 0.35, sy - 0.42, 0.038, 0.08);
                    let logo = ellipse(sx - 0.08, sy - 0.80, 0.03, 0.025);
                    let speck = ellipse(sx - 0.30, sy - 0.35, 0.045, 0.033).min(0.7);
                    let value = if noise {
                        f32::from(random()) / 255.0
                    } else {
                        head.max(body)
                            .max(hand)
                            .max(speck)
                            .min(1.0 - logo)
                            .clamp(0., 1.)
                    };
                    mask.push(value);
                    let c = (value * 220.) as u8;
                    bgra.extend_from_slice(&[c + random() % 8, c + 10, c + random() % 4, 255]);
                }
            }
            Frame { mask, bgra }
        })
        .collect()
}

fn run(w: usize, h: usize, fill: bool, noise: bool) {
    let src = frames(w, h, noise);
    let mut before = baseline::MaskRefiner::new(w, h);
    let mut after = candidate::MaskRefiner::new(w, h);
    let mut previous = vec![0.; w * h];
    let mut left = vec![0.; w * h];
    let mut right = left.clone();
    let mut a = vec![0; w * h * 4];
    let mut b = a.clone();
    let mut timings = [Vec::new(), Vec::new()];
    for round in 0..=8 {
        let mut totals = [Duration::ZERO; 2];
        for (i, f) in src.iter().enumerate() {
            left.copy_from_slice(&f.mask);
            right.copy_from_slice(&f.mask);
            a.copy_from_slice(&f.bgra);
            b.copy_from_slice(&f.bgra);
            for step in 0..2 {
                let side = (i + round + step) % 2;
                let start = Instant::now();
                if side == 0 {
                    if fill {
                        before.fill_holes(black_box(&mut left), w * h * 3 / 400);
                    }
                    before.refine(black_box(&mut left), &previous, &mut a, i != 0);
                } else {
                    if fill {
                        after.fill_holes(black_box(&mut right), w * h * 3 / 400);
                    }
                    after.refine(black_box(&mut right), &previous, &mut b, i != 0);
                }
                totals[side] += start.elapsed();
            }
            assert!(
                left.iter()
                    .zip(&right)
                    .all(|(a, b)| a.to_bits() == b.to_bits()),
                "round {round}, frame {i}"
            );
            assert!(a == b, "history differs");
            previous.copy_from_slice(&left);
        }
        if round > 0 {
            for (samples, total) in timings.iter_mut().zip(totals) {
                samples.push(total.as_secs_f64() * 1e6 / src.len() as f64);
            }
        }
    }
    println!("{w}x{h} fill_holes={fill} noise={noise} exact f32 and history, 24 frames per round");
    for (name, times) in ["before", "after"].into_iter().zip(&mut timings) {
        println!("{name} round mean us/frame {times:.2?}");
        times.sort_by(f64::total_cmp);
        let mid = times.len() / 2;
        println!(
            "{name} median {:.2} us/frame",
            (times[mid - 1] + times[mid]) / 2.
        );
    }
}

#[test]
fn compare_components() {
    run(512, 384, true, false);
    run(256, 256, false, false);
    run(512, 384, true, true);
}
