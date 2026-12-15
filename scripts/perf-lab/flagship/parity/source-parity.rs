use cap_audio::{AudioStream, ChunkRead, DecodedAudio, ProgressiveAudio};
use cap_enc_ffmpeg::{
    RelocatableSource, SegmentedInput, fragmented_audio::FragmentedAudioFile, remux::remux_file,
};
use cap_media_info::AudioInfo;
use std::{
    env, fs,
    path::Path,
    sync::{Arc, atomic::AtomicBool},
    time::Duration,
};

fn write_aac(dir: &Path) {
    fs::create_dir(dir).unwrap();
    for (name, blocks, channels, hardware) in [
        ("mono", 500_i64, 1, true),
        ("stereo", 770, 2, true),
        ("soft", 252, 1, false),
        ("big", 3300, 2, true),
    ] {
        let path = dir.join(format!("{name}.m4a"));
        let format = ffmpeg::format::Sample::F32(ffmpeg::format::sample::Type::Packed);
        let info = AudioInfo::new_raw(format, 48_000, channels);
        let mut mux =
            FragmentedAudioFile::init_with_encoder_preference(path.clone(), info, hardware)
                .unwrap();
        let codec = mux.encoder().codec_name();
        for block in 0..blocks {
            let mut frame = ffmpeg::frame::Audio::new(format, 1024, info.channel_layout());
            frame.set_rate(48_000);
            for (i, word) in frame.data_mut(0)[..1024 * 4 * usize::from(channels)]
                .chunks_exact_mut(4)
                .enumerate()
            {
                let phase = block as f32 * 1024.0 + i as f32 / channels as f32;
                let value = 0.12_f32 * (phase * std::f32::consts::TAU * 401.0 / 48_000.0).sin();
                word.copy_from_slice(&value.to_ne_bytes());
            }
            mux.queue_frame(
                frame,
                Duration::from_secs_f64(block as f64 * 1024.0 / 48_000.0),
            )
            .unwrap();
        }
        mux.finish().unwrap().unwrap();
        drop(mux);
        remux_file(&path, &dir.join(format!("{name}-final.m4a"))).unwrap();
        println!(
            "{}",
            serde_json::json!({"name":name,"codec":codec,"blocks":blocks,"channels":channels})
        );
    }
}

fn compare_packets(path: &Path) -> usize {
    let file = Path::new(path.file_name().unwrap());
    let src = RelocatableSource::new(path.parent().unwrap().to_owned()).unwrap();
    let mut tracked = SegmentedInput::open_with_read_proof(&src, file, Arc::new(|| false)).unwrap();
    let mut direct = ffmpeg::format::input(path).unwrap();
    let mut count = 0;
    loop {
        let mut a = ffmpeg::Packet::empty();
        let mut b = ffmpeg::Packet::empty();
        let x = tracked.read_packet(&mut a);
        let y = b.read(&mut direct);
        assert_eq!(x, y);
        if x == Err(ffmpeg::Error::Eof) {
            break;
        }
        x.unwrap();
        assert_eq!(a.stream(), b.stream());
        assert_eq!(a.pts(), b.pts());
        assert_eq!(a.dts(), b.dts());
        assert_eq!(a.duration(), b.duration());
        assert!(a.data() == b.data());
        assert!(
            a.side_data()
                .map(|s| (s.kind(), s.data().to_owned()))
                .eq(b.side_data().map(|s| (s.kind(), s.data().to_owned())))
        );
        count += 1;
    }
    assert!(
        tracked
            .take_read_proof()
            .is_some_and(|proof| proof.matches(path, || false))
    );
    count
}

fn reference(path: &Path) -> Result<Vec<u32>, String> {
    let mut stream =
        AudioStream::open(path, Arc::new(AtomicBool::new(false))).map_err(|e| e.to_string())?;
    let mut data = Vec::new();
    while let ChunkRead::Chunk(chunk) = stream.read_chunk(48_000).map_err(|e| e.to_string())? {
        data.extend(chunk.samples.into_iter().map(f32::to_bits));
    }
    Ok(data)
}

fn compare(
    expected: &Result<Vec<u32>, String>,
    actual: &Result<Option<Arc<DecodedAudio>>, String>,
) {
    match (expected, actual) {
        (Ok(data), Ok(Some(decoded))) => assert!(
            decoded
                .sample_slices()
                .flatten()
                .map(|s| s.to_bits())
                .eq(data.iter().copied())
        ),
        (Err(_), Err(_)) => {}
        _ => panic!("Audio loader outcome differed"),
    }
}

#[tokio::main(flavor = "current_thread")]
async fn main() {
    ffmpeg::init().unwrap();
    let mut args = env::args_os().skip(1);
    let mode = args.next().unwrap();
    if mode == "make-aac" {
        return write_aac(Path::new(&args.next().unwrap()));
    }
    assert!(mode == "parity" || mode == "packets");
    for arg in args {
        let path = Path::new(&arg);
        let expected = reference(path);
        let generic = ProgressiveAudio::spawn(path.to_owned(), "test".into());
        compare(&expected, &generic.get().await);
        assert!(generic.completed_for_export().is_none());
        let playback = ProgressiveAudio::spawn_for_playback(path.to_owned(), "test".into());
        let actual = playback.get().await;
        compare(&expected, &actual);
        let disabled = AtomicBool::new(false);
        let cancelled = AtomicBool::new(true);
        let reusable = playback.completed_for_export().is_some_and(|candidate| {
            assert!(Arc::ptr_eq(
                &candidate,
                actual.as_ref().unwrap().as_ref().unwrap()
            ));
            assert!(!candidate.matches_export_source(path, &disabled, &cancelled));
            assert!(!candidate.matches_export_source(path, &cancelled, &disabled));
            candidate.matches_export_source(path, &disabled, &disabled)
        });
        let packets = if mode == "packets" {
            assert!(reusable);
            Some(compare_packets(path))
        } else {
            None
        };
        println!(
            "{}",
            serde_json::json!({
                "name":path.file_name().unwrap().to_str().unwrap(),
                "values":expected.as_ref().ok().map(Vec::len),
                "result":if expected.is_ok(){"identical"}else{"both rejected"},
                "proof":reusable,
                "packets":packets
            })
        );
    }
}
