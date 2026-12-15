# Exporting a recording with timeline music

All benchmarks use [Cap at 6dda0f6e37ef](https://github.com/CapSoftware/Cap/tree/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85) as the baseline. The patch lets the existing streaming renderer mix the same imported music after join fades, before input sounds. The bounded-memory change concerns recorded audio. Music itself uses the existing window loader. The results below cover exporter processes without a window.

## Measurements

Each pair uses independent processes with the same input media, alternating baseline first and patch first. Numbers are medians across runs. RSS is peak process resident memory from `wait4`. Export durations include building the exporter, reading source audio, rendering, encoding, finishing deferred validation and publishing the destination. File creation for the benchmark, hash comparisons and independent decoding are excluded. Compare within rows. Hardware and settings vary between platforms.

### MP4 with music

The primary case combines 15 seconds of the first display track from [the reference project](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e) with a 27 min 50 s spoken recording as the microphone. Two placements of a bundled music track have independent trims, gains and fades. The camera and Studio Sound are off. The deliberately long source stresses recorded audio preparation. Standard MP4, Social, 1080p base at 60 fps, five alternating pairs per row.

| Host | Peak RSS, MiB | Build, ms | Complete, ms | Less peak memory | Shorter total |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Apple M1 Pro](runs/m1-pro.jsonl) | 581.97 → 274.42 | 2195.87 → 18.74 | 6570.78 → 6430.96 | 5/5 | 5/5 |
| [Hosted macOS 15](runs/macos-15.jsonl) | 533.98 → 226.64 | 3310.53 → 130.18 | 13132.10 → 12435.93 | 5/5 | 4/5 |
| [Hosted Ubuntu 24.04](runs/ubuntu-24.04.jsonl) | 1005.50 → 698.01 | 1200.13 → 88.44 | 33173.25 → 33081.33 | 5/5 | 4/5 |

The app workspace uses its stock `export-audio-memory-benchmark` on the physical M1 Pro (16 GiB, macOS 27.2.1, Rust 1.100.0, dev profile, dependencies at opt-level 2). The hosted drivers use Rust 1.88, opt-level 2, no incremental compilation and no debug symbols. The hosted first frame callback fell 3,804.6 → 563.0 ms on macOS and 1,404.3 → 295.7 ms on Linux. The stock desktop example reports build and total, without a callback clock.

On the two-take reference project with camera, microphone and system audio, the M1 Pro showed 585.44 → 568.72 MiB and 8872.45 → 8850.47 ms with music (five pairs). The same input with music absent already streams in both builds. That control measured 562.17 → 561.94 MiB and 8805.96 → 8810.90 ms. Preparation in the control rose from 13.47 to 27.96 ms.

The two hosted machines also ran one pair each with the two-take project, a no-music control, overlapping clips with a fullscreen title, and a strict two-chunk Turbo export extending the audio beyond the video. These are output checks with only one timing sample. The Mac reference with music took 24.38 → 27.27 s. Turbo peak increased 846 → 930 MiB on that machine. Those outcomes are included in the samples and checker.

### Standalone audio export

All full-length exports use a 1,670 s timeline over the spoken source. Cuts use the first 30 s. The music versions have two short music cues and the control has none. The first progress callback happens before rendering into the file.

| Host and case | Pairs | Peak RSS, MiB | First progress, ms | Complete, ms |
| --- | ---: | ---: | ---: | ---: |
| Hosted Mac, full WAV | 5 | 341.50 → 33.34 | 2733.94 → 48.42 | 3302.12 → 3339.04 |
| Hosted Mac, WAV cut | 5 | 341.55 → 33.41 | 2652.61 → 45.18 | 2732.38 → 2454.47 |
| Hosted Linux, full WAV | 5 | 361.61 → 50.81 | 1234.64 → 34.51 | 2111.95 → 2253.43 |
| Hosted Linux, WAV cut | 5 | 361.38 → 50.70 | 1236.11 → 35.12 | 1269.96 → 1146.47 |
| [Linux repeat on the final revision](runs/ubuntu-final.jsonl), full WAV | 6 | 361.46 → 50.80 | 1666.66 → 48.09 | 3018.87 → 3011.16 |
| Linux repeat, WAV cut | 6 | 361.35 → 50.73 | 1665.72 → 48.14 | 1710.67 → 1491.92 |
| Linux repeat, MP3 cut | 6 | 361.52 → 51.04 | 1670.81 → 48.06 | 2070.25 → 1842.96 |
| [M1 Pro repeat](runs/macos-final.jsonl), full WAV | 6 | 346.28 → 39.15 | 2214.46 → 41.08 | 2635.43 → 2655.82 |
| M1 Pro repeat, WAV cut | 6 | 346.39 → 39.20 | 2163.21 → 39.81 | 2181.62 → 2135.94 |
| M1 Pro repeat, MP3 cut | 6 | 346.78 → 39.02 | 2170.78 → 39.68 | 2389.64 → 2333.31 |

