# Music export on Windows

[Cap #5530](https://github.com/CapSoftware/Cap/pull/5530) streams recorded sound on eligible timelines with imported music. The [reviewed implementation](https://github.com/dheeraj-juvvadi/Cap/commit/f69eb2aeb89cbb630b28e6036cb6e702c162d9ab) cut peak memory but serialized work that the full decoder used to do concurrently.

- [First fix](https://github.com/dheeraj-juvvadi/Cap/commit/cc6d83babc6d5ac0325a71cf248127a42172de60) overlaps bounded recording reads and audio mixing. On simple forward MP4 cuts it can validate the unplayed tail during video rendering. It still reads through the end and propagates errors.
- [Final revision](https://github.com/dheeraj-juvvadi/Cap/commit/ef71400a386b8712f155be3e15f08cd19bf136a9) also avoids opening camera and display decoders for eligible standalone WAV and MP3 exports. It uses the shared timing-repair and input-sound loaders. Video export is unchanged from the first fix.

## Read the numbers

All Windows triplets are **main / reviewed PR / revised PR**, from fresh exporter processes on the same host with matching input copies. The [baseline](https://github.com/CapSoftware/Cap/commit/f23d7b34a7e2a1a0b3e613d4b195cf9fb19cc090) and both PR builds use the same driver and release profile. Each job excludes its first triplet per case for warm-up. The remaining triplets rotate build order. Lower time and memory values are better. Here, n is the number of timed exports per build.

- Each time or memory column gives the three medians. The change column compares revised and main medians within a host. The last column counts triplets where the revision finished sooner than main and sooner than the reviewed PR, respectively. Times are calculated before rounding.
- Time starts after loading the project configuration and includes exporter preparation, rendering, deferred validation, encoding and final file publication. The launcher and post-export FFmpeg checks are outside the timer. Windows peak memory is process peak working set from `K32GetProcessMemoryInfo`. CPU time sums user and kernel time across threads, so faster exports can use more CPU time.
- The [Windows driver](https://github.com/dheeraj-juvvadi/Cap/tree/b696912896a18f5dbdf6b3decea16dc6673f4e7f/scripts/perf-lab) calls the production `cap-export` APIs without a window. The [workflow](https://github.com/dheeraj-juvvadi/Cap/blob/b696912896a18f5dbdf6b3decea16dc6673f4e7f/.github/workflows/perf-lab.yml) builds with Rust 1.88 MSVC and verifies the production crates, GPUI workspace and root manifests against the pinned revision. The Windows machines expose virtual displays. A desktop with hardware video encoding can behave differently.

## Windows results

The [final run](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50001101225) compares the three release binaries built in [one job](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50001101225/job/154127363888). Their SHA-256 digests and the original Actions archive digests are in [runs.json](runs.json). The raw JSON files here use LF line endings.

The two Windows audio jobs covered **240 timed comparisons**. All 20 workload medians were lower than main for both elapsed time and peak working set, with 230/240 individual exports finishing sooner. All 204 WAV comparisons were byte-identical. All 36 MP3 comparisons matched after decoding, including frame timing.

### Standard and Turbo MP4

Windows Server 2025, Social preset, 360p at 15 fps. Each row is one runner. Two measurements per build means each median in these rows is the average of two observations. The three standard cut jobs cover all six possible execution orders together. The full reference and two-chunk Turbo results are spot checks. The aggregate is the median of six within-triplet percentage changes, so slower virtual machines do not dominate.

| Test | n | Export time, ms | Change vs main | Peak MiB | CPU time, ms | Faster than main / PR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [cut-a · 15 s MP4 cut](runs/cut-a/raw.jsonl) | 2 | 245,504.1 / 247,192.4 / 247,476.4 | +0.8% | 742.6 / 426.1 / 426.6 | 274,398.4 / 275,812.5 / 278,085.9 | 0 / 1 |
| [cut-b · 15 s MP4 cut](runs/cut-b/raw.jsonl) | 2 | 183,271.5 / 183,596.6 / 184,041.2 | +0.4% | 744.6 / 425.9 / 427.3 | 208,875.0 / 207,875.0 / 210,843.8 | 1 / 1 |
| [cut-c · 15 s MP4 cut](runs/cut-c/raw.jsonl) | 2 | 182,613.5 / 183,236.6 / 182,589.5 | -0.01% | 743.8 / 426.3 / 426.5 | 206,796.9 / 207,460.9 / 207,992.2 | 1 / 2 |
| [reference · Full two-take MP4](runs/reference/raw.jsonl) | 2 | 41,224.2 / 41,224.8 / 40,965.8 | -0.6% | 771.6 / 754.0 / 753.1 | 140,015.6 / 138,734.4 / 138,289.1 | 2 / 2 |
| [turbo · 15 s Turbo cut](runs/turbo/raw.jsonl) | 2 | 211,917.9 / 211,951.9 / 211,016.6 | -0.4% | 1,082.9 / 767.7 / 770.4 | 240,976.6 / 240,296.9 / 241,617.2 | 1 / 2 |

In the six matched standard cuts, the median change versus main was **+0.28% (2/6 lower)** for export time, **-42.61% (6/6 lower)** for peak memory and +0.78% (1/6 lower) for CPU time. The median paired reduction in preparation time was 1,550 ms. Export time versus the reviewed PR was -0.28% (4/6 lower).

The 15 fps cut timings straddled main. Two of six completed sooner and four took longer, while all six saved memory. The earlier 30 fps run of the same MP4 code, before the standalone WAV and MP3 change, took 1.39% less time and used 43.01% less memory by the same paired calculation. The data support similar total times on these virtual hosts. No speedup is assumed for a specific Windows GPU. Decoded audio, video and per-stream timestamps matched in all ten final Windows MP4 comparisons.

<details>
<summary>Windows Server 2025 · all ten audio workloads</summary>

| Test | n | Export time, ms | Change vs main | Peak MiB | CPU time, ms | Faster than main / PR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Two-take WAV](runs/audio-2025/raw.jsonl) | 24 | 329.2 / 400.2 / 180.7 | -45.1% | 231.8 / 216.2 / 33.1 | 750.0 / 710.9 / 296.9 | 24 / 24 |
| [Two-take MP3](runs/audio-2025/raw.jsonl) | 12 | 638.6 / 722.5 / 488.9 | -23.4% | 231.9 / 216.4 / 33.3 | 1,093.8 / 1,039.1 / 617.2 | 11 / 11 |
| [10 min mic + system, WAV](runs/audio-2025/raw.jsonl) | 6 | 4,338.6 / 4,929.8 / 3,324.8 | -23.4% | 376.4 / 46.9 / 32.1 | 5,054.7 / 4,867.2 / 5,460.9 | 6 / 6 |
| [27 min 50 s speech, WAV](runs/audio-2025/raw.jsonl) | 6 | 4,379.7 / 3,507.7 / 2,291.4 | -47.7% | 352.4 / 46.2 / 31.0 | 3,312.5 / 3,335.9 / 3,351.6 | 6 / 6 |
| [30 s speech edit, WAV](runs/audio-2025/raw.jsonl) | 6 | 1,722.3 / 1,502.6 / 1,454.0 | -15.6% | 352.3 / 46.2 / 29.9 | 1,710.9 / 1,492.2 / 1,476.6 | 6 / 6 |
| [30 s speech edit, MP3](runs/audio-2025/raw.jsonl) | 6 | 2,067.5 / 1,819.3 / 1,809.7 | -12.5% | 352.4 / 46.3 / 29.9 | 2,070.3 / 1,812.5 / 1,812.5 | 5 / 5 |
| [Overlapping music + hold, WAV](runs/audio-2025/raw.jsonl) | 24 | 342.8 / 415.1 / 199.7 | -41.7% | 233.8 / 218.3 / 35.1 | 765.6 / 718.8 / 296.9 | 24 / 24 |
| [Music past the last clip, WAV](runs/audio-2025/raw.jsonl) | 12 | 329.5 / 402.5 / 188.7 | -42.7% | 232.3 / 216.8 / 33.5 | 757.8 / 718.8 / 273.4 | 12 / 12 |
| [Speech without music, WAV](runs/audio-2025/raw.jsonl) | 12 | 3,580.2 / 3,565.3 / 3,486.2 | -2.6% | 40.6 / 40.6 / 24.3 | 3,335.9 / 3,304.7 / 3,265.6 | 12 / 10 |
| [Two takes without music, WAV](runs/audio-2025/raw.jsonl) | 12 | 364.2 / 363.7 / 228.8 | -37.2% | 210.2 / 210.1 / 23.7 | 679.7 / 671.9 / 203.1 | 12 / 12 |

</details>

<details>
<summary>Windows Server 2022 · all ten audio workloads</summary>

| Test | n | Export time, ms | Change vs main | Peak MiB | CPU time, ms | Faster than main / PR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Two-take WAV](runs/audio-2022/raw.jsonl) | 24 | 173.8 / 204.0 / 99.7 | -42.6% | 227.9 / 212.3 / 30.2 | 429.7 / 406.2 / 93.8 | 20 / 22 |
| [Two-take MP3](runs/audio-2022/raw.jsonl) | 12 | 329.2 / 360.6 / 249.5 | -24.2% | 228.0 / 212.5 / 30.5 | 585.9 / 570.3 / 328.1 | 12 / 12 |
| [10 min mic + system, WAV](runs/audio-2022/raw.jsonl) | 6 | 1,767.2 / 1,952.8 / 1,372.8 | -22.3% | 372.6 / 43.1 / 29.8 | 1,726.6 / 1,593.8 / 1,828.1 | 6 / 6 |
| [27 min 50 s speech, WAV](runs/audio-2022/raw.jsonl) | 6 | 4,292.1 / 4,145.0 / 3,440.7 | -19.8% | 348.7 / 42.5 / 27.7 | 3,367.2 / 3,265.6 / 3,312.5 | 6 / 6 |
| [30 s speech edit, WAV](runs/audio-2022/raw.jsonl) | 6 | 1,009.4 / 910.6 / 873.5 | -13.5% | 348.7 / 42.5 / 26.8 | 1,000.0 / 906.2 / 906.2 | 6 / 6 |
| [30 s speech edit, MP3](runs/audio-2022/raw.jsonl) | 6 | 1,106.1 / 1,018.7 / 1,002.8 | -9.3% | 348.5 / 42.5 / 27.1 | 1,117.2 / 1,007.8 / 1,023.4 | 6 / 4 |
| [Overlapping music + hold, WAV](runs/audio-2022/raw.jsonl) | 24 | 186.5 / 215.4 / 109.7 | -41.2% | 230.0 / 214.4 / 32.2 | 453.1 / 437.5 / 140.6 | 24 / 23 |
| [Music past the last clip, WAV](runs/audio-2022/raw.jsonl) | 12 | 178.5 / 210.6 / 100.8 | -43.5% | 228.5 / 212.8 / 30.7 | 437.5 / 406.2 / 125.0 | 12 / 12 |
| [Speech without music, WAV](runs/audio-2022/raw.jsonl) | 12 | 4,139.9 / 4,146.9 / 4,105.2 | -0.8% | 36.8 / 36.7 / 23.0 | 3,242.2 / 3,242.2 / 3,195.3 | 9 / 8 |
| [Two takes without music, WAV](runs/audio-2022/raw.jsonl) | 12 | 181.8 / 179.8 / 114.9 | -36.8% | 206.4 / 206.6 / 20.8 | 382.8 / 390.6 / 85.9 | 11 / 10 |

</details>

On Server 2025, the two-take WAV used 60.4% less CPU time. The 10-minute WAV finished 23.4% sooner and used 8.0% more CPU time. On Server 2022, the two-take WAV used 78.2% less CPU time. The 10-minute WAV finished 22.3% sooner and used 5.9% more CPU time.

### Reproduction from a clean Windows host

A [fresh Windows Server 2025 job](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50002517305) ran the reproduction script from a new directory, including fetching and building the three targets. The final revision finished sooner than both older builds in all 48 triplets, with matching output throughout. This job is separate from the primary matrix.

<details>
<summary>Clean checkout results</summary>

| Test | n | Export time, ms | Change vs main | Peak MiB | CPU time, ms | Faster than main / PR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Two-take WAV](runs/clean-reproduction/raw.jsonl) | 12 | 295.7 / 351.8 / 160.5 | -45.7% | 231.9 / 216.2 / 33.0 | 679.7 / 656.2 / 257.8 | 12 / 12 |
| [Overlapping music + hold, WAV](runs/clean-reproduction/raw.jsonl) | 12 | 301.8 / 366.7 / 167.6 | -44.5% | 233.9 / 218.3 / 35.1 | 687.5 / 671.9 / 265.6 | 12 / 12 |
| [10 min mic + system, WAV](runs/clean-reproduction/raw.jsonl) | 6 | 4,055.3 / 4,619.3 / 3,133.0 | -22.7% | 376.5 / 47.0 / 31.9 | 4,679.7 / 4,484.4 / 4,968.8 | 6 / 6 |
| [30 s speech edit, WAV](runs/clean-reproduction/raw.jsonl) | 6 | 1,484.5 / 1,321.7 / 1,254.9 | -15.5% | 352.5 / 46.2 / 30.3 | 1,484.4 / 1,312.5 / 1,281.2 | 6 / 6 |
| [Two-take MP3](runs/clean-reproduction/raw.jsonl) | 6 | 575.8 / 641.1 / 434.0 | -24.6% | 232.0 / 216.2 / 33.4 | 960.9 / 960.9 / 546.9 | 6 / 6 |
| [Two takes without music, WAV](runs/clean-reproduction/raw.jsonl) | 6 | 340.0 / 330.5 / 203.0 | -40.3% | 210.3 / 210.3 / 23.8 | 632.8 / 625.0 / 179.7 | 6 / 6 |

</details>

### Mac checks

The two-build rows below show main → final. The GPUI rows use the desktop workspace's release example. The Turbo rows use the same API driver as Windows in an optimized development build, two chunks, strict mode. All comparisons alternate order. RSS is peak process resident memory from wait4.

| M1 Pro, 1080p60 | n | Export, ms | Prepare, ms | Peak RSS, MiB | Decoded audio equal |
| --- | ---: | ---: | ---: | ---: | ---: |
| [GPUI, 15 s cut](mac/gpui/raw.jsonl) | 6 | 6,653.7 → 5,780.0 | 2,203.1 → 15.1 | 558.0 → 266.7 | 6/6 |
| [GPUI, two takes](mac/gpui/raw.jsonl) | 6 | 9,049.3 → 9,057.8 | 44.9 → 29.6 | 538.4 → 526.6 | 6/6 |
| [GPUI, two takes without music](mac/gpui/raw.jsonl) | 6 | 9,012.6 → 9,055.8 | 21.3 → 23.3 | 518.3 → 536.4 | 6/6 |
| [Turbo, 15 s cut](mac/turbo/raw.jsonl) | 3 | 5,514.0 → 3,040.9 | 2,212.4 → 24.8 | 757.9 → 795.2 | 3/3 |
| [Turbo, 15 s cut repeat](mac/turbo-repeat/raw.jsonl) | 9 | 4,970.6 → 2,957.6 | 2,214.3 → 25.9 | 803.8 → 793.8 | 9/9 |

The GPUI cut finished 13.1% sooner and used 291 MiB less peak memory. On the full reference the median difference was +8.5 ms in about nine seconds. The no-music control took 43 ms longer and used 18 MiB more at peak. Turbo completed sooner in all 12 pairs. Its first three pairs showed a higher median peak, so nine more were recorded. The direction changed on repeat. Both series are shown, with no consistent Turbo memory claim.

All 30 uninstrumented MP4 pairs matched on decoded video, float audio and timing. These are [GPUI checks](mac/gpui/verification.jsonl), [Turbo checks](mac/turbo/verification.jsonl) and [Turbo repeats](mac/turbo-repeat/verification.jsonl). These runs use hardware on the M1 Pro. They do not predict hardware encoder speed on Windows.

The [separate encoder probes](verification/encoder-input.json) compared 7,357,120 individual mix samples and 3,594 AAC input frames across the cut, full reference and control. PCM, plane data, timestamps and floating-point control state matched exactly. The [instrumented Apple AAC outputs](verification/trace-output.jsonl) differed after encoding even for the no-music control. The [earlier isolated AudioToolbox replay](https://github.com/dheeraj-juvvadi/Cap/tree/38a625b54ae2c2f2101b6a7a6682cb4dcce7bc10/scripts/perf-lab/music/apple-aac) reproduced the sensitivity to the callback. These diagnostic runs are excluded from timings.

<details>
<summary>Mac standalone WAV and MP3, optimized development build</summary>

| Test | n | Export time, ms | Change vs main | Peak MiB | CPU time, ms | Faster than main / PR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Two-take WAV](runs/mac-audio/raw.jsonl) | 18 | 88.2 / 129.2 / 84.1 | -4.7% | 55.7 / 41.2 / 42.2 | 128.5 / 125.6 / 124.8 | 18 / 18 |
| [10 min mic + system, WAV](runs/mac-audio/raw.jsonl) | 6 | 891.0 / 1,317.8 / 698.0 | -21.7% | 372.6 / 39.5 / 42.3 | 1,330.9 / 1,303.9 / 1,341.7 | 6 / 6 |
| [27 min 50 s speech, WAV](runs/mac-audio/raw.jsonl) | 6 | 2,653.5 / 2,690.9 / 2,224.3 | -16.2% | 346.3 / 38.8 / 39.1 | 2,632.5 / 2,659.2 / 2,621.6 | 6 / 6 |
| [30 s speech edit, WAV](runs/mac-audio/raw.jsonl) | 6 | 2,265.9 / 2,212.3 / 2,185.6 | -3.5% | 346.7 / 39.0 / 37.6 | 2,248.4 / 2,196.3 / 2,188.5 | 6 / 6 |
| [Two-take MP3](runs/mac-audio/raw.jsonl) | 6 | 326.9 / 369.2 / 305.3 | -6.6% | 55.6 / 42.5 / 41.9 | 375.4 / 374.9 / 372.7 | 6 / 6 |
| [30 s speech edit, MP3](runs/mac-audio/raw.jsonl) | 6 | 2,489.5 / 2,412.0 / 2,352.3 | -5.5% | 346.9 / 38.9 / 38.2 | 2,472.1 / 2,407.0 / 2,393.7 | 6 / 6 |
| [Overlapping music + hold, WAV](runs/mac-audio/raw.jsonl) | 6 | 105.9 / 145.3 / 96.6 | -8.8% | 57.8 / 43.4 / 44.2 | 145.2 / 141.1 / 139.4 | 6 / 6 |
| [Music past the last clip, WAV](runs/mac-audio/raw.jsonl) | 6 | 93.9 / 130.7 / 87.3 | -7.0% | 56.1 / 43.1 / 42.2 | 131.6 / 129.0 / 126.9 | 5 / 6 |
| [Speech without music, WAV](runs/mac-audio/raw.jsonl) | 6 | 2,612.7 / 2,615.3 / 2,600.7 | -0.5% | 33.5 / 33.5 / 31.5 | 2,570.3 / 2,576.5 / 2,518.9 | 4 / 4 |
| [Two takes without music, WAV](runs/mac-audio/raw.jsonl) | 6 | 83.0 / 83.4 / 82.3 | -0.8% | 35.6 / 35.9 / 32.0 | 81.2 / 81.2 / 76.6 | 4 / 4 |

</details>

<details>
<summary>First fix only, before the standalone decoder change</summary>

[First Windows run](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49996882184) with the same main and reviewed PR. The third build here is the first fix, <code>cc6d83ba</code>. These results are kept separate from the final head. The following supplementary results cover the six standard cuts at 360p30. Full-reference and Turbo spot checks are shown above for the final revision.

| Test | n | Export time, ms | Change vs main | Peak MiB | CPU time, ms | Faster than main / PR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [cut-a · 15 s MP4 cut](runs/read-ahead-cut-a/raw.jsonl) | 2 | 369,092.3 / 366,407.8 / 363,962.8 | -1.4% | 730.5 / 417.8 / 417.3 | 410,875.0 / 408,062.5 / 406,562.5 | 2 / 2 |
| [cut-b · 15 s MP4 cut](runs/read-ahead-cut-b/raw.jsonl) | 2 | 405,092.6 / 401,598.3 / 403,940.3 | -0.3% | 733.5 / 416.9 / 417.0 | 446,632.8 / 444,570.3 / 448,085.9 | 1 / 1 |
| [cut-c · 15 s MP4 cut](runs/read-ahead-cut-c/raw.jsonl) | 2 | 390,063.9 / 387,974.1 / 384,457.2 | -1.4% | 732.8 / 416.1 / 421.3 | 432,265.6 / 431,968.8 / 429,375.0 | 2 / 1 |

In the six matched standard cuts, the median change versus main was **-1.39% (5/6 lower)** for export time, **-43.01% (6/6 lower)** for peak memory and -0.84% (5/6 lower) for CPU time. The median paired reduction in preparation time was 1,292 ms. Export time versus the reviewed PR was -0.67% (4/6 lower).

#### Server 2025

| Test | n | Export time, ms | Change vs main | Peak MiB | CPU time, ms | Faster than main / PR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Two-take WAV](runs/read-ahead-audio-2025/raw.jsonl) | 24 | 200.6 / 244.2 / 194.8 | -2.9% | 231.8 / 216.2 / 219.5 | 515.6 / 453.1 / 515.6 | 15 / 23 |
| [Two-take MP3](runs/read-ahead-audio-2025/raw.jsonl) | 12 | 433.9 / 483.1 / 430.1 | -0.9% | 231.9 / 216.4 / 219.7 | 734.4 / 734.4 / 742.2 | 7 / 12 |
| [10 min mic + system, WAV](runs/read-ahead-audio-2025/raw.jsonl) | 6 | 1,543.5 / 1,750.7 / 1,147.6 | -25.7% | 376.4 / 46.8 / 48.6 | 1,664.1 / 1,546.9 / 2,031.2 | 6 / 6 |
| [27 min 50 s speech, WAV](runs/read-ahead-audio-2025/raw.jsonl) | 6 | 3,577.1 / 2,883.6 / 1,884.6 | -47.3% | 352.3 / 46.2 / 47.1 | 2,500.0 / 2,632.8 / 2,632.8 | 6 / 6 |
| [30 s speech edit, WAV](runs/read-ahead-audio-2025/raw.jsonl) | 6 | 1,256.2 / 1,095.9 / 1,081.1 | -13.9% | 352.4 / 46.3 / 47.1 | 1,250.0 / 1,109.4 / 1,109.4 | 6 / 5 |
| [30 s speech edit, MP3](runs/read-ahead-audio-2025/raw.jsonl) | 6 | 1,497.9 / 1,354.6 / 1,333.7 | -11.0% | 352.2 / 46.3 / 47.1 | 1,515.6 / 1,328.1 / 1,398.4 | 6 / 4 |
| [Overlapping music + hold, WAV](runs/read-ahead-audio-2025/raw.jsonl) | 12 | 215.7 / 256.8 / 236.1 | +9.5% | 233.8 / 218.2 / 221.5 | 507.8 / 468.8 / 531.2 | 5 / 10 |
| [Music past the last clip, WAV](runs/read-ahead-audio-2025/raw.jsonl) | 12 | 201.0 / 250.5 / 198.8 | -1.1% | 232.2 / 216.7 / 220.1 | 500.0 / 468.8 / 507.8 | 5 / 11 |
| [Speech without music, WAV](runs/read-ahead-audio-2025/raw.jsonl) | 12 | 2,801.3 / 2,781.9 / 2,771.0 | -1.1% | 40.6 / 40.6 / 40.5 | 2,625.0 / 2,593.8 / 2,421.9 | 6 / 10 |

#### Server 2022

| Test | n | Export time, ms | Change vs main | Peak MiB | CPU time, ms | Faster than main / PR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Two-take WAV](runs/read-ahead-audio-2022/raw.jsonl) | 24 | 251.6 / 299.9 / 244.3 | -2.9% | 227.8 / 212.4 / 215.6 | 656.2 / 609.4 / 656.2 | 21 / 24 |
| [Two-take MP3](runs/read-ahead-audio-2022/raw.jsonl) | 12 | 516.1 / 576.8 / 507.4 | -1.7% | 228.0 / 212.4 / 215.8 | 914.1 / 875.0 / 906.2 | 9 / 12 |
| [10 min mic + system, WAV](runs/read-ahead-audio-2022/raw.jsonl) | 6 | 2,153.6 / 2,609.4 / 1,579.0 | -26.7% | 372.7 / 43.1 / 44.8 | 2,750.0 / 2,593.8 / 3,031.2 | 6 / 6 |
| [27 min 50 s speech, WAV](runs/read-ahead-audio-2022/raw.jsonl) | 6 | 5,358.5 / 5,350.1 / 3,917.5 | -26.9% | 348.8 / 42.4 / 43.3 | 5,007.8 / 5,062.5 / 5,171.9 | 6 / 6 |
| [30 s speech edit, WAV](runs/read-ahead-audio-2022/raw.jsonl) | 6 | 1,683.5 / 1,540.1 / 1,502.8 | -10.7% | 348.7 / 42.4 / 43.4 | 1,695.3 / 1,554.7 / 1,554.7 | 6 / 6 |
| [30 s speech edit, MP3](runs/read-ahead-audio-2022/raw.jsonl) | 6 | 1,909.6 / 1,750.7 / 1,726.8 | -9.6% | 348.7 / 42.5 / 43.4 | 1,945.3 / 1,765.6 / 1,781.2 | 6 / 4 |
| [Overlapping music + hold, WAV](runs/read-ahead-audio-2022/raw.jsonl) | 12 | 267.7 / 314.0 / 259.5 | -3.1% | 229.9 / 214.4 / 217.7 | 679.7 / 656.2 / 648.4 | 9 / 12 |
| [Music past the last clip, WAV](runs/read-ahead-audio-2022/raw.jsonl) | 12 | 258.0 / 306.1 / 249.0 | -3.5% | 228.4 / 212.8 / 216.1 | 656.2 / 625.0 / 671.9 | 11 / 12 |
| [Speech without music, WAV](runs/read-ahead-audio-2022/raw.jsonl) | 12 | 5,216.5 / 5,217.9 / 5,179.7 | -0.7% | 36.9 / 36.8 / 36.8 | 4,937.5 / 4,937.5 / 4,875.0 | 9 / 10 |

