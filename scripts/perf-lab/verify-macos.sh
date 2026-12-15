#!/usr/bin/env bash
set -euo pipefail
base="${1:?Pass the baseline git revision followed by the media paths}"
shift
test "$#" -gt 0
test "$(uname -s)" = Darwin
test -e target/native-deps/include/libavformat/avformat.h
source_file=crates/video-decode/src/avassetreader.rs
git cat-file -e "$base:$source_file"
example=$(mktemp -d crates/video-decode/examples/index-parity-XXXXXX)
cleanup_index_parity() {
    rm -rf -- "$example"
}
trap cleanup_index_parity EXIT
git show "$base:$source_file" > "$example/old.rs"
cp "$source_file" "$example/current.rs"
python3 - "$example" <<'PY'
from pathlib import Path
import sys
folder=Path(sys.argv[1])
for version in ['old','current']:
    source=folder/f'{version}.rs'
    text=source.read_text()
    text+='\nstatic TABLE_READ: std::sync::atomic::AtomicU64=std::sync::atomic::AtomicU64::new(0);\n'
    for line,size in [('file.read_exact(&mut header[..available]).ok()?;', 'available'),('file.read_exact(&mut data).ok()?;', 'data.len()')]:
        assert text.count(line)==1
        text=text.replace(line,line+f'\nTABLE_READ.fetch_add({size} as u64,std::sync::atomic::Ordering::Relaxed);')
    label='let elapsed = build_start.elapsed();'
    assert text.count(label)==1
    text=text.replace(label,label+'''
        let input_bytes = unsafe { (*(*input.as_ptr()).pb).bytes_read } as u64;
        let table_bytes = TABLE_READ.swap(0,std::sync::atomic::Ordering::Relaxed);
        println!("VERSION {}: from_container={from_container} logical reads {} + {} = {} bytes, {} keys",path.display(),input_bytes,table_bytes,input_bytes+table_bytes,keyframes.len());
    '''.replace('VERSION',version))
    source.write_text(text)
PY
cat > "$example/main.rs" <<'RS'
pub mod old;
pub mod current;
use cidre::{cm, cv};
use std::{env, path::PathBuf, sync::Arc};

fn pixels(sample: &mut cm::SampleBuf) -> Vec<u8> {
    let image = sample.image_buf_mut().unwrap();
    assert_eq!(image.pixel_format(), cv::PixelFormat::_420V);
    let mut bytes = Vec::with_capacity(image.width() * image.height() * 3 / 2);
    let flags = cv::pixel_buffer::LockFlags::READ_ONLY;
    unsafe {
        image.lock_base_addr(flags).result().unwrap();
        for plane in [0, 1] {
            let stride = image.plane_bytes_per_row(plane);
            let width = image.plane_width(plane) * (1 + plane);
            let base = image.plane_base_address(plane);
            assert!(stride >= width && !base.is_null());
            for row in 0..image.plane_height(plane) {
                bytes.extend_from_slice(std::slice::from_raw_parts(base.add(row * stride), width));
            }
        }
        image.unlock_lock_base_addr(flags);
    }
    bytes
}

fn main() {
    ffmpeg::init().unwrap();
    let rt = tokio::runtime::Runtime::new().unwrap();
    let mut total = 0;
    let mut frames = 0;
    let mut byte_total = 0;
    for input in env::args().skip(1) {
        let _pool = cidre::objc::AutoreleasePoolPage::push();
        let path = PathBuf::from(&input).canonicalize().unwrap();
        let left = old::KeyframeIndex::build(&path).unwrap();
        let right = current::KeyframeIndex::build(&path).unwrap();
        assert_eq!(left.keyframes(), right.keyframes());
        let duration = left.duration_secs();
        let mut a = old::AVAssetReaderDecoder::new_with_keyframe_index(
            path.clone(),
            rt.handle().clone(),
            0.0,
            Some(Arc::new(left)),
        )
        .unwrap();
        let mut b = current::AVAssetReaderDecoder::new_with_keyframe_index(
            path.clone(),
            rt.handle().clone(),
            0.0,
            Some(Arc::new(right)),
        )
        .unwrap();
        let mut checked = 0;
        for frac in [
            0.0, 0.9, 0.4, 0.01, 0.999, 0.123, 0.872, 0.60, 0.015, 0.8, 0.105, 0.57, 0.52, 0.888,
            0.745, 0.33,
        ] {
            let _pool = cidre::objc::AutoreleasePoolPage::push();
            let requested = (frac * duration) as f32;
            a.reset(requested).unwrap();
            b.reset(requested).unwrap();
            assert_eq!(a.current_position_secs(), b.current_position_secs());
            let mut a_frames = a.frames();
            let mut b_frames = b.frames();
            let mut reached = false;
            let mut decoded = 0;
            for _ in 0..360 {
                let aa = a_frames.next();
                let bb = b_frames.next();
                assert_eq!(aa.is_some(), bb.is_some());
                let Some(aa) = aa else {
                    assert!(decoded > 0, "no sample provided at {requested} for {input}");
                    eprintln!(
                        "{input} {requested}: both readers reached EOF after {decoded} samples"
                    );
                    reached = true;
                    break;
                };
                let mut aa = aa.unwrap();
                let mut bb = bb.unwrap().unwrap();
                let (ta, tb) = (aa.pts(), bb.pts());
                assert_eq!((ta.value, ta.scale), (tb.value, tb.scale));
                let (da, db) = (aa.duration(), bb.duration());
                assert_eq!((da.value, da.scale), (db.value, db.scale));
                let time = ta.value as f64 / ta.scale as f64;
                let x = pixels(&mut aa);
                let y = pixels(&mut bb);
                assert!(
                    x == y,
                    "{input} request={requested} got different pixels at {time}"
                );
                byte_total += x.len();
                frames += 1;
                decoded += 1;
                if time + da.value as f64 / da.scale as f64 > f64::from(requested)
                    || time >= f64::from(requested)
                {
                    reached = true;
                    break;
                }
            }
            total += 1;
            checked += 1;
            assert!(reached, "request {requested} not reached for {input}");
        }
        println!("{input}: {checked} seeks matched, including all target Y and UV bytes");
    }
    println!(
        "All {total} seeks matched across {frames} decoded frames, {byte_total} active NV12 bytes"
    );
}
RS
export DYLD_LIBRARY_PATH="$PWD/target/native-deps/lib${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}"
cargo run -j 3 --locked -p cap-video-decode --example "${example##*/}" --config 'profile.dev.package.cap-video-decode.opt-level=3' -- "$@"
