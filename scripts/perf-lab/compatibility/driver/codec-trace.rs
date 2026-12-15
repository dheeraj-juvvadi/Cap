fn trace_codec_input(frame: &frame::Audio) {
    use std::io::Write;
    let mut f = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(std::env::var_os("CAP_DUMP_CODEC_INPUT").unwrap())
        .unwrap();
    let n =
        frame.samples() * frame.format().bytes() * usize::from(frame.channels()) / frame.planes();
    f.write_all(&frame.pts().unwrap_or(i64::MIN).to_le_bytes())
        .unwrap();
    f.write_all(&(frame.samples() as u64).to_le_bytes())
        .unwrap();
    f.write_all(&(frame.planes() as u64).to_le_bytes()).unwrap();
    f.write_all(&(n as u64).to_le_bytes()).unwrap();
    for plane in 0..frame.planes() {
        f.write_all(&frame.data(plane)[..n]).unwrap();
    }
    let fpcr: u64;
    unsafe {
        std::arch::asm!("mrs {}, fpcr",out(reg) fpcr);
    }
    let mut env = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(std::env::var_os("CAP_DUMP_FPCR").unwrap())
        .unwrap();
    writeln!(&mut env, "{fpcr}").unwrap();
}
