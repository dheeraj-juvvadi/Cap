"""Instrument the exact Metal command buffer in a disposable copy of 243463d6c."""
from pathlib import Path
here=Path(__file__).resolve().parent
def patch(s,a,b):
    assert s.count(a)==1, a
    return s.replace(a,b)
p=Path("vendor/wgpu-hal/src/metal/mod.rs")
s=patch(p.read_text(),"pub struct Api;","""pub struct Api;
pub static LAB_FRAME: atomic::AtomicU64 = atomic::AtomicU64::new(0);
pub static LAB_BOUNDS: atomic::AtomicBool = atomic::AtomicBool::new(false);
pub static LAB_COUNT: atomic::AtomicU64 = atomic::AtomicU64::new(0);
pub fn lab_time() -> u128 { time::PresentationTimer::new().get_timestamp_ns() }""")
s=patch(s,'let block = block::ConcreteBlock::new(move |_cmd_buf| {','''let number = LAB_FRAME.load(atomic::Ordering::Relaxed);
                let block = block::ConcreteBlock::new(move |cmd_buf: &metal::CommandBufferRef| {''')
s=patch(s,'completed_value.store(signal_value, atomic::Ordering::Release);','''completed_value.store(signal_value, atomic::Ordering::Release);
                    if number != 0 {
                        use objc::{msg_send, sel, sel_impl};
                        let completed = lab_time();
                        let start: f64 = unsafe { msg_send![cmd_buf, GPUStartTime] };
                        let end: f64 = unsafe { msg_send![cmd_buf, GPUEndTime] };
                        std::eprintln!("GPU {number} {signal_value} {:.0} {:.0} {completed}", start*1e9,end*1e9);
                    }''')
p.write_text(s)
src=Path('crates/rendering/src')
p=src/'composite_frame.rs'
s=patch(p.read_text(),'if !cfg!(target_os = "macos") {','if !wgpu_hal::metal::LAB_BOUNDS.load(std::sync::atomic::Ordering::Relaxed) {')
s=patch(s,'        pass.set_scissor_rect(x, y, width, height);','''        wgpu_hal::metal::LAB_COUNT.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        pass.set_scissor_rect(x, y, width, height);''')
p.write_text(s)
p=src/'frame_pipeline.rs'
p.write_text(patch(p.read_text(),'''    let submission = queue.submit(std::iter::once(encoder.finish()));
    if let Some(phase) = &phase {
        phase.mark("submit_returned");
    }
    let result = pending.wait(device, submission).await;''','''    let cb = encoder.finish();
    let number = wgpu_hal::metal::LAB_FRAME.load(std::sync::atomic::Ordering::Relaxed);
    let t0 = wgpu_hal::metal::lab_time();
    let submission = queue.submit([cb]);
    let t1 = wgpu_hal::metal::lab_time();
    if let Some(phase) = &phase {
        phase.mark("submit_returned");
    }
    let result = pending.wait(device, submission).await;
    let t2 = wgpu_hal::metal::lab_time();
    eprintln!("CPU {number} {t0} {t1} {t2}");'''))
driver=(here/'surface.rs').read_text()
driver=patch(driver,'    for number in 0..n + warmup {','''    use std::sync::atomic::Ordering::Relaxed;
    use wgpu_hal::metal::{LAB_FRAME,LAB_BOUNDS,LAB_COUNT,lab_time};
    let plan = std::env::var("LAB_PLAN").unwrap();
    assert!(matches!(plan.as_str(),"full"|"clip"|"pair"|"sham"));
    let seed: u32 = std::env::var("LAB_SEED").unwrap().parse().unwrap();
    let paced = args.iter().any(|v| v == "--paced");
    let mut deadline = Instant::now();
    for number in 0..n + warmup {
        if paced {
            std::thread::sleep(deadline.saturating_duration_since(Instant::now()));
            deadline=Instant::now()+std::time::Duration::from_secs_f64(1.0/fps as f64);
        }''')
driver=patch(driver,'        let mut frame_hash = DefaultHasher::new();','''        let forward = ((number/2).wrapping_add(seed).wrapping_mul(0x85ebca6b).rotate_left(13) & 1)^(number&1)==0;
        let passes = if plan=="pair" || plan=="sham" {2} else {1};
        for pos in 0..passes {
        let id = u64::from(number)*2+pos+1;
        let bounded = match plan.as_str() {"full" => false, "clip"=>true,_=> (pos==0) == forward };
        LAB_BOUNDS.store(bounded && plan!="sham",Relaxed);
        LAB_COUNT.store(0, Relaxed);
        let frames=frames.clone();
        let uniforms=uniforms.clone();
        LAB_FRAME.store(id,Relaxed);
        let start=lab_time();
        let mut frame_hash = DefaultHasher::new();''')
driver=patch(driver,'''        if verify {
            let hash = frame_hash.finish();''','''        let stop=lab_time();
        LAB_FRAME.store(0, Relaxed);
        eprintln!("FRAME {id} {number} {pos} {} {} {start} {stop} {}",u8::from(bounded),LAB_COUNT.load(Relaxed),elapsed.as_nanos());
        if verify {
            let hash = frame_hash.finish();''')
driver=patch(driver,'    assert_eq!(frame_cameras,','    }\n    assert_eq!(frame_cameras,')
driver=driver.replace(' / f64::from(n),',' / times.len() as f64,')
(src.parent/'examples/metal-timestamps.rs').write_text(driver)
