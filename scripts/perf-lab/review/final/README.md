# Revised compositor checks

[Source at 94e11320e](https://github.com/CapSoftware/Cap/pull/5515/commits/94e11320e688c91f34ad38100a3fa57884ca0a94) · [Native runner tests](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49589089946) · [Benchmark sources](https://github.com/dheeraj-juvvadi/Cap/tree/9354604646ca1c78da8fab864747ef230b21e819/scripts/perf-lab)

## Pixel comparisons

The new test checks every pixel affected by the camera and shadow against the proposed bounds. It compares the full and bounded versions byte for byte, then draws the screen on top to check restoration of the shared pass. It calls the bounded implementation directly to cover the code on Windows, while production Windows continues drawing the full target.

The seeded comparison runs 1,024 cases with full and plain pipelines, borders, per-corner radii, shadows, offscreen placement, alpha, grading and motion-blur fallbacks. It checks 167,772,160 visible bytes per adapter. Each run had 923 cases with a visible effect and safely skipped 74 draws. The runner-only example calls the scissored helper directly on non-Mac adapters.

| Adapter | Exact comparisons | Other checks |
| --- | ---: | --- |
| [Server 2022 WARP, 10.0.20348.5756](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49589089946/job/152701125191) | 1,024/1,024 | 7 focused and 21 integration tests passed |
| [Server 2025 WARP, 10.0.26100.33648](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49589089946/job/152701124489) | 1,024/1,024 | 7 focused and 21 integration tests passed |
| [Linux llvmpipe Vulkan](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49589089946/job/152701125417) | 1,024/1,024 | 7 focused and 21 integration tests passed |
| [Apple M1 Pro Metal](randomized.txt) | 1,024/1,024 | 7 focused and 21 integration tests passed |

## Clean local builds

I rebuilt both variants using Rust 1.88.0 on an M1 Pro with 16 GiB, macOS 27.2.1. The machine's display was asleep during the follow-up work. These tests use offscreen surfaces. Rust's development profile uses opt-level 2, debug symbols off and incremental compilation off. The [base](render-before-build.txt) and [revised](render-after-build.txt) manifests list the hashes of the example and renderer sources. The unmodified example takes the [reference project](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e/reference-recording.cap), renders 30 warmup and 360 measured frames at 60 fps timeline positions, and returns each IOSurface before moving on. The timer excludes decode, encoding and UI presentation.

Each process handled one variant. The [measurement script](pairs.py) uses a shuffled schedule with equal numbers of each order per workload. Times are medians of per-process render means or p95s. The comparison is against `6dda0f6e37ef`. [Individual samples and per-frame hashes](measurements.jsonl)

| Surface, output | Pairs | Render call, ms | Change | Faster pairs | p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| BGRA 1664×1080 | 6 | 5.130 → 4.199 | −18.2% | 6 | 7.813 → 7.779 |
| BGRA 3328×2160 | 12 | 9.392 → 6.682 | −28.9% | 12 | 19.915 → 18.336 |
| BGRA 3328×2160, camera hidden | 6 | 6.910 → 6.862 | −0.7% | 3 | 17.734 → 18.067 |
| NV12 1664×1080 | 6 | 1.725 → 1.548 | −10.3% | 5 | 5.564 → 4.956 |
| NV12 3328×2160 | 6 | 4.401 → 3.754 | −14.7% | 6 | 20.141 → 17.238 |

**Interpretation.** The full-draw 4K BGRA baseline here is 9.392 ms, compared with 5.112 ms in the first report and 6.960 ms in its randomized repeat. The large shifts between batches make a single speedup an unreliable prediction. The [separate timestamp experiment](../metal/README.md) compares both paths on the same decoded frame and also reports an unpaced slowdown. No end-to-end export or display-rate change is inferred.

All 3,120 frame hashes matched in a separate check of both formats, both sizes and both camera settings. This covers visible BGRA bytes or both NV12 planes, omitting row padding. The [isolated 1080p camera draw](draw.jsonl) retained the same 478×478 scissor. The median of 63 paired batches across three invocations changed from 0.581 to 0.208 ms per draw. All 63 pairs were faster.

## GitHub-hosted Apple silicon

The [macOS 26.7.3 arm64 job](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49589957255/job/152704311824) used an Apple Paravirtual device. It rebuilt both sources, passed the seven focused tests and the 1,024 randomized pixel cases, and matched all 3,120 frame hashes. The covered renderer source hashes match the local builds. [Hosted measurements](hosted-apple.jsonl) can be checked with `python3 check.py hosted-apple.jsonl --check`.

| Surface, output | Mean render time, ms | Change | Faster pairs | p95, ms |
| --- | ---: | ---: | ---: | ---: |
| BGRA 1664×1080 | 11.212 → 10.216 | −8.9% | 6/6 | 19.807 → 17.569 |
| BGRA 3328×2160 | 19.880 → 18.345 | −7.7% | 10/12 | 44.599 → 43.729 |
| BGRA 3328×2160, camera hidden | 16.374 → 17.685 | +8.0% | 2/6 | 38.999 → 38.721 |
| NV12 1664×1080 | 5.440 → 4.692 | −13.8% | 6/6 | 11.772 → 10.887 |
| NV12 3328×2160 | 11.440 → 10.499 | −8.2% | 5/6 | 43.775 → 38.554 |

The camera-off 4K control moved 8.0% in the slower direction. This is another reason to report the distribution and controls with the median.

## Separating the alignment change

I also rebuilt the pre-alignment revision and ran [12 groups of three](triples.jsonl), with every possible process order used twice. The three programs use the same source for the benchmark driver. The display reported asleep at the start and end of all 36 invocations. The GPU state is a machine-wide average of active performance-state indices during the process.

| Renderer | Median run mean | Range of means | Median p95 | Median state index |
| --- | ---: | ---: | ---: | ---: |
| Full draw, `6dda0f6e` | 9.574 ms | 8.587–9.682 | 19.811 ms | 3.94 |
| Original bounds, [`243463d6`](render-original-build.txt) | 6.845 ms | 4.242–8.412 | 18.306 ms | 4.27 |
| Revised bounds, `94e11320` | 6.307 ms | 4.267–8.159 | 18.307 ms | 4.58 |

Both clipped variants were faster than the full draw in all 12 groups. The two clipped variants split 6–6 against each other. This supports treating alignment as a **pixel correctness fix**. It does not establish that alignment resolved the earlier slowdown.

The first attempt at the three-way comparison was discarded after a checksum audit showed Cargo had reused a binary when switching revisions via an archive with older timestamps. I wrote the intended sources afresh, forced a rebuild and verified [three distinct executable hashes](binaries.txt) before the 12 groups above.

## Identical-executable control

To measure how much variation the stress loop can show on its own, I ran a separate [16-pair control](identical.jsonl) with the **same file and arguments for both labels**. The [driver](identical.py) verifies the SHA-256 of the executable before each process. Labels X and Y are assigned independently of the rendering code and each goes first eight times.

- Median per-run means were 4.370 ms for X and 4.296 ms for Y. Y was faster in 9/16 pairs.
- The median absolute within-pair percentage difference was 2.67%. Individual changes ranged from −47.6% to +74.1%. In pair 4, the same executable returned 4.309 and 7.500 ms with active GPU state indices 5.93 and 4.05.
- Lower state tracked longer times (Pearson r = −0.994 across 32 processes). State was observed on the whole machine throughout each process. No clock was pinned.

This reproduces variation larger than 52% **in an individual pair**. It does not reproduce the original seven-pair median gap or prove what caused it. The results support retaining both the initial measurement and the controlled comparisons.

## Reproduction

Run `python3 check.py measurements.jsonl --check`, `python3 controls.py` and `python3 identical.py identical.jsonl` from this directory. To rebuild the executables, use the [standalone workflow](https://github.com/dheeraj-juvvadi/Cap/blob/9354604646ca1c78da8fab864747ef230b21e819/.github/workflows/perf-lab.yml) in a disposable checkout. It restores the base renderer, builds the example, restores the final renderer, builds it again and then runs the same paired script. For the isolated draw, follow the [original draw instructions](https://github.com/dheeraj-juvvadi/Cap/tree/7db146356e6d5049285a3e39f1dec3bbfad69bb3/scripts/perf-lab/render) on the updated revision.


For the three-way comparison, build the same example a third time from `243463d6cc2f` in a separate build directory. Put the three executables in one folder as `surface-before`, `surface-original` and `surface-after`. Confirm that the file hashes are distinct. For the identical-executable control, supply only the `surface-after` binary. Run both commands from a Cap checkout with native libraries installed. Use new output file names.

```sh
python3 /path/to/final/triples.py /path/to/bins /path/to/reference-recording.cap triples.jsonl
python3 /path/to/final/identical.py /path/to/bins/surface-after /path/to/reference-recording.cap identical.jsonl
```
