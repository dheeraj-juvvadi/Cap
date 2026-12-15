# Measuring the GPUI camera window

[Cap #5528](https://github.com/CapSoftware/Cap/pull/5528) changes how the unblurred macOS preview obtains BGRA buffers. The [original converter benchmark](https://github.com/dheeraj-juvvadi/Cap/tree/463139325e3243f01580f21801dc0e92d0fc9376/scripts/perf-lab/pool) measured memory, CPU and pixel equality. This follow-up measures which frames made it through the real GPUI camera window to a presented Metal drawable.

## Active-display results

I ran a standard 230 px round `CameraWindow` on an M1 Pro with 16 GiB, macOS 27.2.1 and Rust 1.100.0. The input was **synthetic 420v video**. I did not use a webcam. The camera window used the native display link, default settings, the production conversion worker, GPUI's IOSurface drawing path and Metal. This isolates presentation and buffer retention. It does not test the sensor, capture driver, concurrent recording, blur or subjective smoothness.

I count an input ID once if the associated drawable has a positive Metal presentation timestamp. Two fresh-process pairs per setting reverse order. Each process runs for 12 seconds. The steady interval excludes the first second and final half second. The final column includes both ends of each run. The arrow compares the original six-buffer ring with the new pool.

| Input | Distinct steady IDs presented | Eligible per build | Median run p95 gap, ms | All IDs presented, including startup |
| --- | ---: | ---: | ---: | ---: |
| 1080p30 | 630 → 630 | 630 | 45.8 → 50.0 | 718 → 718 of 720 |
| 4K30 | 630 → 630 | 630 | 45.8 → 45.8 | 718 → 719 of 720 |
| 1080p60 | 1,256 → 1,256 | 1,260 | 25.0 → 25.0 | 1,430 → 1,431 of 1,440 |

**There were no pool acquisition failures in the normal runs**, including startup. At 60 fps all 1,260 steady IDs on each build reached the window and were converted, but four per build did not reach a scene draw. Frame cadence still varied even at 30 fps. The 1080p30 p95 gap increased in this small sample. The longest steady gap at 30 fps was 58.3 ms on both builds across the two input sizes. A successful conversion alone does not count as a presentation.

[Per-run results](m1.jsonl) · [Stage events](m1-events.jsonl) · [Display status at both ends of every process](m1-display.jsonl)

## Forced buffer pressure

In a separate 1080p30 run I retained the current preview surfaces externally starting at input 72, then released them before input 90. After six were held, Core Video returned its allocation-threshold status (−6689) for IDs 77–89. These **13 consecutive frames** did not present. The presentation gap was 458.3 ms. ID 90, the first input after release, presented successfully. The pool can cause a visible pause if all six outputs stay busy. No extra references were held in normal measurements.

## Independent hosted check

The [Intel runner on macOS 15.8.3](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49592750488/job/152714359538) completed four pairs per input setting with the native window and display callbacks. The parallel arm64 camera job could not acquire a runner. The Apple silicon camera data above come from the physical M1 Pro. [Hosted samples](hosted.jsonl) · [Hosted events](hosted-events.jsonl)

| Input | Eligible per build | Reached the window | Converted | Distinct IDs presented | Median run p95 gap, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1080p30 | 1,260 | 1,041 → 1,069 | 852 → 912 | 852 → 910 | 130.4 → 104.6 |
| 4K30 | 1,260 | 997 → 1,015 | 798 → 822 | 798 → 820 | 134.0 → 133.2 |
| 1080p60 | 2,520 | 1,579 → 1,570 | 1,275 → 1,255 | 1,215 → 1,220 | 36.2 → 36.9 |

**Both versions missed many input frames on the VM.** There were zero allocation-threshold returns in the 12 normal pool runs. At 4K30 the pool build missed 440 of 1,260 scheduled IDs. Of those, 245 never reached the window through the one-slot synthetic handoff, another 193 did not produce a converted result, and two converted IDs did not reach a draw. This is a loaded virtual machine and the input handoff itself can drop frames. The counts do not estimate a physical camera's drop rate. The forced six-buffer control did trigger six threshold returns and presented again on input 91.

Run `python3 check.py hosted` to recompute the table.

## Instrumentation

- The [test entry point](lab.rs) bypasses device selection and maintains a stable input epoch. It prepares eight deterministic frames and attaches a new sample timestamp to every input. A one-slot handoff drives `CameraWindow::frame_arrived`. This exercises the preview window without starting a capture session. Each run gets a disposable profile.
- The [instrumentation script](instrument.py) carries the ID through the worker, records buffer acquisition failures and maps each converted output to its ID. At draw time a hook on the GPUI Metal renderer copies that ID into the drawable's presented handler. It records the timestamp without retaining the camera buffer. Distinct IDs avoid double-counting redraws of one frame.
- The summary records source, arrival, conversion, scene draw and presentation separately. The `present` field counts IDs with a callback, whereas `positive_present` counts IDs with nonzero timestamps. The report uses the latter. Published event times preserve nanosecond intervals and shift the first positive timestamp to 1 s. Gap counts use integer nanoseconds to avoid floating-point classification at exactly 1.5 frame intervals. The original floating-point count is retained for audit.
- A separate [diagnostic run](driven.jsonl) used [software refresh callbacks](drive.py) while the local display was asleep. The display woke partway through that run. It is excluded from the table. [Diagnostic events](driven-events.jsonl) show why callbacks with zero presentation time cannot establish visibility. The active-display runs used separate binaries without that driver.

## Reproduction

Run `python3 check.py m1` here to recompute the active-display counts from the saved events. Run `python3 check.py driven` separately for the excluded diagnostic. The [hosted workflow](panel.yml) and [build script](build.sh) document the checkout and dependency setup. The precise instrumentation is also available in the [runner commit](https://github.com/dheeraj-juvvadi/Cap/tree/aa2e02f6fb4bcfc7b41dbdebea311b6e7fd78a5f/scripts/perf-lab).

For the local run, put a disposable copy of Cap at `local/Cap` beside these scripts and prepare the patched GPUI dependency at `local/zed-cap` using Cap's setup scripts. Start from `a4a461ca88d3c4c8efb9402b13956c88ac55c696`. As in `build.sh`, restore only `apps/desktop-gpui/src/camera_window.rs` from `6dda0f6e37ef` for the ring, then from the PR revision for the pool. Run `instrument.py before` and `instrument.py after` respectively from the Cap root before each build. Use native `cargo +stable build --locked --manifest-path apps/desktop-gpui/Cargo.toml --bin cap-gpui` with `CARGO_PROFILE_DEV_DEBUG=0`. Preserve the two resulting executables as `gpui-before` and `gpui-after` next to `cap-gpui`, and use the framework links described in `build.sh`. Run `python3 natural.py` from this directory with an active display. It uses the same window as the hosted driver, two pairs instead of four, and performs the pressure control last.