The first Server 2025 overlap test took 9.5% longer than main. [Fresh hosts](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49999661239) repeated the same executable hashes. With 48 overlap triplets per host the medians were 3.8% and 3.4% lower than main. All 408 measured standalone triplets across these four runs matched, including 348 WAV files per build and 60 decoded MP3 comparisons.

| Test | n | Export time, ms | Change vs main | Peak MiB | CPU time, ms | Faster than main / PR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [repeat-2025 · Overlapping music + hold, WAV](runs/read-ahead-repeat-2025/raw.jsonl) | 48 | 220.3 / 263.9 / 212.0 | -3.8% | 233.8 / 218.2 / 221.6 | 531.2 / 507.8 / 546.9 | 32 / 47 |
| [repeat-2025 · Two-take WAV](runs/read-ahead-repeat-2025/raw.jsonl) | 24 | 210.4 / 255.4 / 204.9 | -2.6% | 231.8 / 216.2 / 219.5 | 546.9 / 484.4 / 531.2 | 18 / 24 |
| [repeat-2025 · Music past the last clip, WAV](runs/read-ahead-repeat-2025/raw.jsonl) | 24 | 210.7 / 258.8 / 209.7 | -0.5% | 232.2 / 216.7 / 220.0 | 523.4 / 507.8 / 546.9 | 13 / 24 |
| [repeat-2025 · Two-take MP3](runs/read-ahead-repeat-2025/raw.jsonl) | 12 | 454.9 / 512.0 / 454.0 | -0.2% | 231.9 / 216.3 / 219.6 | 789.1 / 765.6 / 773.4 | 8 / 12 |
| [repeat-2022 · Two-take MP3](runs/read-ahead-repeat-2022/raw.jsonl) | 12 | 595.3 / 667.3 / 587.1 | -1.4% | 228.0 / 212.3 / 215.7 | 1,031.2 / 1,039.1 / 1,054.7 | 7 / 11 |
| [repeat-2022 · Music past the last clip, WAV](runs/read-ahead-repeat-2022/raw.jsonl) | 24 | 351.0 / 411.1 / 337.5 | -3.8% | 228.3 / 212.6 / 216.1 | 781.2 / 765.6 / 781.2 | 24 / 24 |
| [repeat-2022 · Two-take WAV](runs/read-ahead-repeat-2022/raw.jsonl) | 24 | 344.1 / 406.0 / 332.5 | -3.4% | 227.9 / 212.3 / 215.6 | 765.6 / 750.0 / 765.6 | 20 / 22 |
| [repeat-2022 · Overlapping music + hold, WAV](runs/read-ahead-repeat-2022/raw.jsonl) | 48 | 363.0 / 424.9 / 350.9 | -3.4% | 229.9 / 214.3 / 217.7 | 796.9 / 765.6 / 812.5 | 39 / 46 |

