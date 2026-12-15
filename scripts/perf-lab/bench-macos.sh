#!/usr/bin/env bash
set -euo pipefail
base="${1:?Pass the baseline git revision as the first argument}"
shift
test "$(uname -s)" = Darwin
test -e target/native-deps/include/libavformat/avformat.h
source_file=crates/video-decode/src/avassetreader.rs
git cat-file -e "$base:$source_file"
work=$(mktemp -d "${TMPDIR:-/tmp}/cap-keyframe.XXXXXX")
example=$(mktemp -d crates/video-decode/examples/keyframe-comparison-XXXXXX)
cleanup_keyframe_comparison() {
    rm -rf -- "$example" "$work"
}
trap cleanup_keyframe_comparison EXIT
git show "$base:$source_file" > "$example/previous.rs"
git rev-parse "$base" HEAD
git hash-object "$source_file"
rustc -V
sw_vers
sysctl -n machdep.cpu.brand_string
cat > "$example/main.rs" <<'RS'
pub mod previous;

use cap_video_decode::KeyframeIndex;
use std::{env, path::Path, time::Instant};

fn measure<T>(build: impl FnOnce() -> T) -> (T, f64) {
    let start = Instant::now();
    let result = build();
    (result, start.elapsed().as_secs_f64() * 1_000.0)
}

fn main() {
    ffmpeg::init().unwrap();
    for arg in env::args().skip(1) {
        let path = Path::new(&arg);
        let before = || measure(|| previous::KeyframeIndex::build(path).unwrap());
        let after = || measure(|| KeyframeIndex::build(path).unwrap());
        let mut old_times = Vec::new();
        let mut new_times = Vec::new();
        let mut count = 0;
        for round in 0..=10 {
            let ((old, old_ms), (new, new_ms)) = if round % 2 == 0 {
                (before(), after())
            } else {
                let new = after();
                (before(), new)
            };
            assert_eq!(old.keyframes(), new.keyframes(), "{arg}");
            assert_eq!(old.fps(), new.fps());
            assert_eq!(old.duration_secs(), new.duration_secs());
            count = old.keyframe_count();
            assert!(count > 0);
            if round > 0 {
                old_times.push(old_ms);
                new_times.push(new_ms);
            }
        }
        println!("{arg}: {count} identical keyframes. Before (ms) {old_times:.3?}, after (ms) {new_times:.3?}");
        old_times.sort_by(f64::total_cmp);
        new_times.sort_by(f64::total_cmp);
        let median = |times: &[f64]| (times[4] + times[5]) * 0.5;
        println!("Median before {:.3} ms, after {:.3} ms, {:.2}x", median(&old_times), median(&new_times), median(&old_times) / median(&new_times));
    }
}
RS
if [[ $# == 0 ]]; then
    ffmpeg -version | sed -n "1p"
    for bframes in 3 0; do
        ffmpeg -nostdin -v error -f lavfi -i testsrc2=size=1920x1080:rate=30 -t 10 -c:v libx264 -threads 3 -preset veryfast -pix_fmt yuv420p -crf 18 -g 60 -bf "$bframes" -sc_threshold 0 -an "$work/seed-$bframes.mp4"
        track="$work/600s-1080p-bf$bframes.mp4"
        ffmpeg -nostdin -v error -stream_loop 59 -i "$work/seed-$bframes.mp4" -map 0:v -c copy "$track"
        ffprobe -v error -show_entries stream=codec_name,has_b_frames,duration,nb_frames,width,height:format=size -of compact "$track"
        set -- "$@" "$track"
    done
fi
export DYLD_LIBRARY_PATH="$PWD/target/native-deps/lib${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}"
cargo run -j 3 --locked -p cap-video-decode --example "${example##*/}" --config 'profile.dev.package.cap-video-decode.opt-level=3' -- "$@"
