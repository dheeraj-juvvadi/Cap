# Verified reuse of playback audio on a Studio MP4 save

[Base 832785b](https://github.com/CapSoftware/Cap/commit/832785bb50aacede2b9091b0d77a5de41932ba1e) → [patch 85c90c1](https://github.com/dheeraj-juvvadi/Cap/commit/85c90c1a9aba7e9e675e60434e77ad4f9a99dcfd). These are end-to-end exports to new MP4 files from an open editor, plus explicit controls. All timings compare the same project on the same host. A warm-up pair per workload is excluded from time and memory summaries. Every other trial is included.

## Physical Apple M1 Pro

16 GB, macOS 27.2.1, Rust 1.100.0, GPUI desktop Cargo workspace with the release profile, thin LTO and one codegen unit. Both binaries enable the editor and exporter test hooks.

[Raw samples](bench/runs/mac/raw.jsonl) · [Output comparisons](bench/runs/mac/checks.jsonl) · [Input fingerprints and environment](bench/runs/mac/metadata.json)

| Project | Pairs | Wall s | Change | Faster | CPU s | First progress ms | Open to save s | Peak MiB | Reused |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Two original takes | 10 | 4.484 → 4.418 | −1.5% | 7/10 | 17.641 → 17.703 | 94 → 93 | 4.687 → 4.614 | 609 → 606 | 0 |
| AAC, 10 of 20 s | 4 | 0.884 → 0.886 | +0.2% | 1/4 | 0.564 → 0.574 | 27 → 29 | 1.054 → 1.058 | 92 → 93 | 0 |
| AAC, all 20 s | 4 | 1.625 → 1.630 | +0.3% | 0/4 | 1.081 → 1.083 | 28 → 32 | 1.797 → 1.792 | 93 → 94 | 0 |
| AAC, first 10 s | 6 | 1.352 → 0.913 | −32.5% | 6/6 | 1.389 → 0.612 | 35 → 57 | 1.911 → 1.491 | 749 → 749 | 2 |
| AAC, late 10 s | 6 | 1.531 → 0.913 | −40.3% | 6/6 | 1.363 → 0.598 | 35 → 57 | 2.099 → 1.491 | 749 → 751 | 2 |
| Opus, first 10 s | 4 | 2.453 → 0.904 | −63.1% | 4/4 | 2.998 → 0.584 | 27 → 41 | 4.108 → 2.573 | 745 → 747 | 2 |
| Opus, late 10 s | 6 | 3.148 → 0.902 | −71.4% | 6/6 | 2.942 → 0.542 | 27 → 42 | 4.805 → 2.548 | 747 → 747 | 2 |
| AAC, immediate | 4 | 1.354 → 1.351 | −0.2% | 1/4 | 2.043 → 2.019 | 32 → 34 | 1.528 → 1.517 | 746 → 745 | 0 |
| AAC, overwrite | 2 | 1.530 → 1.431 | −6.5% | 2/2 | 1.552 → 1.475 | 649 → 560 | 2.108 → 2.010 | 1,278 → 1,404 | 0 |
| AAC, Turbo | 4 | 0.761 → 0.348 | −54.2% | 4/4 | 2.443 → 1.744 | 33 → 58 | 1.321 → 0.949 | 918 → 917 | 2 |
| AAC, no hint | 2 | 1.341 → 1.372 | +2.3% | 0/2 | 1.361 → 1.394 | 30 → 35 | 1.892 → 1.957 | 747 → 749 | 0 |

63/63 pairs matched decoded video and stream timing. 63/63 matched decoded floating-point audio exactly. Counts include warm-ups.

<details><summary>Startup and setup costs</summary>

| Project | First preview ms | Audio ready ms | Export setup ms | Total CPU s | Paired wall difference ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Two original takes | 211 → 199 | 211 → 199 | 5 → 5 | 17.856 → 17.921 | -125.0 |
| AAC, 10 of 20 s | 171 → 169 | 171 → 169 | 3 → 3 | 0.670 → 0.683 | +3.7 |
| AAC, all 20 s | 169 → 162 | 169 → 162 | 3 → 3 | 1.189 → 1.190 | +4.5 |
| AAC, first 10 s | 179 → 175 | 557 → 578 | 6 → 28 | 2.431 → 1.678 | -439.5 |
| AAC, late 10 s | 180 → 176 | 568 → 577 | 6 → 28 | 2.429 → 1.653 | -612.2 |
| Opus, first 10 s | 164 → 176 | 1,647 → 1,666 | 4 → 17 | 5.669 → 3.241 | -1549.1 |
| Opus, late 10 s | 167 → 175 | 1,651 → 1,648 | 4 → 17 | 5.616 → 3.187 | -2242.4 |
| AAC, immediate | 173 → 161 | 173 → 161 | 7 → 8 | 2.446 → 2.392 | +2.6 |
| AAC, overwrite | 199 → 178 | 579 → 580 | 619 → 534 | 2.599 → 2.535 | -99.4 |
| AAC, Turbo | 185 → 175 | 563 → 601 | 6 → 29 | 3.519 → 2.828 | -391.9 |
| AAC, no hint | 172 → 178 | 551 → 585 | 6 → 7 | 2.386 → 2.455 | +31.1 |

</details>

## How to read the numbers

Wall is elapsed time from the exporter builder through the completed file write. CPU is process user plus system time over that same interval. First progress is the first progress callback. Open to save also includes opening and probing the recording, creating the editor, rendering a preview and, except for immediate export, waiting for completed audio. Peak is the process RSS high-water mark, including the editor's existing audio. Reused counts selected tracks in the patched process. The baseline selected none. Every duration and peak shown is a per-side median. Faster counts individual pairs with lower export time. The paired wall difference is the median of the within-pair changes.

- Each side runs in a fresh process and a disposable copy of the project. Start order alternates. Export uses a real EditorInstance with preloaded recording metadata, a headless audio sink and the production preview, mixer, encoder and MP4 writer. The driver requests RGBA preview frames. It does not time window presentation, a file picker, clipboard work or upload.
- The [public Cap fixture](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e) supplies recorded screen motion, microphone and stereo system sound. Two original takes uses its existing edit and camera. Other cases use a repeating 15 s screen excerpt at 720p30 with repeated recorded sound. AAC inputs are written through Cap's FragmentedAudioFile and remux_file. Opus inputs loop the original compressed packets. Both paths use 48 kHz audio.
- Long sources last 20 minutes. The first cut is 0–10 s, the late one is 1189–1199 s. Export settings are Social at 720p30. The short cases use a 20 s source. Immediate starts at the first preview, so audio ready in that row means dispatch time. Overwrite uses an existing output. No hint omits editor audio on both builds. Turbo uses two chunks with strict mode enabled.
- Creating inputs, decoding each completed MP4 to frame hashes and cleaning up are outside the timers. Each comparison checks actual frame counts, audio lengths and timestamps. Encoder output sizes may vary. The counters do not measure a desktop window or a production recording session.
- Verification reads the compressed source twice on hits, and collects a digest while the editor is loading. First progress can take longer. Short, cold or video-bound saves may not improve. The active export keeps selected PCM alive until audio processing is done. [Earlier short-project investigation](diagnosis/README.md).

## Additional fallback trials

The first two overwrites had different RSS high-water marks, and neither side used editor audio for the export. I measured a second series with eight pairs per control to check the spread. Both sets are retained separately. The omitted-hint control still opens the editor on both sides. It isolates the cost of making verification available even if export does not use it.

[Samples](bench/runs/mac-controls/raw.jsonl) · [Comparisons](bench/runs/mac-controls/checks.jsonl)

| Project | Pairs | Wall s | Change | Faster | CPU s | First progress ms | Open to save s | Peak MiB | Reused |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| AAC, overwrite | 8 | 1.453 → 1.443 | −0.6% | 6/8 | 1.506 → 1.495 | 580 → 568 | 2.012 → 2.021 | 1,405 → 1,405 | 0 |
| AAC, no hint | 8 | 1.364 → 1.366 | +0.1% | 4/8 | 1.374 → 1.381 | 30 → 34 | 1.932 → 1.950 | 750 → 749 | 0 |

18/18 pairs matched decoded video and stream timing. 18/18 matched decoded floating-point audio exactly. Counts include warm-ups.

Repeat with the same compare.py arguments and a new output directory, selecting `--cases aac-replace:8 aac-missing:8`.


## GitHub-hosted comparisons

### Ubuntu 24.04

[Runner job](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49524214793/job/152471423615) · [Raw samples](bench/runs/linux/raw.jsonl) · [Comparisons](bench/runs/linux/checks.jsonl) · [Environment](bench/runs/linux/metadata.json)

Linux x86_64, 4 logical processors. Root workspace, Rust 1.88.0, optimized development build at level 2 with debug information off. These figures are comparable within each host. They use a different build profile from the Mac release measurements.

| Project | Pairs | Wall s | Change | Faster | CPU s | First progress ms | Open to save s | Peak MiB | Reused |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| AAC, first 10 s | 4 | 3.818 → 3.431 | −10.1% | 4/4 | 12.339 → 11.650 | 120 → 122 | 4.455 → 4.062 | 1,137 → 1,137 | 2 |
| AAC, late 10 s | 4 | 3.724 → 3.423 | −8.1% | 4/4 | 12.521 → 11.571 | 149 → 148 | 4.369 → 4.079 | 1,195 → 1,192 | 2 |
| Two original takes | 4 | 40.670 → 40.835 | +0.4% | 2/4 | 142.333 → 143.147 | 535 → 535 | 41.090 → 41.257 | 1,557 → 1,559 | 0 |
| AAC, 10 of 20 s | 2 | 3.424 → 3.415 | −0.3% | 1/2 | 11.724 → 11.749 | 123 → 124 | 3.645 → 3.632 | 482 → 482 | 0 |
| AAC, all 20 s | 2 | 6.693 → 6.686 | −0.1% | 2/2 | 23.146 → 23.077 | 124 → 130 | 6.913 → 6.899 | 487 → 485 | 0 |
| Opus, first 10 s | 2 | 5.256 → 3.402 | −35.3% | 2/2 | 14.988 → 11.515 | 120 → 121 | 7.403 → 5.542 | 1,138 → 1,139 | 2 |
| Opus, late 10 s | 2 | 6.509 → 3.488 | −46.4% | 2/2 | 15.462 → 11.790 | 147 → 149 | 8.707 → 5.671 | 1,198 → 1,194 | 2 |
| AAC, immediate | 2 | 4.015 → 4.046 | +0.8% | 0/2 | 13.400 → 13.477 | 174 → 191 | 4.357 → 4.375 | 1,143 → 1,140 | 0 |

30/30 pairs matched decoded video and stream timing. 30/30 matched decoded floating-point audio exactly. Counts include warm-ups.

<details><summary>Startup and setup costs</summary>

| Project | First preview ms | Audio ready ms | Export setup ms | Total CPU s | Paired wall difference ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| AAC, first 10 s | 325 → 317 | 637 → 627 | 39 → 39 | 14.194 → 13.500 | -386.9 |
| AAC, late 10 s | 399 → 393 | 650 → 649 | 39 → 40 | 14.490 → 13.529 | -279.9 |
| Two original takes | 414 → 431 | 414 → 431 | 161 → 178 | 143.525 → 144.328 | -14.9 |
| AAC, 10 of 20 s | 220 → 217 | 220 → 217 | 40 → 41 | 12.294 → 12.305 | -9.7 |
| AAC, all 20 s | 220 → 213 | 220 → 213 | 40 → 45 | 23.709 → 23.631 | -6.7 |
| Opus, first 10 s | 302 → 309 | 2,148 → 2,141 | 38 → 38 | 19.527 → 16.072 | -1853.8 |
| Opus, late 10 s | 402 → 389 | 2,198 → 2,183 | 37 → 38 | 20.227 → 16.533 | -3021.5 |
| AAC, immediate | 342 → 328 | 342 → 329 | 61 → 57 | 14.675 → 14.702 | +31.1 |

</details>

## Correctness

57 paired cases, 114 executions. 80 exports completed and 34 were rejected or cancelled as expected. All 39 pairs producing two files matched on decoded frames, PCM and timestamps. See [AAC checks](correctness/runs/aac/checks.jsonl) and [Opus checks](correctness/runs/opus/checks.jsonl). Each pair uses the same patched executable with and without the editor hint. The valid edit made during an export intentionally completes in the ordinary arm and is rejected during the accelerated arm's second source check. This accounts for the odd count of successful files per codec.

The matrix includes mutation without size or timestamp drift, replacement, deletion, an unused damaged tail, partial or failed loading, track swaps, Studio Sound, edits with offsets, cancellation, a competing destination, Turbo retry and managed handoffs. [Threshold checks](threshold.jsonl) use every combination of a 29 s or 31 s microphone and system track. Each side of the boundary independently chose the expected path and all four pairs matched.

[158 decoder comparisons](parity/README.md) separately test input handling. These check the reader implementation shared with the final patch, including short synthetic inputs that are deliberately exercised directly. FFmpeg can accept damaged media on both paths. The test compares the results of both decoders, without assuming every malformed file is rejected.

## Reproduce

1. Use a disposable, clean checkout at [85c90c1](https://github.com/dheeraj-juvvadi/Cap/commit/85c90c1a9aba7e9e675e60434e77ad4f9a99dcfd) on Apple Silicon. Have the project’s native dependencies and pinned GPUI checkout ready, plus Rust 1.88.0 for the root workspace, stable Rust 1.100.0 for the desktop workspace, Python 3.10 or newer, ffmpeg and ffprobe with libx264.
2. Set FIXTURES to the absolute path of the pinned public fixture checkout and EVIDENCE to this folder. From the Cap checkout run `bash "$EVIDENCE/reproduce.sh"`. The script switches only the PR paths to the baseline and back inside the disposable checkout. It prints its results directory. For the hosted configuration see the [exact workflow](https://github.com/dheeraj-juvvadi/Cap/blob/2755c49e31be2a1a8a62397ecfcc7acc11a3d6a1/.github/workflows/perf-lab.yml) and [runner scripts](https://github.com/dheeraj-juvvadi/Cap/tree/2755c49e31be2a1a8a62397ecfcc7acc11a3d6a1/scripts/perf-lab).
3. To verify the published data offline run `python3 verify.py` in this directory. This recomputes the medians and pair counts, checks source fingerprints, validates the expected per-track decisions, confirms that the baseline driver differs only in the editor hint and counter, and audits the stored output digests. Rerunning the actual exports is required to regenerate output hashes.
