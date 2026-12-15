# Repeating an MP4 export

The Studio exporter already streams eligible audio when writing a new file. Choosing a destination that exists routes the same recording through eager PCM decoding. A 48 kHz mono microphone and stereo system audio span about 1,978 MiB per hour as f32 samples. This change asks the existing MP4 staging guard to prepare the destination in either case so the exporter can keep using its streaming renderer.

The main effect is peak memory and time to the first rendered frame. Streams still validate to EOF, including discarded audio after a cut. Much of that work can move to the end. This is why the total export time changes less than the preparation time. The first-frame measurement is the exporter's first progress callback. The UI can show a 0% status before that. The measurements below cover the exporter process without an open editor.

## Results

All entries are medians of per-process measurements, before → after. The first four cases use six pairs each. The last three use three pairs each. The order within each case alternates AB, BA. Each run starts a fresh process. Peak RSS covers the process lifetime. The wall clock starts after reading the project configuration, immediately before calling `build_for_mp4`, and stops when the exporter returns after publication. CPU time is process user plus system time. Preparing the test files, independent decoding, and comparing hashes occur outside the timer.

| Host and resolution base | Peak RSS, MiB | Prepare, ms | First callback, ms | Complete, s | Lower elapsed |
| --- | ---: | ---: | ---: | ---: | ---: |
| [M1 Pro](runs/m1-pro.jsonl), 1080p60 | 1939.94 → 106.82 | 4892.92 → 19.65 | 5033.57 → 143.02 | 8.209 → 7.925 | 6/6 |
| [Hosted macOS 15](runs/macos-15.jsonl), 720p30 | 2026.80 → 82.42 | 8026.04 → 191.72 | 8355.37 → 551.52 | 9.565 → 8.340 | 6/6 |
| [Hosted Ubuntu 24.04](runs/ubuntu-24.04.jsonl), 360p30 | 2243.56 → 255.20 | 6086.07 → 51.95 | 6155.85 → 122.11 | 7.637 → 7.022 | 6/6 |
| [Second Ubuntu run](runs/ubuntu-replication.jsonl), 360p30 | 2242.92 → 255.63 | 8629.31 → 70.06 | 8728.11 → 169.93 | 11.290 → 10.474 | 6/6 |

