# Where the 4K BGRA time goes

This probe compares the two draw paths on [the version Richie reviewed](https://github.com/dheeraj-juvvadi/Cap/tree/243463d6cc2fe0285764064dbddc88e1c670858d). It runs on an Apple M1 Pro with 16 GiB, macOS 27.2.1, Rust 1.88.0 and Metal. The output is 3328×2160 on the 3840×2160 base. The test draws decoded screen and camera frames from the [reference project](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e/reference-recording.cap) to a BGRA IOSurface. The render call excludes decoding, uniform construction, encoding and presentation.

## Original result

The first seven pairs took [5.112 → 7.779 ms](initial.jsonl) per frame (+52.2%). The increase was concentrated in ordinary frames, with p50 rising from 3.964 to 6.852 ms and p95 falling from 20.326 to 17.837 ms. Five of the seven full-draw runs had a mean below 5.2 ms. None of the bounded runs did. No GPU timestamps or performance counters were recorded during that first batch.

The [randomized repeat](https://github.com/dheeraj-juvvadi/Cap/blob/7db146356e6d5049285a3e39f1dec3bbfad69bb3/scripts/perf-lab/render/runs/bgra-randomized.jsonl) gave +1.9% across ten pairs and +1.8% in a camera-off control. The [GPU counters captured alongside that repeat](prior-residency.jsonl) show a lower average active performance-state index for the bounded variant in all ten pairs. The median index was 4.92 → 4.28. The counters cover all GPU activity on the machine during each process.

## Follow-up experiment

One executable selects a full or bounded draw at runtime. I attached timestamps to the existing Metal command buffer and left Cap's wait and wgpu's polling code in place. Each timed call had one submitted command buffer. Each run warms up with 30 frames, then measures the following 360. The table shows the median of run means. A win means the bounded label had a lower wall time in that pair.

| BGRA case | Pairs | Render call, ms | GPU start to end, ms | GPU end to return, ms | Wins |
| --- | ---: | ---: | ---: | ---: | ---: |
| Same frame, full then bounded or reverse | 10 | 6.820 → 5.829 | 5.349 → 4.285 | 0.821 → 0.856 | 10 |
| Same frame, full draw twice | 6 | 6.655 → 6.615 | 5.150 → 5.176 | 0.802 → 0.759 | 3 |
| Same frame, camera hidden | 6 | 6.183 → 6.178 | 4.657 → 4.672 | 0.856 → 0.853 | 3 |
| Separate processes, unpaced | 12 | 6.464 → 6.745 | 5.020 → 5.247 | 0.812 → 0.846 | 6 |
| Separate processes, unpaced, camera hidden | 6 | 6.236 → 5.812 | 4.831 → 4.324 | 0.852 → 0.885 | 4 |
| Separate processes, paced at 60 Hz | 6 | 9.994 → 8.397 | 7.816 → 6.502 | 0.904 → 0.892 | 6 |
| Same frame, 1664×1080 | 6 | 4.218 → 3.492 | 2.646 → 2.105 | 0.895 → 0.727 | 6 |

In the first three rows both draws use the same decoded frames, uniforms, device, renderer and layers. Each label goes first exactly 180 times per measured run. The second row uses the same full draw under both labels. Hiding the camera leaves zero scissored layers for these frames. With the camera visible the bounded path applied a scissor to 345 of 360 measured frames at 3328×2160. The separate-process tests reverse order every other pair, with cases shuffled using seed 5515. The paced test waits before each call to space starts at least one 60 Hz interval apart. It does not include a GPUI window.

**The standalone results still vary.** In all 12 unpaced pairs the bounded process had a lower mean active GPU performance-state index (median 5.36 → 3.94). Slower GPU time tracked lower state across runs in both groups. In pair 7, for example, the 1.606 ms increase in wall time included 1.105 ms more GPU time and 0.194 ms more time between GPU completion and return. Across all pairs, p95 fell from 20.697 to 18.636 ms, with 22 calls above 16.67 ms in the median run on either path. These calls are not a count of missed presentations.

The same-frame comparison shows lower measured GPU time under matched conditions. The independent processes show that drawing less does not guarantee higher sustained throughput. The state counters are observational, at machine scope, and state selection itself can depend on workload. I cannot establish the cause of the original +52.2% without counters from that run.

## Reproduce

Run `python3 summarize.py frames.jsonl --check` with Python 3.10+ to recompute the table. The [raw data](frames.jsonl) contain all 77 processes, including an untimed verification pass with 390 matching pairs of visible BGRA hashes. Each row gives the frame number, draw order, variant label, number of applied scissors, number of command buffers, total call time, CPU time before submission, submission duration, GPU start relative to submission, GPU duration, completion callback delay and return delay. Times are in nanoseconds. State arrays hold active residency deltas for P1 through P15 after each group of 30 draws. Return delay starts at Metal's GPU end timestamp. The other parts of wall time include frame preparation, encoding and the wait for GPU start.

To repeat on a Mac, place a disposable archive of 243463d6cc2f in `native/` beside these scripts, run Cap's `node scripts/setup.js` there with the appropriate `RUST_TARGET_TRIPLE`, and then run the following from that archive. The probe modifies the disposable copy of the renderer and vendored Metal backend. Use an absolute fixture path.

```sh
python3 ../instrument.py
CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0 cargo build --locked -p cap-rendering --example metal-timestamps
python3 ../run.py /path/to/reference-recording.cap results
python3 ../summarize.py ../results --check
```

The host counters in this experiment come from Apple's IOReport GPU performance-state group. The collection script requires this group to exist. No clock or power settings were changed.
