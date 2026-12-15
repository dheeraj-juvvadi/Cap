# macOS camera preview memory

The [GPUI camera preview](https://github.com/dheeraj-juvvadi/Cap/blob/a4a461ca88d3c4c8efb9402b13956c88ac55c696/apps/desktop-gpui/src/camera_window.rs#L571-L637) can reuse a full-resolution BGRA IOSurface once the scene and Metal release it. The [base](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/src/camera_window.rs#L629-L645) allocates six up front. Core Video now hands out surfaces on demand, up to six per pool. With two preceding frames held, the converter needs a third surface for the next frame. At 4K, three fewer 3840×2160×4 byte buffers account for 94.92 MiB.

The [default](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/src/store.rs#L87-L97) has mirror and background effects off. The comparison below measures the process footprint added by the converter and texture imports under explicit retention conditions. It excludes live capture, GPU draws, display scheduling, the rest of the window and recording. The number of frames retained by a running window can vary. The measurements do not establish a whole-app memory, CPU, FPS or export improvement.

## Physical Mac

Apple M1 Pro, 16 GiB, macOS 27.2.1. [Process samples](results/m1-pro.csv) and [pixel checks](results/m1-pro-parity.txt). Each arrow goes from base to candidate. Timings are milliseconds per frame. “Over” counts calls longer than 33.3 ms across all runs in each row.

| Input | Pairs | IDs | MiB | Paired saving, MiB | p50 | p95 | CPU | Over |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1080p default | 4 | 6 → 3 | 48.09 → 24.33 | +23.703 to +23.812 | 2.718 → 2.576 | 4.073 → 4.348 | 1.526 → 1.371 | 0 → 0 |
| 4K default | 4 | 6 → 3 | 190.45 → 95.49 | +94.922 to +94.984 | 6.967 → 7.118 | 9.226 → 10.068 | 3.500 → 3.642 | 0 → 0 |
| 1080p mirrored | 2 | 6 → 3 | 56.12 → 32.42 | +23.656 to +23.734 | 4.308 → 3.949 | 6.420 → 6.870 | 2.047 → 1.725 | 0 → 0 |
| 4K mirrored | 2 | 6 → 3 | 222.32 → 127.16 | +95.157 to +95.172 | 12.527 → 11.722 | 16.565 → 14.929 | 5.179 → 4.688 | 0 → 0 |
| 1080p → 720p cap | 1 | 6 → 6 | 21.75 → 21.78 | -0.031 | 2.579 → 2.462 | 4.135 → 4.244 | 1.310 → 1.156 | 0 → 0 |
| 4K, four prior | 1 | 6 → 5 | 190.44 → 158.86 | +31.579 | 5.583 → 6.017 | 8.166 → 7.540 | 2.598 → 2.044 | 0 → 0 |

Memory fell in every unblurred pair, including the four-frame pressure control. The capped blur input kept the original six surfaces. All 1,704 timed conversions finished within 33.3 ms, although default p95 increased in three of four pairs at each resolution. CPU time moved in both directions.

The separate alternating-order diagnostic also had mixed results. For example, mirrored 4K latency was lower in both fresh-process pairs above. In the two within-process repeats its median paired difference was 0.574 ms and 0.041 ms higher. These timings do not support a reliable speedup.

### Sustained 4K preview

The [longer control](results/m1-pro-sustained.csv) runs two pairs with two earlier frames held. Each fresh process converts 3,900 frames at 30 Hz for about 130 seconds. After the first pair showed higher CPU time, the second pair repeated the test in reverse order. Peak and final footprint are both relative to the starting sample.

| Pair | Variant | Output IDs | Median MiB | Peak MiB | Final MiB | p50 ms | p95 ms | CPU ms | Above 33.3 ms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | before | 6 | 190.500 | 190.578 | 190.578 | 4.955 | 6.889 | 1.613 | 1 |
| 1 | after | 3 | 95.563 | 95.625 | 95.625 | 5.738 | 7.685 | 1.958 | 0 |
| 2 | after | 3 | 95.609 | 95.672 | 95.672 | 6.257 | 8.262 | 2.143 | 1 |
| 2 | before | 6 | 190.531 | 190.609 | 190.609 | 6.475 | 8.551 | 2.433 | 1 |

Both pairs saved about 94.93 MiB. In pair 1 the candidate used 0.345 ms more CPU per frame and in pair 2 it used 0.290 ms less. Across these two pairs, median CPU was 2.023 → 2.051 ms per frame and p95 latency was 7.720 → 7.974 ms.

### Longer 1080p control

[Four follow-up pairs](results/m1-pro-confirm.csv) used 600 frames per process, 30 Hz and two prior outputs. The converter added 48.14 → 24.36 MiB. Median latency was 3.446 → 3.466 ms and p95 was 4.890 → 4.736 ms, with zero overruns in 4,800 conversions.

Process CPU rose from 1.427 to 1.546 ms per frame, up 8.4% in this harness. It increased in all four pairs, by 0.068 to 0.174 ms per frame. Multiplying the unrounded median difference by 30 gives about 3.6 ms of extra CPU time per second, or 0.36% of one core. This measures the paced loop including texture imports. Whole-application CPU remains unmeasured.

### First conversion

Each of [16 additional process pairs](results/m1-pro-cold.csv) makes exactly one call with no warm-up. Its timer includes session creation, buffer setup and conversion. Camera startup, process launch, input generation and the Metal device and texture cache are outside the timer. Each process sees one output ID on the first call. The initial physical footprint was similar for both variants. The six-surface baseline uses more physical memory as it writes to the rest of the ring.

| Input | Pairs | First conversion, ms | Lower latency in | Above 33.3 ms |
| --- | ---: | ---: | ---: | ---: |
| 1080p | 8 | 3.590 → 3.334 | 7/8 | 0 → 0 |
| 4K | 8 | 6.583 → 6.413 | 6/8 | 0 → 0 |

## Hosted Mac

[GitHub Actions](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49499018481) ran the same 28 fresh processes on a virtual Apple M1 with macOS 15.8.3. The [runner source](https://github.com/dheeraj-juvvadi/Cap/tree/edecaba60eb1f1e801e5da67c61cedd85a82d505/scripts/perf-lab) uses the same production file and benchmark driver. [Process samples](results/macos-15.csv), [pixel checks](results/macos-15-parity.txt) and [test output](results/macos-15-tests.txt) are included.

| Input | Pairs | IDs | MiB | Paired saving, MiB | p50 | p95 | CPU | Over |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1080p default | 4 | 6 → 3 | 49.57 → 25.80 | +23.703 to +23.891 | 1.730 → 1.835 | 3.676 → 4.879 | 0.444 → 0.516 | 0 → 2 |
| 4K default | 4 | 6 → 3 | 191.91 → 96.98 | +94.844 to +95.031 | 2.587 → 2.643 | 6.985 → 3.970 | 0.366 → 0.434 | 0 → 0 |
| 1080p mirrored | 2 | 6 → 3 | 57.80 → 34.12 | +23.563 to +23.797 | 3.069 → 3.467 | 9.162 → 10.689 | 0.781 → 0.777 | 0 → 0 |
| 4K mirrored | 2 | 6 → 3 | 223.92 → 128.91 | +94.875 to +95.140 | 5.195 → 5.095 | 7.037 → 6.931 | 0.747 → 0.813 | 0 → 0 |
| 1080p → 720p cap | 1 | 6 → 6 | 27.56 → 27.59 | -0.031 | 3.038 → 3.072 | 6.640 → 7.084 | 0.452 → 0.475 | 0 → 0 |
| 4K, four prior | 1 | 6 → 5 | 192.05 → 160.33 | +31.719 | 2.771 → 2.774 | 3.278 → 4.544 | 0.429 → 0.471 | 0 → 0 |

All eight default pairs used less memory. Process CPU per frame increased in all eight pairs, by 0.072 ms at 1080p and 0.068 ms at 4K by the difference of medians. Two of 300 candidate 1080p conversions exceeded 33.3 ms, compared with zero on the base. The VM logged a missing `AppleM2ScalerParavirtDriver` service match during a passing unit test. Its timing results are reported separately from the physical Mac.

## Measurement and controls

- [The driver](preview-pool.rs) compiles the production `frame` modules together. [The extractor](pool-extract.py) renames only the module. Both variants receive four cycling, deterministic video-range NV12 (`420v`) inputs as `NativeCameraFrame` values. VideoToolbox writes BGRA to an IOSurface at native resolution. The capped control uses the converter’s 1280×720 effect input size and excludes the blur model.
- Each process creates its inputs, Metal device and texture cache before sampling the initial `ri_phys_footprint`. It then converts 12 warm-up frames and runs at a scheduled 30 Hz. Each result receives a real `CVMetalTexture`. The harness holds the two preceding pixel buffers and texture wrappers, or four in the pressure control. Reusing any still-held IOSurface fails the run. “IDs” counts distinct output IOSurface IDs across that process, including warm-up.
- [The matrix](check.py) runs 14 fresh-process pairs. Order switches between base first and candidate first in each repeated scenario. Defaults measure 75 frames per process, mirrors 48 and controls 30. “MiB” is the sorted footprint sample at index `n / 2` minus the initial sample, divided by 1,048,576. The report takes medians across runs and shows the full range of same-pair savings. The CSV stores per-process statistics and initial, final and peak byte counts. It does not contain every frame’s footprint.
- The timer surrounds only `FrameConverter::convert`. Its sorted latency samples at zero-based indices `n / 2` and `floor(0.95 × n)` supply p50 and p95. Process CPU sums user and system time for the timed loop including texture creation, sampling and pacing, divided by the frame count. Conversion overruns and displayed frame drops are different measures.
- The separate [ordering diagnostic](alternating.rs) feeds each input to both converters in one process and alternates which runs first. Each block holds two earlier outputs per variant, warms up for 20 frames and measures 120. The [per-frame CSV](results/m1-pro-alternating.csv) has five ordered blocks and three metrics per block. Mirrored 4K is repeated in blocks 2 and 5. This run measures wall, thread CPU and process CPU around each conversion. It cannot attribute memory to a single variant.

## Correctness and lifetime

The parity pass compares dimensions, mirror flags and every visible BGRA byte for 240 paired conversions. It covers 640×360, 1280×720, 1920×1080 and 3840×2160. Every size cycles through raw, mirrored, capped, mirrored capped and raw again. Each sequence includes a forced converter rebuild. Stride padding is excluded.

The app’s [Core Video wrapper](https://github.com/dheeraj-juvvadi/Cap/blob/a4a461ca88d3c4c8efb9402b13956c88ac55c696/apps/desktop-gpui/src/camera_window.rs#L2631-L2637) holds a reference to the frame. Cap’s GPUI patch [holds the texture wrapper](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/patches/zed-gpui.patch#L582-L611) until [command-buffer completion](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/patches/zed-gpui.patch#L694-L709). Retaining a `CVMetalTexture` keeps the underlying image in use under the SDK contract in `CVMetalTextureCache.h`.

If all six buffers are busy, the converter skips that preview frame and retries on the next submission. The previous image remains visible. Six is a bound per output pool. A mirrored preview still has one scratch buffer, and old generations may coexist during changes. If initial pool setup or its first allocation fails, conversion tries the existing ring path. The pool checks Core Video return codes directly because [the pinned binding](https://github.com/CapSoftware/cidre/blob/bf84b67079a89d6eaf01c1dab073baaba1ea8f77/cidre/src/os.rs#L159-L162) can abort under Rust 1.100 debug checks when the limit returns −6689.

The [blur worker](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/src/camera_blur.rs#L324-L355) caches imported textures by buffer address and generation. Effect inputs retain the fixed ring. Entering and leaving that mode changes the generation even when the dimensions match.

The [native tests](results/m1-pro-tests.txt) hold six pixel buffers or six texture wrappers alone, check that the next acquisition fails, release one and check that acquisition resumes. They also cover a blur toggle with unchanged dimensions.

The [standalone app test run](results/gpui-tests.txt) used Rust 1.100.0 with debug assertions and Cap’s prepared GPUI dependency. All 28 camera-window tests passed, including the three new ones. The two [supplemental tests](bridge-check.rs) call the production conversion worker with bounded channels. One made 96 handoffs through the Core Video wrapper and texture cache with three distinct IOSurfaces, then saturated the pool and confirmed recovery. The other sent a burst of 120 jobs with a deliberately slow consumer and three prior textures retained. The worker coalesced stale inputs to 59 outputs in that run, delivered the final job and had no alias or unexpected pool miss. The number coalesced is schedule-dependent. The standalone app binary also passed `cargo +stable check --locked -j 3 --bin cap-gpui` with warnings outside the changed file.

## Reproduce

Validate the included data from this folder using Python 3.9 or newer. The checker verifies the [file hashes](manifest.json), run matrix, pair order, value ranges and parity logs, then recomputes summaries. No speed or memory improvement is required for validation to pass.

```sh
python3 check.py
```

To rerun, use a Metal-capable Mac with macOS 13 or newer for the mirror cases, Xcode tools, Node.js, Python and rustup. In a Cap checkout with [the candidate](https://github.com/dheeraj-juvvadi/Cap/tree/a4a461ca88d3c4c8efb9402b13956c88ac55c696) and base commit `6dda0f6e37ef664094d0d79c7ed156a3d9dabd85` available locally, run the following from the repository root. Replace `/path/to/evidence` with this folder. The drivers generate the inputs and never open a camera or microphone.

```sh
rustup toolchain install 1.88.0 --profile minimal
node scripts/setup.js
SUSTAINED=1 bash /path/to/evidence/run.sh
```

[run.sh](run.sh) creates and removes a temporary example in `crates/recording/examples/preview-pool`. It uses Cargo’s locked development profile with `cap-recording` at optimization level 2, debug symbols disabled and incremental compilation off. The printed temporary directory contains the reports. The hosted job uses the same driver, matrix and compiler settings and omits the sustained, first-frame and ordering diagnostics. Omit `SUSTAINED=1` to skip both longer controls. The local CSV preserves the two separate 4K sessions in order. The reproduction script runs those pairs consecutively.

The optional [bridge tests](bridge-check.rs) need a standalone GPUI workspace prepared with [Cap’s GPUI patches](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/scripts/prepare-gpui-dependency.sh). From a disposable copy of the same candidate root, use `bash /path/to/evidence/run-bridge.sh`. This adds a test-only module to `camera_window.rs`, runs the app’s camera tests including Metal, checks the app binary and restores the file on exit. The normal PR tests run without this supplement from `apps/desktop-gpui`.

```sh
cargo +stable test --locked -j 3 --bin cap-gpui camera_window:: -- --include-ignored --test-threads=1
cargo +stable check --locked -j 3 --bin cap-gpui
```