The initial full-file WAV elapsed time increased 1.1% on Mac and 6.7% on Linux. The final Linux repeat changed by −0.3%. No-music WAV controls changed by +20.9% in the first hosted Mac sample, +1.3% on Linux and +0.4% in the Linux repeat. The control was 0.9% slower in six more pairs on the physical Mac (2510.88 → 2532.85 ms). That repeat used the same four cases and Rust 1.88 root-workspace build as the final Linux run. Neither build loads the full recording on that path. The reliable benefits here are working set and first progress, with no promise of faster completion for every project.

## Output checks

Run `python3 check.py` in this directory. It needs no media or network. It verifies the [manifest](sha256.json), sample counts, pairing, checksums and streaming flags and recomputes medians and paired wins. Records preserve full-precision data. These are the observed results.

- The 66 WAV comparisons were byte-identical, including the WAV header. The twelve MP3 comparisons matched after decoding.
- In all 18 hosted MP4 comparisons the decoded video, audio and timing matched. [Hosted macOS](runs/macos-15-verification.jsonl) · [Hosted Linux](runs/ubuntu-24.04-verification.jsonl)
- In all 15 [physical Mac MP4 pairs](runs/m1-pro-verification.jsonl) every decoded video frame, timestamp and audio sample count matched. Decoded AAC differed, including in the no-music control. The largest absolute sample difference on a normalized float scale was 0.0001034 on the cut, 0.0042549 on the two-take recording with music and 0.0006169 on that recording without music. Signal-to-difference ratios were 86.93, 57.03 and 84.84 dB respectively.
- [Instrumented exports](runs/m1-pro-pre-encode.jsonl) found identical interleaved float PCM across 7,357,120 values and identical inputs to libavcodec across 3,594 frames, including PTS, plane sizes and bytes. [Replaying those inputs directly through Apple AudioConverter](apple-aac/README.md) reproduced all 3,600 retained AAC packets from each build, varying only an outer callback. This verifies that both compressed results are possible for the same audio input on this Mac. The internal reason for that sensitivity is unknown.

## Reproduce

