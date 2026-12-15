# First preview on longer Studio Ultra tracks

These additional tests use [the same benchmark code](https://github.com/dheeraj-juvvadi/Cap/tree/31e0843f795c319a6aeeef4fbf1180d850b93b66/scripts/perf-lab) and baseline `6dda0f6e37ef` as [#5503](https://github.com/CapSoftware/Cap/pull/5503). Apple M1 Pro, 16 GiB, macOS 27.2.1, Rust 1.88, development profile with opt-level 2 and no debug symbols.

The 10-minute case feeds 36,000 frames through Cap’s Studio Ultra encoder in a single session. The 30-minute stress case repeats a 100-second Cap Ultra track 18 times with an FFmpeg remux. The latter changes the container layout and does not represent a continuous 30-minute recording. Both cases repeat the same public display excerpt at 3024×1964, 60 fps. A 1080p30 x264 input with no B-frames runs as a control in each experiment.

| Input | Preview, ms | Change | Construction + preview, ms | Index, ms |
| --- | ---: | ---: | ---: | ---: |
| 10 min, continuous Ultra encode | 194.30 → 43.05 | -77.8% | 206.15 → 57.85 | 172.50 → 23.00 |
| 10 min, no B-frames control | 22.50 → 21.80 | -3.1% | 36.80 → 35.55 | 6.50 → 7.00 |
| 30 min, stream-copied Ultra repeats | 498.30 → 47.10 | -90.5% | 516.75 → 66.45 | 476.50 → 25.50 |
| 10 min, no B-frames control | 22.15 → 22.70 | +2.5% | 35.70 → 36.35 | 7.00 → 7.00 |

Each number is the median of six process medians. Each fresh process opens the editor three times with a warm cache and prewarmed renderer. Pair order alternates. The preview clock starts when frame zero is requested and ends on the first callback. Construction is measured separately. Neither includes app startup, input preflight or drawing a window. Index time is included in the preview interval.

- 10 min, 803 matching keyframes. Logical reads fell from 1,423,881,872 to 1,177,170 bytes.
- 30 min, 2,412 matching keyframes. Logical reads fell from 4,246,324,059 to 2,936,628 bytes.

The counts add FFmpeg AVIO bytes and explicit metadata reads. They describe logical file access. The operating system can serve the reads from cache. Both native readers also sought to 16 positions per file, including backward seeks, and compared sample timestamps, durations and visible NV12 bytes. All 32 seeks matched across 679 decoded frames, 6049010016 active NV12 bytes.

## Reproduce

Run `python3 check.py` here to verify the file hashes, paired trial order, all 144 editor opens and logical read counts. Each case has a samples CSV and a process-median CSV. No dependencies beyond Python 3 are required to recalculate the results.

For the media measurements, follow the [original build instructions](https://github.com/dheeraj-juvvadi/Cap/tree/31e0843f795c319a6aeeef4fbf1180d850b93b66/scripts/perf-lab) on macOS in a disposable checkout. Keep the same shell, fixtures and binaries. From the root, run the following in Bash. VideoToolbox output depends on the OS and hardware.

```sh
set -euo pipefail
: "${FIXTURES:?Use the original fixture directory}"
: "${BASE_SHA:?Use the original benchmark base}"
tools="$PWD/scripts/perf-lab"
mkdir -p "$FIXTURES/ultra30.cap/content"
cp "$FIXTURES/ultra.cap/recording-meta.json" "$FIXTURES/ultra30.cap/"
ffmpeg -v error -nostdin -n -stream_loop 17 -i "$FIXTURES/ultra.cap/content/display.mp4" -map 0:v:0 -c copy "$FIXTURES/ultra30.cap/content/display.mp4"
python3 "$tools/compare-startup.py" --fixtures ultra30 baseline --rounds 6 --runs 3 --prewarm --out "$FIXTURES/long-results"
bash "$tools/make-ultra.sh" "$FIXTURES/official.cap/content/segments/segment-0/display.mp4" "$FIXTURES/ultra10.cap" 36000
python3 "$tools/compare-startup.py" --fixtures ultra10 baseline --rounds 6 --runs 3 --prewarm --out "$FIXTURES/native10-results"
bash "$tools/verify-macos.sh" "$BASE_SHA" "$FIXTURES"/{ultra10,ultra30}.cap/content/display.mp4
```

## Real GPUI editor window on hosted macOS

[Workflow and logs](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49505785187) · [Instrumentation](https://github.com/dheeraj-juvvadi/Cap/tree/058c47c6a2ba695adc2c0667264f13cfe68571b8/scripts/perf-lab) · [All trials](window.jsonl)

A separate macOS runner launched the GPUI desktop app with isolated profiles and the 10-minute 1080p30 test projects. The same executable selected the old or new index routine for each process. Each case had one discarded warm-up pair (pair 0), then four alternating pairs. The paint marker is the first GPUI preview paint callback, before physical display scanout.

| Median interval, ms | Reordered | No B-frames |
| --- | ---: | ---: |
| Keyframe index | 155.77 → 9.87 | 12.14 → 12.41 |
| After validation to paint | 676.16 → 573.17 | 733.96 → 689.77 |
| Preflight | 721.94 → 813.52 | 983.61 → 940.34 |
| Window opening to paint | 1,388.35 → 1,388.84 | 1,757.32 → 1,586.50 |
| Main entry to paint | 1,600.85 → 1,596.62 | 1,998.57 → 1,956.80 |

The reordered file improved after validation in four out of four pairs, but the whole window interval improved in only two. The control also moved substantially. This run establishes no reliable overall app-startup improvement. Medians of the intervals need not sum to the median total.
