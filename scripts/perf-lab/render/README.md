# Cap compositor benchmarks

These measurements compare [the base](https://github.com/CapSoftware/Cap/tree/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85) with the same source plus three rendering files changed in [the tested build](https://github.com/dheeraj-juvvadi/Cap/tree/dfed72a894aa484a55d6c7d74fb9836955b84b35/crates/rendering/src). The [manifest](manifest.json) records source, benchmark and data hashes. The optimized development build uses Rust 1.88.0, opt-level 2, no incremental compilation and no debug symbols.

Unless marked as hosted, tables use an Apple M1 Pro with 16 GiB, macOS 27.2.1 and Metal. The [reference recording](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e/reference-recording.cap) has two clips totaling 30.82 s, a screen, a camera, system audio and a microphone. Preserving its aspect ratio gives 1664×1080 and 3328×2160 on the Full and 4K bases. Each arrow compares before and after. Percentages use the ratio of the two medians. A faster pair means the candidate took less time within that pair.

## Real-time editor playback

[Cap’s editor playback example](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/crates/editor/examples/editor-playback-benchmark.rs) drives the playback clock, decoder, audio pipeline, renderer and native BGRA callback with a headless audio sink. It omits the visible GPUI window. Each variant runs six times per resolution, alternating process order at 60 fps for 360 requested frames. The steady render metric excludes the first frame. Effective FPS includes prefetch startup. The table shows medians of per-run metrics, plus aggregate drop and skip counts. [Raw measurements](runs/editor.jsonl)

| Quality | Steady mean ms | Change | Faster pairs | Steady p95 ms | Callback gap p95 ms | CPU s | FPS | Dropped | Skipped |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full | 6.680 → 6.035 | -9.7% | 6/6 | 13.025 → 13.105 | 23.540 → 23.835 | 1.460 → 1.385 | 59.0 → 59.1 | 2 → 0 | 0 → 0 |
| Half | 5.130 → 5.065 | -1.3% | 4/6 | 8.765 → 8.665 | 24.050 → 23.715 | 1.445 → 1.455 | 59.0 → 59.0 | 1 → 4 | 5 → 2 |

Across 8,640 frame submissions, neither build reported send failures. The renderer can drop a submitted frame, while the playback clock can skip a timeline frame before submission. The only reported reason for a skip was the playback clock running past its scheduled frame time. The individual runs include the initial prefetch, first rendered frame and clock-start measurements. Full CPU time was lower in just one of the six pairs despite its lower median, so these data do not establish a CPU saving.

## Standard MP4 export

Cap’s [stock export example](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/crates/export/examples/export-turbo-benchmark.rs) runs both clips through project preparation, decode, export-quality rendering, audio, H.264 encoding and MP4 finalization. There were six fresh-process pairs per resolution. Both variant order and resolution order reverse each round. Each export uses a fresh project copy, Standard mode, Maximum quality, 60 fps, zero-copy VideoToolbox input and the built-in render-loop counters. [Raw measurements](runs/mp4.jsonl)

| Output | Elapsed s | Change | Faster pairs | Export fps | CPU s | Peak RSS MiB | Render loop ms | Encoder send wait ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1664×1080 | 8.810 → 8.832 | +0.3% | 1/6 | 209.99 → 209.45 | 19.595 → 19.658 | 568.9 → 567.0 | 5257.5 → 5515.5 | 3766.5 → 3703.5 |
| 3328×2160 | 29.480 → 29.433 | -0.2% | 6/6 | 62.75 → 62.86 | 21.494 → 21.384 | 549.1 → 547.8 | 6549.0 → 6457.5 | 22263.0 → 22260.5 |

Both end-to-end medians changed by less than 0.3%. The 4K export spends about 22 s waiting to send frames to the encoder. The cumulative render-loop counter rose 4.9% at the Full base and fell 1.4% at the 4K base. It includes time while decode is scheduled alongside rendering. The counters overlap and cannot be summed. The stock exporter reported 1,850 frames for every file. FFprobe confirmed 1,850 H.264 frames at 60 fps and 48 kHz stereo AAC, with consistent stream durations. The renderer loop counts 1,849 frame sends before the final flush. FFmpeg issued the same two DTS discontinuity warnings on each of the 24 exports.

Whole-file MP4 hashes differed across runs. In the first retained pair at each size, only the first H.264 packet differed. After excluding supplemental enhancement information (SEI) from H.264, every packet payload and timestamp matched in both pairs. All AAC packets matched without filtering. FFmpeg decoded both retained pairs with matching frame timestamps, 3,700 matching video frame hashes and matching audio frame hashes throughout. The comparison runs separately from export timing. See [packet checks](runs/mp4-packets.jsonl) and [the comparison script](compare-mp4.py).

### Hosted MP4 cross-check

A separate [GitHub Actions run](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49493994829/job/152367299636) repeated four pairs per size on macOS 15 arm64 with an Apple Paravirtual device. All 16 runs reported hardware encoding and zero-copy input. Each file had the same video and audio stream metadata as on the physical Mac. [Hosted export samples](runs/hosted-mp4.jsonl)

| Output | Elapsed s | Change | Faster pairs | Elapsed range s | CPU s | CPU change | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1664×1080 | 24.595 → 24.910 | +1.3% | 2/4 | 20.74–28.03 | 43.547 → 45.904 | +5.4% | 487.3 → 484.6 |
| 3328×2160 | 34.324 → 34.270 | -0.2% | 2/4 | 33.31–35.24 | 46.741 → 48.427 | +3.6% | 491.6 → 485.9 |

Both time and CPU split two pairs each way at each size. CPU medians rose by 5.4% and 3.6%. These trials show no consistent improvement in full export time. The range column covers all eight exports at each size. The hosted job checked file and stream metadata. The separate decoded comparison above covers only the physical Mac.

## Native BGRA and NV12 rendering

The official recording is sampled at 60 fps and rendered as quickly as possible through FrameRenderer in fresh alternating processes. Each run warms up for 30 frames and times the next 360 frames. Each reported value is the median of seven runs. The timer runs from the renderer call through the returned IOSurface. This excludes decoding, uniform construction, GPUI presentation, and video encoding. The recorded clip uses its own aspect ratio within 1920×1080 and 3840×2160 bases. Screen enhancement is disabled.

| Surface | Camera | Output | Mean ms | Change | Faster pairs | p50 ms | p95 ms |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| BGRA | On | 1664×1080 | 4.248 → 3.957 | -6.9% | 6/7 | 4.102 → 4.054 | 6.614 → 5.737 |
| NV12 | On | 1664×1080 | 2.295 → 2.060 | -10.2% | 6/7 | 2.035 → 1.760 | 5.650 → 5.227 |
| BGRA | Off | 1664×1080 | 3.418 → 3.384 | -1.0% | 3/7 | 2.823 → 2.864 | 6.553 → 5.626 |
| NV12 | Off | 1664×1080 | 1.584 → 1.522 | -3.9% | 4/7 | 1.330 → 1.289 | 4.996 → 5.056 |
| BGRA | On | 3328×2160 | 5.112 → 7.779 | +52.2% | 1/7 | 3.964 → 6.852 | 20.326 → 17.837 |
| NV12 | On | 3328×2160 | 4.485 → 3.779 | -15.7% | 7/7 | 3.373 → 2.718 | 20.256 → 17.338 |
| BGRA | Off | 3328×2160 | 7.707 → 7.607 | -1.3% | 4/7 | 7.041 → 6.842 | 17.765 → 17.767 |
| NV12 | Off | 3328×2160 | 3.515 → 3.517 | +0.0% | 3/7 | 2.578 → 2.570 | 16.948 → 16.946 |

In separate verification runs all 3,120 per-frame hashes matched. The check covers visible BGRA bytes and both NV12 planes, excluding stride padding.

The hardware Apple Silicon default is [Full](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/src/store.rs#L1081-L1112), [1920×1080 base](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/src/editor_window.rs#L20627-L20637). The sustained 3328×2160 BGRA run is an extra stress test. GPUI requests larger canvas-sized frames [once after pausing](https://github.com/CapSoftware/Cap/blob/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85/apps/desktop-gpui/src/editor_window.rs#L5703-L5733).

The [complete samples](runs/surfaces.jsonl) include the verification runs. The camera-off controls ranged from −3.9% to +0.0%. Each format uses its corresponding editor or export layer pipeline with playback-quality uniforms. The stock MP4 test above uses export quality throughout.

### Repeating the BGRA stress case

The initial oversized BGRA run slowed from 5.112 to 7.779 ms per frame. With the same binaries and the same 360 timed frames, a second trial shuffled the cases and balanced which variant ran first for each case. The [exact order and measurements](runs/bgra-randomized.jsonl) are included. The final column counts render calls longer than one 60 Hz refresh, which does not directly measure dropped frames.

| BGRA output | Camera | Mean ms | Change | Faster pairs | p50 ms | p95 ms | Frames over 16.67 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3328×2160 | On | 6.960 → 7.095 | +1.9% | 4/10 | 5.437 → 5.488 | 20.453 → 19.010 | 22.0 → 22.0 |
| 3328×2160 | Off | 7.210 → 7.339 | +1.8% | 2/6 | 6.556 → 6.252 | 17.872 → 17.827 | 23.0 → 22.5 |
| 1664×1080 | On | 4.247 → 3.929 | -7.5% | 5/6 | 4.081 → 4.036 | 6.732 → 5.577 | 0.0 → 0.0 |
| 1080×702 | On | 3.011 → 2.860 | -5.0% | 4/6 | 2.776 → 2.762 | 4.741 → 4.080 | 0.0 → 0.0 |

The oversized mean was 1.9% slower in the repeat, comparable to the 1.8% shift in its camera-off control. Its p95 fell in all ten pairs. The size of the first slowdown did not recur and its cause remains unresolved. There is no evidence here of a reliable improvement in sustained oversized BGRA throughput.

## Cap’s playback-pipeline-benchmark

Seven alternating fresh-process pairs, 360 frames at 60 fps. Cap reports the base resolution and includes RGBA readback. The final column combines the measured decoder and renderer durations.

| Base | Render p50 ms | Change | Faster pairs | Render p95 ms | Decode + render p50 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full (1920x1080) | 4.270 → 4.420 | +3.5% | 2/7 | 8.140 → 7.990 | 4.420 → 4.580 |
| Half (1248x702) | 2.890 → 2.860 | -1.0% | 3/7 | 5.480 → 5.510 | 3.030 → 2.990 |
| Quarter (480x270) | 1.490 → 1.460 | -2.0% | 5/7 | 4.040 → 3.990 | 1.600 → 1.560 |

## Isolated camera composite

Both variants use the same texture, bind group, production shader and device. Each of three complete runs alternates 21 paired batches of eight draws after four warmup pairs. All 63 pairs are pooled. Timing covers command encoding, clearing and storing the attachment, submission, and waiting for GPU completion. Pixel readback and comparison occur outside the timed loop.

| Case | Target | Pipeline | Scissor area | Median ms | Change | Faster pairs |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| camera | 1920×1080 | full | 11.02% | 0.486 → 0.172 | -64.6% | 62/63 |
| full-control | 1920×1080 | plain | 100.00% | 0.497 → 0.492 | -1.0% | 36/63 |
| motion-control | 1920×1080 | full | 100.00% | 1.441 → 1.442 | +0.1% | 33/63 |
| camera | 3840×2160 | plain | 10.97% | 1.123 → 0.340 | -69.8% | 63/63 |
| full-control | 3840×2160 | plain | 100.00% | 1.929 → 1.944 | +0.8% | 28/63 |
| motion-control | 3840×2160 | full | 100.00% | 5.374 → 5.378 | +0.1% | 26/63 |

Every output byte matched in all six cases, covering 373,248,000 RGBA bytes. Full-frame and motion-blurred draws are controls. Changes there measure run-to-run variation and the cost of deciding to keep the full draw.

[Stock readback measurements](runs/playback.jsonl) · [Draw batches](runs/draw.jsonl)

## Hosted surface and draw cross-check

On the [hosted Mac](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49489179825/job/152351304747), the 1664×1080 camera cases fell from 10.422 to 9.712 ms for BGRA (7/7 faster) and 5.228 to 4.403 ms for NV12 (6/7). The screen-only controls moved −4.5% and −3.0%, respectively. All 1,560 hosted frame hashes matched both across revisions and against the corresponding physical Mac frames. See the [surface samples](runs/hosted-surfaces.jsonl).

The single hosted [draw series](runs/hosted-draw.jsonl) had 21 pairs. The camera draw fell from 1.662 to 1.503 ms at 1080p and 2.369 to 1.418 ms at 4K. Full-frame and motion-blur controls varied from −3.2% to +16.1%, so the small differences on this virtual adapter warrant caution.

## Reproduce the measurements

Run `python3 check.py` in this evidence directory to check the SHA-256 manifest and recalculate the summaries. No build or network access is needed. The run files contain the original numeric data and frame hashes. The three hosted files are byte-for-byte copies of the JSONL files in the workflow artifacts, with the job IDs and archive hashes in the manifest. Host paths and local diagnostic counters are omitted. Each file is in process order. The playback file contains all three reported resolutions from each process.

For a fresh run use a Metal-capable Mac, Rust 1.88.0, Cap’s native dependencies, and FFmpeg with `ffprobe` and the `filter_units` bitstream filter. Start with a disposable copy of Cap at [the baseline](https://github.com/CapSoftware/Cap/tree/6dda0f6e37ef664094d0d79c7ed156a3d9dabd85) and run the usual `node scripts/setup.js`. Point `EVIDENCE` to this directory. The commands below fetch the [native surface and draw drivers](https://github.com/dheeraj-juvvadi/Cap/tree/dfed72a894aa484a55d6c7d74fb9836955b84b35/scripts/perf-lab) and [MP4 runner](https://github.com/dheeraj-juvvadi/Cap/blob/f12596da49e414006111813774976f3c09a265b0/scripts/perf-lab/render-export.sh) from their tested revisions.

```sh
set -eu
: "${EVIDENCE:?Set EVIDENCE to the absolute path of this evidence directory}"
git clone https://github.com/CapSoftware/cap-performance-fixtures.git performance-fixtures
git -C performance-fixtures checkout 75c8ed2ed92da26685c3b3590644b54c2460e55e
mkdir -p scripts/perf-lab
export CARGO_PROFILE_DEV_OPT_LEVEL=2 CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
export RUNNER_TEMP="$PWD/target/measurements"
export DYLD_LIBRARY_PATH="$PWD/target/native-deps/lib"
mkdir -p "$RUNNER_TEMP/render-bins"
python3 - "$EVIDENCE/manifest.json" <<'PY'
from pathlib import Path
import hashlib, json, sys, urllib.request
spec = json.loads(Path(sys.argv[1]).read_text())
for name, record in spec["drivers"].items():
    dest = Path("scripts/perf-lab") / name
    url = f"https://raw.githubusercontent.com/dheeraj-juvvadi/Cap/{record['ref']}/{dest}"
    data = urllib.request.urlopen(url).read()
    assert hashlib.sha256(data).hexdigest() == record["sha256"]
    dest.write_bytes(data)
PY
build_variant() {
    bash scripts/perf-lab/render.sh "$1"
    bash scripts/perf-lab/render-export.sh "$1"
    cargo build --locked -j 3 -p cap-editor --example playback-pipeline-benchmark --example editor-playback-benchmark
    cp target/debug/examples/editor-playback-benchmark "$RUNNER_TEMP/render-bins/editor-playback-benchmark-$1"
    cp target/debug/examples/playback-pipeline-benchmark "$RUNNER_TEMP/render-bins/playback-pipeline-benchmark-$1"
}
bash scripts/perf-lab/render.sh check
build_variant before
git fetch https://github.com/dheeraj-juvvadi/Cap.git dfed72a894aa484a55d6c7d74fb9836955b84b35
git restore --source=FETCH_HEAD -- crates/rendering/src/composite_frame.rs crates/rendering/src/lib.rs crates/rendering/src/overlay_layers/native_tests.rs
build_variant after
bash scripts/perf-lab/render-draw.sh build
for run in 1 2 3; do
    bash scripts/perf-lab/render-draw.sh run "$RUNNER_TEMP/draw-$run"
done
bash scripts/perf-lab/render.sh compare "$RUNNER_TEMP/full"
CAP_RENDER_WIDTH=3840 CAP_RENDER_HEIGHT=2160 bash scripts/perf-lab/render.sh compare "$RUNNER_TEMP/4k"
python3 "$EVIDENCE/replay.py" playback --bins "$RUNNER_TEMP/render-bins" --out "$RUNNER_TEMP/playback"
python3 "$EVIDENCE/replay.py" bgra-randomized --bins "$RUNNER_TEMP/render-bins" --out "$RUNNER_TEMP/repeat"
CAP_EXPORT_KEEP="$RUNNER_TEMP/retained" CAP_EXPORT_PAIRS=6 CAP_EXPORT_BASES=1920x1080,3840x2160 bash scripts/perf-lab/render-export.sh compare "$RUNNER_TEMP/mp4"
python3 "$EVIDENCE/compare-mp4.py" "$RUNNER_TEMP/retained"
python3 "$EVIDENCE/editor.py" --bins "$RUNNER_TEMP/render-bins" --out "$RUNNER_TEMP/editor"
```

The two hosted workflows also show the setup in a clean environment. The [surface suite](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49489179825) covers the rendering tests on Linux, Windows and macOS, plus the Full-size native timings on hosted macOS. The [MP4 workflow](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49493994829) uses four pairs per size on hosted macOS. An adapter, hardware encoder or power policy can differ between machines. Compare results within a single host and configuration.