The main case is a 10 s cut from a one-hour **stress fixture**. It loops both Opus tracks from the first segment of [Cap's reference project](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e/reference-recording.cap). The display is a 1280×720 excerpt resampled to 2 fps with its final frame held for the remaining duration. The audio and video sources have equal nominal duration. This isolates a very long source at low fixture cost. All rows use Social compression and no voice improvements. The existing file is a real, different MP4 in a new temporary project and is reset before each replacement. The only media files used as destinations are in that disposable directory.

### Other cases on the M1 Pro

| Case | Peak RSS, MiB | First callback, ms | Complete, s | Lower elapsed |
| --- | ---: | ---: | ---: | ---: |
| First 10 s of the original first take, replace | 267.48 → 252.39 | 186.49 → 143.41 | 2.998 → 2.959 | 4/6 |
| Same short cut, fresh destination | 260.93 → 262.48 | 152.00 → 153.38 | 2.969 → 2.969 | 3/6 |
| Short cut at 1.25×, replace | 272.95 → 273.48 | 196.33 → 196.49 | 2.474 → 2.484 | 2/6 |
| Unmodified two-take project with camera, replace | 574.39 → 550.61 | 244.31 → 277.30 | 8.867 → 8.955 | 1/3 |
| Hour source, replace via strict two-chunk Turbo | 2508.12 → 526.80 | 4883.02 → 157.92 | 5.659 → 5.410 | 3/3 |
| Hour source, fresh destination | 107.22 → 107.20 | 140.28 → 143.17 | 7.891 → 7.875 | 1/3 |

The native reference project ran 1.0% longer with a 13.5% later first callback on this machine. Its median elapsed change was −6.2% on the hosted Mac and +0.2% and −0.2% in the two Linux runs. The short replace case changed by −1.3%, +1.1%, +0.4% and +0.3%. Fresh destinations already stream. Retimed projects keep eager decoding. Small changes on these controls, and even the 6.8% improvement in the hosted Mac's unchanged fresh long-source case, illustrate why absolute timings across hosts cannot be compared.

### Verification

Run `python3 check.py` from this folder. The [checker](check.py) verifies the SHA-256 manifest, grouping, order, streaming flag, frame counts, timestamps and both streams' hashes, then recomputes every median and paired win count. The sample files preserve all 264 trials. The three main sets include 99 pairs and the repeated Ubuntu job adds 33. All 132 pairs matched within each host and case, totalling 57,075 video frames and 73,062,048 audio samples per channel on each side. The hashes cover FFmpeg framemd5 output, including timestamps. Video uses the native decoded pixels. Audio is decoded to 32-bit float PCM. Container bytes can differ.

The hosted driver logged decoded parity even if a digest differed. The checker above tests the stored hashes independently. The copy of [compare.py](compare.py) here also keeps both MP4s when a pair differs and fails the command at the end. The timed portion is unchanged.

- [Hosted macOS and Linux runs](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49496436520) used [this revision](https://github.com/dheeraj-juvvadi/Cap/tree/71018edc50aa462e0cbf52ffd9479f2082a6444f/scripts/perf-lab). The main run samples match the two original workflow artifacts. [Another Linux job](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49496657835/job/152376281597) repeated the same comparison. Its queued Mac job did not run. The second Linux data are kept separate.
- [Three-platform checks](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49497346461) include the existing file-identity, permissions and platform metadata tests. [The Turbo retry test on Linux and macOS](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49498423363) decodes the resulting AAC and checks for non-silent samples. The timed code and the proposed patch differ only in tests and a comment.
- [The GPUI file and clipboard paths](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/src/editor_export.rs#L1421-L1470) and [link export](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/src/editor_export.rs#L2206-L2248) converge on [the same builder and settings](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/src/editor_export.rs#L4983-L5052). Windows has test coverage only here.

## Rerun the timed comparisons

Use a disposable checkout of the [tested commit](https://github.com/dheeraj-juvvadi/Cap/tree/71018edc50aa462e0cbf52ffd9479f2082a6444f) with the normal Cap build prerequisites, FFmpeg, FFprobe, and Python 3.9 or later. The checkout needs the base in its history. Point `EVIDENCE` at an absolute copy of this folder outside that checkout. The hosted runner uses Rust 1.88.0, the root workspace, opt-level 2, no debug symbols, and no incremental compilation. On Linux the workflow also installs Mesa Vulkan and points XDG_RUNTIME_DIR at a temporary directory. The instruments themselves are confined to this benchmark branch.

```sh
set -eu
: "${EVIDENCE:?Set EVIDENCE to this evidence directory}"
export BASE_SHA=6dda0f6e37ef664094d0d79c7ed156a3d9dabd85
export RUNNER_TEMP="$(mktemp -d)"
git clone https://github.com/CapSoftware/cap-performance-fixtures.git performance-fixtures
git -C performance-fixtures checkout 75c8ed2ed92da26685c3b3590644b54c2460e55e
node scripts/setup.js
cp "$EVIDENCE/compare.py" scripts/perf-lab/compare.py
bash scripts/perf-lab/runner.sh
```

The physical Mac was an Apple M1 Pro, 16 GiB, macOS 27.2.1, Rust 1.100.0. For that build use a separate copy of the same checkout, the same fixture and the GPUI workspace. Run Cap's desktop setup first, including `bash scripts/prepare-gpui-dependency.sh`. Start in the repository root with the variables above and a fresh temporary directory. Only the GPUI example and the export library are needed. The workspace development profile optimizes dependencies at level 2 and leaves the app at level 0.

```sh
set -eu
out="$(mktemp -d)"
cp "$EVIDENCE/repeat.rs" apps/desktop-gpui/examples/repeat.rs
for side in before after; do
  if [ "$side" = before ]; then rev="$BASE_SHA"; else rev=HEAD; fi
  git restore --source="$rev" -- crates/export/src/lib.rs
  (cd apps/desktop-gpui && CARGO_PROFILE_DEV_DEBUG=0 cargo +stable build --locked -j 3 --example repeat)
  cp apps/desktop-gpui/target/debug/examples/repeat "$out/$side"
done
compare_projects() {
  python3 "$EVIDENCE/compare.py" --before "$out/before" --after "$out/after" \
    --fixture performance-fixtures/reference-recording.cap --height 1080 --fps 60 "$@"
}
compare_projects --out "$out/main" --rounds 6 --cases hour short fresh retimed
compare_projects --out "$out/extras" --rounds 3 --cases reference turbo hourfresh
```
