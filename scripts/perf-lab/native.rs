use cap_enc_avfoundation::{MP4Encoder, QueueFrameError};
use cap_media_info::{RawVideoFormat, VideoInfo};
use cap_video_decode::AVAssetReaderDecoder;
use std::{
    env,
    path::PathBuf,
    time::{Duration, Instant},
};

fn main() {
    std::thread::spawn(encode).join().unwrap();
}

fn encode() {
    ffmpeg::init().unwrap();
    let mut args = env::args().skip(1);
    let path = PathBuf::from(args.next().unwrap()).canonicalize().unwrap();
    let output = std::path::absolute(args.next().unwrap()).unwrap();
    let fps: u32 = args.next().unwrap().parse().unwrap();
    let count: u32 = args.next().unwrap().parse().unwrap();
    let mode = args.next().unwrap_or_else(|| "ultra".into());
    let _pool = cidre::objc::AutoreleasePoolPage::push();
    let rt = tokio::runtime::Runtime::new().unwrap();
    let mut source = AVAssetReaderDecoder::new(path, rt.handle().clone()).unwrap();
    let info = VideoInfo::from_raw(RawVideoFormat::Nv12, source.width(), source.height(), fps);
    let mut enc = (if mode == "ultra" {
        MP4Encoder::init_ultra(output, info, None, None)
    } else {
        MP4Encoder::init(output, info, None, None)
    })
    .unwrap();
    let mut index = 0u32;
    let source_start = Instant::now();
    while index < count {
        let _pool = cidre::objc::AutoreleasePoolPage::push();
        let before = index;
        for frame in source.frames() {
            let frame = frame.unwrap();
            let now = Duration::from_secs_f64(index as f64 / fps as f64);
            let start = Instant::now();
            loop {
                match enc.queue_video_frame(frame.clone(), now) {
                    Ok(()) => break,
                    Err(QueueFrameError::NotReadyForMore)
                        if start.elapsed() < Duration::from_secs(5) =>
                    {
                        std::thread::yield_now()
                    }
                    Err(e) => panic!("frame {index}: {e:?}"),
                }
            }
            index += 1;
            if index == count {
                break;
            }
        }
        if index == before {
            panic!("input empty");
        }
        eprintln!("queued {index} in {:?}", source_start.elapsed());
        if index < count {
            source.reset(0.0).unwrap();
        }
    }
    enc.finish(Some(Duration::from_secs_f64(index as f64 / fps as f64)))
        .unwrap();
}