</details>

## Fixtures and output checks

- The two-take project is [Cap’s reference recording](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e), about 30.8 seconds with a camera, microphone and system audio. The 10-minute recording loops its first mic and system sources into mono and stereo Opus tracks. The overlap test adds a third cue and a fullscreen hold. The tail test extends the last cue by 1.25 seconds.
- The speech source is [A Scandal in Bohemia, LibriVox](https://archive.org/download/adventures_sherlock_holmes_rg_librivox/adventuresholmes_01_doyle_64kb.mp3), SHA-256 `08dbdb62400d61e51ef3bc1cb6112306c5cf253821f5f295e2b0b698d35e70f2`. The 15-second cut uses this long mic track with the first reference display. It stresses preparation and validation of the unused audio, so gains will vary with source length and codec.
- Music uses two placements of Cap’s bundled `lofi-study-calm-peaceful-chill-hop-fassounds.mp3`, with separate trims, level and fades. Timing runs turn off Studio Sound. The no-music controls omit both placements. The test uses identical settings for each build within a triplet.
- All WAV files were checked for 48 kHz stereo PCM16 and compared by whole-file SHA-256. For MP3 and MP4 the Windows driver hashes FFmpeg `framemd5` output for decoded float audio, and separately for decoded video with frame timing preserved. These checks cover decoded frames, sample counts and per-stream timestamps. No encoded MP4 byte identity is assumed.
- [Eight extra WAV fixtures](verification/events.json) cover recorded clicks, generated key presses, both together, no events, legacy timing repairs, nonzero offsets, a fullscreen hold and the retimed fallback. Each setting changed the output. All three builds produced the same bytes for each fixture.

## Checks and compatibility

[Windows](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50001101225/job/154127364388) and [Linux](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50001101225/job/154127364494) each passed 554 library tests, six MP4 output and cancellation tests, and two Studio Sound checks against the public fixture. The [Windows GPUI](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50001101225/job/154127364371) and [Linux GPUI](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50001101225/job/154127364668) checks passed too. The local Mac passed 555 library tests and all six MP4 checks. Formatting and strict Clippy passed.

The [hosted Mac](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50001101225/job/154127364444) failed a headless playback clock assertion at `native_tests.rs:652` while its export, cancellation and Studio Sound checks passed. A [separate clock test](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49998238207/job/154117977030) alternated 40 fresh processes per build. It reproduced on main 14 times and the first fix 11 times. The playback clock and its assertion are unchanged.

All [120 orders](compatibility/all-orders.csv) of the five pinned PRs (#5503, #5515, #5523, #5530, #5565) merged locally to the same tree. The combined build passed six MP4 integration checks. In [12 combined exports](compatibility/results.json) video and timestamps matched, including both creating and replacing the output with or without music. Cached track reuse engaged on eligible recordings and stayed off for short and no-editor controls. Decoded Apple AAC differed across binaries in this matrix. The [12 encoder traces](compatibility/trace-results.json) matched exactly. The compatibility baseline used `ab926cd3f`, with identical Rust crates, root manifests and GPUI workspace to `f23d7b34a`.

## Reproduce

Run `python3 -B verify.py` here with Python 3.10 or later. It checks [file hashes](SHA256SUMS), build order, fixture identity, output fingerprints, measured medians, within-triplet MP4 comparisons and trace summaries. For new three-build measurements, pass one or more directories containing `metadata.json`, `raw.jsonl` and `summary.jsonl`. The raw records use `before` for main, `original` for the reviewed PR and `after` for the revision in each directory’s metadata.

### Windows

Use Git Bash on x64 Windows with a recent Git, x64 Node.js, x64 Python 3.10+ and pip, rustup, Visual Studio 2022 C++ Build Tools and Windows SDK, LLVM/Clang, CMake, PowerShell and the Visual C++ runtime. Use a short writable temporary path with enough space for the build. The [script](reproduce-windows.sh) downloads the exact sources and fixtures, sets up native dependencies and builds the three executables. It writes to a new temporary directory and prints the results path. A local run uses the same host for each selected workload. GitHub used separate hosted machines for the three standard cut jobs.

```bash
bash reproduce-windows.sh audio-2025 cut-a cut-b cut-c reference turbo
# Run separately on Server 2022 to use the matching order offset.
bash reproduce-windows.sh audio-2022
# Or choose individual cases. The count excludes one warm-up.
bash reproduce-windows.sh official-wav:12 overlap-wav:12 dual-wav:6 cut-wav:6 official-mp3:6 control-wav:6
```

If the recording download fails its hash check, the harness explicitly marks a looped fallback in the log and records its hash in metadata. Compare that input separately. `BENCH_FPS=30 bash reproduce-windows.sh trim-mp4:6` tests the final code at 30 fps.

### Apple silicon

Run [bash mac/reproduce.sh](mac/reproduce.sh) with Xcode, the Metal toolchain, Node.js, Rust 1.88 and stable, Python 3.10+, FFmpeg and FFprobe. It creates a temporary checkout, builds the GPUI example and the standalone driver and runs the [input-sound checks](verification/check-events.py) and [encoder trace comparison](verification/check-traces.py). The local Mac used an M1 Pro with 16 GiB, macOS 27.2.1 and stable Rust 1.100 for GPUI. Traces contain source audio. Use public inputs and keep traces local.

The optional [combined check](compatibility/reproduce.sh) uses the [previously published drivers](../compatibility/README.md) in the same evidence branch. Run it from a prepared Cap checkout with the five [pinned heads](compatibility/all-orders.py) and base commit locally available, with `FIXTURE` set to the absolute directory of the reference recording. Use a recent Git with `merge-tree --write-tree --stdin`.
