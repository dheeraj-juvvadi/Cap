//! Lab-only fixture writer. Install under crates/export/examples/record-aac.rs.
//! Usage: record-aac fragmented.m4a seconds channels source.f32le [finalized.m4a]
//! Supply interleaved 48 kHz f32le PCM. Short input is looped sample-exactly.
use anyhow::{Context, Result, ensure};
use cap_enc_ffmpeg::{fragmented_audio::FragmentedAudioFile, remux::remux_file};
use cap_media_info::AudioInfo;
use ffmpeg::{
    format::{Sample, sample::Type},
    frame,
};
use std::{fs, path::Path, time::Duration};

const RATE: u32 = 48_000;
const BLOCK: usize = 480;

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    ensure!(
        matches!(args.len(), 4 | 5),
        "record-aac fragmented.m4a seconds channels source.f32le [finalized.m4a]"
    );
    let path = Path::new(&args[0]);
    let seconds: u64 = args[1].to_str().context("invalid duration")?.parse()?;
    let channels: u16 = args[2].to_str().context("invalid channels")?.parse()?;
    ensure!(
        matches!(channels, 1 | 2) && seconds > 0,
        "expected mono/stereo, positive seconds"
    );
    let final_path = args.get(4).map(Path::new);
    for output in std::iter::once(path).chain(final_path) {
        ensure!(
            output.extension().is_some_and(|s| s == "m4a"),
            "output must end in .m4a"
        );
        ensure!(
            matches!(fs::symlink_metadata(output), Err(e) if e.kind() == std::io::ErrorKind::NotFound),
            "will not overwrite {}",
            output.display()
        );
        if let Some(dir) = output.parent() {
            fs::create_dir_all(dir)?;
        }
    }
    let pcm = fs::read(&args[3])?;
    let bytes_per_frame = 4 * usize::from(channels);
    ensure!(
        !pcm.is_empty() && pcm.len() % bytes_per_frame == 0,
        "invalid interleaved f32le source"
    );
    let blocks = seconds.checked_mul(100).context("duration overflow")?;
    ffmpeg::init()?;
    let format = Sample::F32(Type::Packed);
    let info = AudioInfo::new_raw(format, RATE, channels);
    let mut writer = FragmentedAudioFile::init(path.to_owned(), info)?;
    let codec = writer.encoder().codec_name();
    let mut pos = 0;
    for block in 0..blocks {
        let mut frame = frame::Audio::new(format, BLOCK, info.channel_layout());
        frame.set_rate(RATE);
        let mut dst = &mut frame.data_mut(0)[..BLOCK * bytes_per_frame];
        while !dst.is_empty() {
            let n = dst.len().min(pcm.len() - pos);
            dst[..n].copy_from_slice(&pcm[pos..pos + n]);
            pos = (pos + n) % pcm.len();
            dst = &mut dst[n..];
        }
        writer.queue_frame(frame, Duration::from_millis(block * 10))?;
    }
    writer.finish()??;
    drop(writer);
    let finalized_bytes = if let Some(dst) = final_path {
        ensure!(
            !dst.try_exists()?,
            "fragmented and finalized paths must differ"
        );
        remux_file(path, dst)?;
        Some(fs::metadata(dst)?.len())
    } else {
        None
    };
    println!(
        "{}",
        serde_json::json!({
            "encoder":codec, "seconds":seconds, "channels":channels, "sample_rate": RATE,
            "source_frames":pcm.len() / bytes_per_frame,
            "fragmented_bytes":fs::metadata(path)?.len(), "finalized_bytes":finalized_bytes,
        })
    );
    Ok(())
}
