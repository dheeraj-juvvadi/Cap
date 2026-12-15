# MP4 export while the editor holds both audio tracks

These trials measure how much memory the export needs while the editor is still in the process. Each variant runs separately against the same base. The two patches are never combined. The [driver](with-editor.rs) creates a real `EditorInstance`, waits for its first rendered preview and both full audio tracks, then keeps that editor alive while exporting. It uses headless audio output and does not open a GPUI window.

Six alternating pairs per case on an Apple M1 Pro, 16 GiB, macOS 27.2.1, Rust 1.100.0. Desktop GPUI workspace development profile with dependencies optimized at level 2 and debug symbols disabled. The first 10 seconds of a 20-minute Studio project are exported with the standard MP4 exporter at a 720p base, 30 fps, Maximum compression, camera and Studio Sound off.

| Case | Pre-export high-water mark, MiB | Lifetime peak, MiB | Preparation, ms | First callback, ms | Complete, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Replace an existing MP4 | 729.91 → 729.62 | 1,418.12 → 751.68 | 1,588.08 → 3.85 | 1,616.63 → 27.10 | 2,472.12 → 2,369.65 |
| New MP4 with music | 733.84 → 733.76 | 1,425.34 → 759.91 | 1,588.49 → 3.88 | 1,648.05 → 54.04 | 2,504.87 → 2,396.09 |

These are medians by side. Both peak memory and elapsed export time fell in all six pairs in each case. RSS covers the process lifetime via macOS `wait4`. The clock starts just before building the exporter and ends when it returns after writing the file. Editor initialization, input generation, decoding the output and hashing it are outside this interval. The first callback is export progress, not the time to display a frame.

[The runner](compare.py) repeats a moving 15-second display excerpt and the original mono mic and stereo system Opus streams from [Cap’s reference project](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e) for 20 minutes. A fresh disposable project is used for each process. In the replacement case the destination starts as a valid 15-second MP4 and there is no music. In the other case the destination is absent and one bundled track spans 0.25–9.75 s with a 0.5 s trim, −18 dB gain and 0.5 s fades.

## Check the evidence

Run `python3 check.py` here to verify the [hashes](manifest.json), pairing, loading state, actual streaming decision and decoded output digests in [the samples](samples.jsonl), and to recompute all medians. The check needs no media or network.

- Every pair matched on decoded pixels, audio and video timing, and duration. Each output has 300 video frames and 480,000 audio samples per channel. All repeat-export pairs also matched on decoded float PCM.
- Decoded AAC differed in every music pair. The first pair had a maximum absolute float sample difference of 0.00239 and a 59.73 dB signal-to-difference ratio. In a separate instrumented export of the same project, both builds supplied the same 960,000 interleaved mix values and the same 469 timestamped input frames to the encoder. The [standalone AudioToolbox replay](https://github.com/dheeraj-juvvadi/Cap/tree/38a625b54ae2c2f2101b6a7a6682cb4dcce7bc10/scripts/perf-lab/music/apple-aac) reproduced all 471 retained packets of each first-pair file from identical audio input by changing the outer callback. See the [replay report](packet-check.json). Of the two sets of packets, 224 differed. This shows both encodings can occur with identical input on this Mac. It does not establish the internal reason.

## Repeat locally

Use a clean disposable macOS clone of the contributor fork with its history, normal Cap build prerequisites, FFmpeg, FFprobe, Python 3 and Rust. Point `EVIDENCE` to an absolute copy of this directory outside the checkout. Run in the repository root. The three builds use only the specified production sources from each commit and the same example in the same GPUI workspace. The commands replace files in the disposable checkout.

```sh
set -eu
: "${EVIDENCE:?Set EVIDENCE to this directory}"
BASE=6dda0f6e37ef664094d0d79c7ed156a3d9dabd85
REPEAT=dc9f1e9a47ec5e6361f71c731deb021320500cb3
MUSIC=5eec3cb4ee7e6311879432473e8735891eb043d5
git fetch https://github.com/dheeraj-juvvadi/Cap.git "$MUSIC"
git checkout --detach "$MUSIC"
bins="$(mktemp -d)"
git clone https://github.com/CapSoftware/cap-performance-fixtures.git "$bins/fixtures"
git -C "$bins/fixtures" checkout 75c8ed2ed92da26685c3b3590644b54c2460e55e
node scripts/setup.js
bash scripts/prepare-gpui-dependency.sh
cp "$EVIDENCE/with-editor.rs" apps/desktop-gpui/examples/with-editor.rs
build_driver() {
  git restore --source="$2" -- crates/editor/src crates/export/src
  (cd apps/desktop-gpui && CARGO_PROFILE_DEV_DEBUG=0 cargo +stable build --locked -j 3 --example with-editor)
  cp apps/desktop-gpui/target/debug/examples/with-editor "$bins/$1"
}
build_driver before "$BASE"
build_driver repeat "$REPEAT"
build_driver music "$MUSIC"
python3 "$EVIDENCE/compare.py" --bins "$bins" --fixture "$bins/fixtures/reference-recording.cap" --out "$bins/results" --rounds 6
```

The runner retains the benchmark outputs and logs in `$bins/results` for inspection. Repeated timings depend on the machine, build configuration, cache state and encoder.
