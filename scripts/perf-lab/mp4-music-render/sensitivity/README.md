# Additional comparisons on other Windows hosts

These two experimental runs used the shipped PR revision as their middle build. The main report uses a different set of three builds. Here `before` is main at `1ffb28ab` and `original` is the published PR at `4644f969`. The table compares only those two. The last executable (`after`) tested lower priority during tail validation or an earlier first read. Neither experiment is part of the PR.

The 8 s and 15 s small-input comparisons used the same 360p input and 27 min 50 s mic as the main study. On the faster Intel hosts, validation took a larger fraction of the short render. These machines finished the export sooner overall with the PR but took longer during rendering. This is a limitation of the result on the original project.

Each change below is the median of per-triplet changes from main. Each linked file contains the original data for all three builds, including the warm-up with index 0. Render and total columns show main / published PR in seconds. All comparisons use 360p15.

| Run and case | CPU | n | Render, s | Paired change | Total, s | Paired change | Peak change |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [priority-cut-a · trim-mp4](priority-cut-a/raw.jsonl) | AMD | 2 | 200.296 / 205.144 | +2.41% | 201.524 / 205.245 | +1.84% | -42.40% |
| [priority-light · single-mp4](priority-light/raw.jsonl) | AMD | 6 | 7.484 / 8.052 | +4.91% | 8.700 / 8.115 | -9.57% | -68.96% |
| [priority-light · small-mp4](priority-light/raw.jsonl) | AMD | 6 | 13.662 / 13.510 | -0.49% | 14.893 / 13.563 | -8.26% | -68.57% |
| [priority-light-2022 · single-mp4](priority-light-2022/raw.jsonl) | Intel | 6 | 2.200 / 2.890 | +31.51% | 3.802 / 2.951 | -22.38% | -70.30% |
| [priority-light-2022 · small-mp4](priority-light-2022/raw.jsonl) | Intel | 6 | 3.697 / 4.223 | +14.55% | 5.299 / 4.282 | -19.06% | -70.12% |
| [priority-short · single-mp4](priority-short/raw.jsonl) | AMD | 6 | 7.026 / 6.981 | -0.04% | 7.952 / 7.028 | -11.20% | -68.94% |
| [priority-short · small-turbo](priority-short/raw.jsonl) | AMD | 6 | 13.713 / 13.886 | +1.22% | 14.671 / 13.935 | -5.14% | -61.21% |
| [prime-light · single-mp4](prime-light/raw.jsonl) | Intel | 6 | 1.728 / 2.217 | +27.84% | 3.058 / 2.272 | -25.12% | -69.21% |
| [prime-light · small-mp4](prime-light/raw.jsonl) | Intel | 6 | 2.863 / 3.217 | +12.68% | 4.183 / 3.272 | -20.84% | -68.91% |
| [prime-light-2022 · single-mp4](prime-light-2022/raw.jsonl) | Intel | 6 | 2.828 / 3.597 | +30.46% | 4.748 / 3.672 | -21.88% | -70.29% |
| [prime-light-2022 · small-mp4](prime-light-2022/raw.jsonl) | Intel | 6 | 4.365 / 4.951 | +12.56% | 6.041 / 5.020 | -17.07% | -70.03% |
| [prime-turbo · small-turbo](prime-turbo/raw.jsonl) | AMD | 6 | 15.389 / 15.383 | +0.01% | 16.430 / 15.434 | -5.84% | -61.56% |
| [prime-turbo-2022 · small-turbo](prime-turbo-2022/raw.jsonl) | AMD | 6 | 15.701 / 16.014 | +1.13% | 16.715 / 16.063 | -4.89% | -62.11% |

Decoded audio, video, timestamps and frame counts matched throughout these 74 additional triplets. The rejected first-read experiment also drew a Clippy suggestion. All timed measurement jobs completed. [Lower priority](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50066464405) · [Earlier first read](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50071153312)
