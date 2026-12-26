# MP4 release checks for Cap #5530

The [runner workflow](../../../.github/workflows/perf-lab.yml) is confined to the benchmark fork. The integration jobs test the exact source at [cdc7eb3d7](https://github.com/CapSoftware/Cap/commit/cdc7eb3d704201fdc3947c1dc282b76a17ed0493) in the root release profile. The desktop jobs build the export driver in the GPUI release workspace for that revision and its [merge base](https://github.com/CapSoftware/Cap/commit/afce31ffd892e5f83ed4af2a5865eee6ad6c20d7). Each job requires a GitHub-hosted runner.

- **Integration** runs all nine MP4 output cases, including the ignored tests for cuts, recording-only audio, music, cancellation, fallback and replacement.
- **Windows desktop** measures two projects with music at 1080p60. The two-take fixture and the long microphone input use the same source revisions and settings as the [December 17 run](https://github.com/dheeraj-juvvadi/Cap/actions/runs/50067866077). The trim requires the exact pinned public-domain speech recording. The runner stops if the digest differs.
- **macOS desktop** compares the two-take fixture with and without music at 540p60 and 1080p60. It checks WAV output as well. If the export logs an AudioToolbox fallback, the comparison fails.

The first MP4 pair warms both builds. Two timed pairs follow in alternating order. On macOS the last pair replaces the previous output to cover the existing-file path. Compare the individual rows for fresh versus replacement behavior. Windows uses new destinations throughout.

Each desktop job uploads JSON Lines reports under `desktop-release-<runner>`. The reports include the two source revisions, elapsed and render times in microseconds, process CPU time in milliseconds, peak working set or resident memory in MiB, and SHA-256 digests of FFmpeg reports for copied AAC packets, decoded floating-point audio and decoded video. Reports include timestamps and frame counts. Every MP4 is checked against the first base export for its project and resolution. A failed or missing job gives no parity evidence.

The benchmark branch can be pushed after Actions access is restored. The optional dispatch input selects `integration`, `desktop` or `all` where manual dispatch is available. The [archived results](https://github.com/dheeraj-juvvadi/Cap/tree/01a92d5441df6b1874a0480ddc5b8908e1ef51e6/scripts/perf-lab/mp4-music-render/desktop-1080p60) identify the exact revision measured by each earlier run.