The spoken recording is [LibriVox's A Scandal in Bohemia](https://archive.org/download/adventures_sherlock_holmes_rg_librivox/adventuresholmes_01_doyle_64kb.mp3), SHA-256 `08dbdb62400d61e51ef3bc1cb6112306c5cf253821f5f295e2b0b698d35e70f2`. The second source is `apps/desktop-gpui/assets/music/lofi-study-calm-peaceful-chill-hop-fassounds.mp3` in Cap. The [driver](compare-mp4.py) creates disposable project copies and asserts the expected streaming mode on MP4. The companion [Rust example](music-export.rs) calls the production APIs.

The [hosted MP4 run](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49492454378) used [these files](https://github.com/dheeraj-juvvadi/Cap/tree/e19a8a15c0bcc14760954831e04931aacf14210f/scripts/perf-lab). The [first WAV run](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49488054439) used [this earlier build](https://github.com/dheeraj-juvvadi/Cap/tree/355bc9bb21861434d73a2472596164e86491bae0/scripts/perf-lab). They predate the final cancellation and error-priority change for standalone audio export and additional tests. The [WAV and MP3 repeat](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49502681537) ran [the final source](https://github.com/dheeraj-juvvadi/Cap/tree/5eec3cb4ee7e6311879432473e8735891eb043d5/scripts/perf-lab), as did the physical GPUI workspace trials and [three-platform tests](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49494014399).

For a fresh run use a disposable checkout with the normal native prerequisites, FFmpeg and FFprobe. Point `EVIDENCE` to an absolute copy of this directory outside that checkout. All commands below run from the repository root. The tested fork commits include helper workflow files. No workflow is required to run locally.

```sh
set -eu
: "${EVIDENCE:?Set EVIDENCE to a copy of this evidence directory}"
export BASE_SHA=6dda0f6e37ef664094d0d79c7ed156a3d9dabd85
git fetch https://github.com/dheeraj-juvvadi/Cap.git 5eec3cb4ee7e6311879432473e8735891eb043d5
git checkout --detach FETCH_HEAD
export RUNNER_TEMP="$(mktemp -d)"
git clone https://github.com/CapSoftware/cap-performance-fixtures.git performance-fixtures
git -C performance-fixtures checkout 75c8ed2ed92da26685c3b3590644b54c2460e55e
node scripts/setup.js
bash scripts/perf-lab/audio-runner.sh "$BASE_SHA"
```

To reproduce the MP4 trials use `e19a8a15c0bcc14760954831e04931aacf14210f` in a separate checkout, the same setup and fixture, and run `bash scripts/perf-lab/audio-video-runner.sh "$BASE_SHA"`. For the native desktop example on the final revision also prepare the patched GPUI dependency, then run the commands below. If you only want the native tests, create the temporary directory and fetch the voice source as in the linked runner instead of running the full audio benchmark.

```sh
set -eu
bash scripts/prepare-gpui-dependency.sh
for side in before after; do
  if [ "$side" = before ]; then rev="$BASE_SHA"; else rev=HEAD; fi
  git restore --source="$rev" -- crates/editor/src crates/export/src
  (cd apps/desktop-gpui && CARGO_PROFILE_DEV_DEBUG=0 cargo +stable build --locked --example export-audio-memory-benchmark)
  cp apps/desktop-gpui/target/debug/examples/export-audio-memory-benchmark "$RUNNER_TEMP/gpui-$side"
done
python3 "$EVIDENCE/compare-mp4.py" --repo . --work "$RUNNER_TEMP/desktop" \
  --before "$RUNNER_TEMP/gpui-before" --after "$RUNNER_TEMP/gpui-after" \
  --voice "$RUNNER_TEMP/bench/voice.mp3" --reference performance-fixtures/reference-recording.cap \
  --pairs 5 --modes trim-gpui official-gpui control-gpui --keep
```

### Optional native trace on Apple silicon

These instrumented builds write the two PCM traces for each of the three projects. Run only on an otherwise clean disposable checkout of the final build with the setup above. Use synthetic or public inputs. The traces themselves contain audio and should stay local. The [standalone AAC replay](apple-aac/README.md) has a generated example requiring no source recording.

```sh
set -eu
export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
for side in before after; do
  if [ "$side" = before ]; then rev="$BASE_SHA"; else rev=HEAD; fi
  git restore --source="$rev" -- crates/editor/src crates/export/src
  python3 "$EVIDENCE/capture.py" --ref "$rev"
  cargo build --locked -j 3 -p cap-export --example music-export
  cp target/debug/examples/music-export "$RUNNER_TEMP/$side-binary"
  cp "$EVIDENCE/trace-driver.sh" "$RUNNER_TEMP/$side"
  chmod +x "$RUNNER_TEMP/$side"
  git restore --source=HEAD -- crates/editor/src crates/export/src crates/enc-ffmpeg/src/audio/base.rs
  rm crates/export/examples/music-export.rs
done
python3 "$EVIDENCE/compare-mp4.py" --repo . --work "$RUNNER_TEMP/trace" \
  --before "$RUNNER_TEMP/before" --after "$RUNNER_TEMP/after" \
  --voice "$RUNNER_TEMP/bench/voice.mp3" --reference performance-fixtures/reference-recording.cap \
  --pairs 1 --modes trim-mp4 official-mp4 control-mp4 --keep
cd "$RUNNER_TEMP/trace"
for case in trim official control; do
  cmp "$case-mp4-1-before.mp4.f32" "$case-mp4-1-after.mp4.f32"
  cmp "$case-mp4-1-before.mp4.codec" "$case-mp4-1-after.mp4.codec"
  python3 "$EVIDENCE/apple-aac/replay.py" --trace "$case-mp4-1-before.mp4.codec" --case "$case"
done
```
