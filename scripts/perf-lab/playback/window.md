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
