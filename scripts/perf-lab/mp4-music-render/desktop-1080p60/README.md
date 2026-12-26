# Cap #5530 · Windows desktop exports at 1080p60

[GitHub Actions run 50067866077](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50067866077) tested **4644f969f**, an earlier revision of [#5530](https://github.com/CapSoftware/Cap/pull/5530). The short cut used 311 MiB less peak memory and took 26 s longer at the median. On the full two-take recording the median time changed by half a second. Each comparison has only two timed runs, and the direction of the timing change flipped between them.

## Release results for 4644f969f

Each cell gives the median for [main](https://github.com/CapSoftware/Cap/commit/1ffb28ab4b0121ad0495eab91bd667daaf1bb176) / [previous PR](https://github.com/dheeraj-juvvadi/Cap/commit/6e3e8bdadb5fc187fb988638eaf033fb2ccd7ce0) / [4644f969f](https://github.com/dheeraj-juvvadi/Cap/commit/4644f969f590937b741f189b4638f98f918effd4). Changes below use the ratio of the candidate and main medians. Render time starts after exporter setup and includes finalization. Total time also includes setup. Peak memory is the process working set.

| Project | Total (s) | Render (s) | Peak (MiB) |
| --- | ---: | ---: | ---: |
| [15 s cut](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50067866077/job/154398187866) | 994.41 / 975.91 / 1,020.35 | 993.20 / 975.79 / 1,020.25 | 875.73 / 563.92 / 564.82 |
| [Two original takes](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50067866077/job/154398187934) | 434.10 / 444.64 / 434.60 | 433.88 / 444.43 / 434.40 | 794.40 / 781.19 / 776.48 |

| Project | Total change in each pair | Change in median total | Change in median render | Change in median peak |
| --- | ---: | ---: | ---: | ---: |
| 15 s cut | +5.58%, −0.28% | +2.61% | +2.72% | −35.50% |
| Two original takes | +0.93%, −0.70% | +0.11% | +0.12% | −2.26% |

All nine outputs for each project had identical decoded audio and video frame hashes and timestamps. The cut produced 900 video frames and the two-take project produced 1,850. These checks cover the decoded streams. The run did not compare encoded AAC packets, test replacements or cover exports without music.

## How to read the data

The [build job](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50067866077/job/154355253842) compiled the export example for all three revisions with Rust 1.95 in the GPUI desktop release workspace. It also linked the candidate desktop executable. The [example](https://github.com/dheeraj-juvvadi/Cap/blob/16f860b9cec98c08b698bf3463dccd6fa4734161/scripts/perf-lab/music-export.rs) times the export API. The measurements exclude application startup, opening the project configuration and decoding output for verification.

Each Windows Server 2025 runner reported four logical CPUs and Microsoft Hyper-V Video. The AMD runner exported a cut of the native 3024 × 1964 display track with a 27 min 50 s microphone source. The Intel runner exported the [two-take reference project](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e/reference-recording.cap) with camera, microphone and system audio. Both had two music placements. Compare revisions within a row, since both hardware and workload vary between rows.

- [All 18 exports](runs.csv) include build order, commit, setup and render phases, CPU time, memory, frame counts and hashes. Pair 0 warmed each build and is excluded from medians. Pairs 1 and 2 changed the build order.
- [Cut data](results-desktop-cut) and [two-take data](results-desktop-studio) contain the runner metadata, raw rows and summaries with line endings normalized. The audio and video columns are SHA-256 digests of FFmpeg frame reports including timestamps.
- [Run details](run.json) preserve source revisions, artifact ZIP checksums, job links and relevant build logs. See the [workflow](https://github.com/dheeraj-juvvadi/Cap/blob/16f860b9cec98c08b698bf3463dccd6fa4734161/.github/workflows/perf-lab.yml) and [comparison script](https://github.com/dheeraj-juvvadi/Cap/blob/16f860b9cec98c08b698bf3463dccd6fa4734161/scripts/perf-lab/compare.py) for exact settings.

## Separate checks on cdc7eb3d7

[Cap’s engine verification](https://github.com/CapSoftware/Cap/actions/runs/50320411487) passed 38 MP4 audio cases on each of Windows, macOS and macOS VideoToolbox. This includes eight music cases per configuration covering cuts, muting and Studio Sound. The [114 case results](engine-audio.csv) include the commit, original artifact digests and audio marker measurements. The case filter includes all records in those nine reports whose case starts with `audio/` and contains `mp4`.

These checks use audio markers and timing tolerances. The [separate packet comparison](https://github.com/CapSoftware/Cap/pull/5530#issuecomment-7844057150) used optimized development builds. Release AAC packet parity on this later revision remains unverified.
