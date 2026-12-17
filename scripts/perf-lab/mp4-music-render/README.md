# Windows MP4 export with music

[Cap #5530](https://github.com/CapSoftware/Cap/pull/5530) keeps the microphone and system audio in bounded windows when the timeline includes music. [The follow-up](https://github.com/CapSoftware/Cap/pull/5530/commits/4644f969f590937b741f189b4638f98f918effd4) overlaps music loading and encoder setup with standard MP4 rendering. It also copies interleaved audio into FFmpeg in one operation. For simple forward cuts the recording decoder can queue up to 6 MiB per trimmed track, plus a block at each end, so it can check the unused audio sooner. All recorded sources are still validated to EOF.

Every group of three is **[main](https://github.com/CapSoftware/Cap/commit/1ffb28ab4b0121ad0495eab91bd667daaf1bb176) / [reviewed PR synced to that main](https://github.com/dheeraj-juvvadi/Cap/commit/6e3e8bdadb5fc187fb988638eaf033fb2ccd7ce0) / [updated PR](https://github.com/dheeraj-juvvadi/Cap/commit/4644f969f590937b741f189b4638f98f918effd4)**. Syncing the previous head, `ef71400a`, incorporates the same upstream mixer changes into both PR builds.

## What changed during rendering

Render time starts immediately before the prepared export call and runs through publication. It includes startup, rendering, encoding, remaining validation and finalization. Total time also includes building the exporter. Both exclude loading the project configuration and checking the output afterward.

The columns show medians per build. The percentages are medians of the within-triplet percentage changes from main. A positive time means the new build took longer. Machines differ substantially, and sub-percent shifts in either direction need a hardware recheck.

The six native-input 360p15 comparisons cover all six orders across three hosts. Paired changes versus main were **-0.67% render, -1.38% total, -42.43% peak memory** and -0.88% process CPU. The render finished sooner in 4/6 comparisons and the full export finished sooner in 5/6.

[Additional comparisons on faster Windows hosts](sensitivity) show a remaining render-time penalty on short cuts with a long mic. On three Intel VMs the smaller 15 s render took 12.6–14.6% longer, even as the end-to-end export finished 17.1–20.8% sooner. These are separate runs with the same main and PR revisions and a different third binary. They are outside the counts below.

| Windows MP4 | n | Render, s | Paired change | Total, s | Paired change | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [15 s, native input, host A, 360p15](runs/cut-a/raw.jsonl) | 2 | 187.697 / 187.017 / 186.296 | -0.74% | 189.407 / 187.138 / 186.416 | -1.57% | 744.9 / 427.4 / 428.1 |
| [15 s, native input, host B, 360p15](runs/cut-b/raw.jsonl) | 2 | 188.289 / 193.123 / 187.382 | -0.48% | 189.511 / 193.228 / 187.485 | -1.06% | 743.8 / 428.0 / 428.7 |
| [15 s, native input, host C, 360p15](runs/cut-c/raw.jsonl) | 2 | 209.021 / 208.139 / 208.479 | -0.25% | 210.247 / 208.241 / 208.589 | -0.78% | 744.2 / 427.8 / 428.5 |
| [Two takes with mic, system and camera, 360p15](runs/full/raw.jsonl) | 6 | 40.639 / 40.537 / 40.943 | +0.82% | 40.921 / 40.786 / 41.198 | +0.78% | 772.6 / 753.6 / 753.8 |
| [15 s, smaller input, 360p15](runs/light/raw.jsonl) | 6 | 14.552 / 14.634 / 14.505 | -0.59% | 15.549 / 14.693 / 14.565 | -6.54% | 447.1 / 137.9 / 140.2 |
| [8 s with overlapping cues, 360p15](runs/short/raw.jsonl) | 6 | 7.992 / 7.913 / 7.938 | -0.21% | 8.997 / 7.961 / 7.987 | -10.79% | 446.4 / 137.7 / 138.9 |
| [15 s, smaller input, Server 2022, 360p30](runs/light-2022/raw.jsonl) | 6 | 23.862 / 23.768 / 23.944 | +1.70% | 25.463 / 23.824 / 24.000 | -4.86% | 437.6 / 129.0 / 132.8 |
| [15 s, smaller input, 720p30](runs/hd/raw.jsonl) | 6 | 62.439 / 61.559 / 64.006 | +2.67% | 64.096 / 61.628 / 64.075 | +0.07% | 506.8 / 194.4 / 196.8 |
| [15 s, smaller input, two Turbo chunks, 360p15](runs/turbo/raw.jsonl) | 6 | 14.101 / 14.044 / 14.204 | +0.46% | 15.319 / 14.099 / 14.258 | -7.15% | 506.6 / 193.5 / 196.0 |
| [8–15 s source cut with music tail, clean build, 360p15](runs/clean-reproduction/raw.jsonl) | 6 | 7.029 / 6.884 / 6.872 | -1.44% | 8.028 / 6.934 / 6.923 | -13.05% | 447.3 / 138.4 / 138.5 |
| [Two takes without music, 360p15](runs/controls/raw.jsonl) | 2 | 47.075 / 45.843 / 40.936 | -11.81% | 47.379 / 46.119 / 41.188 | -11.84% | 748.1 / 747.2 / 749.7 |

### Render breakdown

Startup runs to the first video progress callback. The frame span runs from the first callback to the last. Finish covers all remaining work after the last callback. Those callbacks mark frames forwarded for encoding. CPU time adds user and kernel time across threads for the entire export. Component medians need not sum to the median render time.

| Case | Startup, ms | Frame span, s | Finish, ms | CPU, s | Render faster than main | Render faster than prior PR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [15 s, native input, host A, 360p15](runs/cut-a/raw.jsonl) | 1,845.4 / 1,831.2 / 1,828.3 | 185.788 / 185.149 / 184.429 | 63.3 / 37.8 / 38.7 | 214.383 / 213.172 / 212.492 | 2/2 | 2/2 |
| [15 s, native input, host B, 360p15](runs/cut-b/raw.jsonl) | 1,667.8 / 1,705.8 / 1,684.7 | 186.565 / 191.386 / 185.667 | 56.9 / 30.3 / 30.6 | 214.016 / 217.617 / 212.180 | 1/2 | 2/2 |
| [15 s, native input, host C, 360p15](runs/cut-c/raw.jsonl) | 1,759.1 / 1,733.9 / 1,796.8 | 207.208 / 206.374 / 206.653 | 54.2 / 30.6 / 29.6 | 234.680 / 233.648 / 233.523 | 1/2 | 1/2 |
| [Two takes with mic, system and camera, 360p15](runs/full/raw.jsonl) | 1,664.8 / 1,678.7 / 1,643.1 | 38.938 / 38.833 / 39.234 | 49.4 / 47.7 / 47.6 | 138.328 / 138.148 / 137.547 | 2/6 | 2/6 |
| [15 s, smaller input, 360p15](runs/light/raw.jsonl) | 339.4 / 367.1 / 369.2 | 14.185 / 14.242 / 14.101 | 52.6 / 26.9 / 27.1 | 35.383 / 35.406 / 34.391 | 4/6 | 4/6 |
| [8 s with overlapping cues, 360p15](runs/short/raw.jsonl) | 346.6 / 352.9 / 340.8 | 7.585 / 7.546 / 7.575 | 51.7 / 28.4 / 28.1 | 19.953 / 19.836 / 19.828 | 3/6 | 4/6 |
| [15 s, smaller input, Server 2022, 360p30](runs/light-2022/raw.jsonl) | 488.3 / 497.7 / 468.3 | 23.326 / 23.227 / 23.439 | 47.7 / 33.3 / 32.7 | 58.539 / 59.523 / 57.195 | 2/6 | 2/6 |
| [15 s, smaller input, 720p30](runs/hd/raw.jsonl) | 572.0 / 613.8 / 561.5 | 61.780 / 60.900 / 63.389 | 79.8 / 58.6 / 58.0 | 203.391 / 199.266 / 205.375 | 0/6 | 1/6 |
| [15 s, smaller input, two Turbo chunks, 360p15](runs/turbo/raw.jsonl) | 540.1 / 523.4 / 592.3 | 13.515 / 13.509 / 13.660 | 46.4 / 28.1 / 28.7 | 35.422 / 35.203 / 35.367 | 2/6 | 1/6 |
| [8–15 s source cut with music tail, clean build, 360p15](runs/clean-reproduction/raw.jsonl) | 353.1 / 364.0 / 359.8 | 6.546 / 6.452 / 6.446 | 98.5 / 68.7 / 69.0 | 17.453 / 16.852 / 17.219 | 4/6 | 3/6 |
| [Two takes without music, 360p15](runs/controls/raw.jsonl) | 1,753.3 / 1,630.5 / 1,674.1 | 45.277 / 44.158 / 39.216 | 45.0 / 54.0 / 45.7 | 137.734 / 139.023 / 138.328 | 2/2 | 2/2 |

### Standalone audio

| Case | n | Total, ms | Peak MiB | CPU, ms |
| --- | ---: | ---: | ---: | ---: |
| [Two takes, WAV](runs/controls/raw.jsonl) | 6 | 322.8 / 182.8 / 192.5 | 232.0 / 33.2 / 33.2 | 734.4 / 296.9 / 273.4 |
| [Two takes, MP3](runs/controls/raw.jsonl) | 6 | 629.9 / 477.0 / 477.5 | 232.0 / 33.5 / 33.5 | 1,054.7 / 593.8 / 625.0 |
| [10 min microphone and system, WAV](runs/controls/raw.jsonl) | 6 | 4,319.8 / 3,273.7 / 3,286.3 | 376.6 / 32.5 / 32.6 | 5,007.8 / 5,421.9 / 5,359.4 |
| [Overlapping cues and hold, WAV](runs/clean-reproduction/raw.jsonl) | 6 | 161.2 / 90.4 / 92.4 | 234.1 / 35.2 / 35.2 | 398.4 / 117.2 / 109.4 |
| [Music tail, WAV](runs/clean-reproduction/raw.jsonl) | 6 | 153.5 / 86.9 / 77.4 | 232.5 / 33.6 / 33.7 | 343.8 / 117.2 / 148.4 |
| [30 s cut, MP3](runs/clean-reproduction/raw.jsonl) | 6 | 1,159.0 / 1,016.3 / 1,032.5 | 352.5 / 31.4 / 31.0 | 1,156.2 / 1,039.1 / 1,039.1 |

## Coverage and limits

All 86 timed triplets here matched across the three builds. For the 50 MP4 triplets, FFmpeg decoded both streams and compared frame checksums with timestamps. The driver also required one progress report per expected frame. MP3 uses decoded float PCM with timing. WAV compares the complete file byte for byte. Warm-ups were checked and excluded from the timing summaries.

Every job uses fresh exporter processes, copies of the same inputs on one host, one warm-up triplet per case and rotating order. The three cut jobs split the six orders. The hosts use virtual displays. These numbers do not establish hardware encoder performance on a Windows desktop. Peak memory is the process peak working set from `K32GetProcessMemoryInfo`.

The native cut uses the first 15 seconds of the 3024 × 1964 display from [Cap’s reference project](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e), a [27 min 50 s LibriVox recording](https://archive.org/download/adventures_sherlock_holmes_rg_librivox/adventuresholmes_01_doyle_64kb.mp3) as the mic, and two faded placements of Cap’s bundled music. Smaller-input tests transcode the same display to 360p30 first. The two-take tests keep Cap’s original display, camera, microphone and system audio. Video uses Social compression with Studio Sound off. A control without music has only two measurements and is particularly sensitive to host drift.

[Windows release jobs](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50065852266) · [Clean Windows rebuild](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50068332691) · [GPUI desktop release jobs](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50067866077) · [Windows fallback and macOS tests](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50068877587) · [Per-job executable and archive digests](runs.json)

[The root driver](https://github.com/dheeraj-juvvadi/Cap/tree/9ab35e45a80a902822acbf8e1404ea2ece0f438b/scripts/perf-lab) calls the production exporter in the root release profile with Rust 1.88. [The desktop build](https://github.com/dheeraj-juvvadi/Cap/tree/16f860b9cec98c08b698bf3463dccd6fa4734161/scripts/perf-lab) compiles the same driver as an example in the GPUI workspace with Rust 1.95 and its release profile. The benchmarks run without opening a desktop window.

## Reproduce

Use Git Bash on x64 Windows with Git, Node.js, Python 3.10+ and pip, Rustup and the MSVC C++ build tools. [The script](reproduce-windows.sh) fetches pinned source into a temporary directory, builds the three binaries and prints the result directory. Select one command per run.

```bash
bash reproduce-windows.sh cut-a cut-b cut-c
bash reproduce-windows.sh light short full turbo
bash reproduce-windows.sh late-mp4:6 overlap-wav:6 tail-wav:6 cut-mp3:6
bash reproduce-windows.sh desktop-cut desktop-studio
```

Run `python3 -B verify.py` from this directory to verify the archived digests, execution order, output equivalence, frame counts, timings, medians and merge-order records. Pass a local result directory as an argument to check a fresh run. Raw JSONL uses LF line endings. The metadata JSON is formatted for readability.

## Other checks

- Windows Server 2025 and Linux each passed 558 library tests, seven MP4 integration tests and two Studio Sound checks. The integration suite includes a forced video retry with a muted mic and delayed music. Server 2022 also passed the Media Foundation fallback test at three frame sizes. macOS passed 154 focused library tests and seven MP4 integration tests.
- Linux [audio timing and input events](verification/events.json) matched across eight fixtures. [Seven MP4 cases](verification/boundaries.json) cover mono and stereo recordings, a late cut, Studio Sound, muted input, missing music, a video-only result and a fullscreen hold. The scripts in [verification](verification) take the same three driver binaries and the reference project.
- The five performance branches merged to the same tree in [all 120 orders](compatibility/all-orders.csv) at the [pinned revisions](compatibility/all-orders.py). That combined tree also passed the seven MP4 integration tests and the focused editor audio reuse and timeline mixing tests on Linux.
- [Cap’s macOS proof job](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50064621167) passed all four selected rows on a hosted M1 VM. The project data and preview frames matched exactly. The reference export matched its encoded video checksum. The edited export varied between runs and cleared the 40 dB requirement with 51.1 dB on the worst frame. The timing differences were inside the runner’s measured variation. [Report](macos/report.md) · [Data](macos/report.json)
