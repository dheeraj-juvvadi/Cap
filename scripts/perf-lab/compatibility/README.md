# Studio MP4 compatibility check

I tested a combined source tree against [Cap main at ab926cd3f](https://github.com/CapSoftware/Cap/commit/ab926cd3fcdbfd83e6f52e276f8e8ff03cf9153c). This check covers output and source selection. It makes no claim about combined speed or memory use.

[Replacing an MP4](https://github.com/CapSoftware/Cap/pull/5523), [mixing timeline music](https://github.com/CapSoftware/Cap/pull/5530) and [reusing verified editor audio](https://github.com/CapSoftware/Cap/pull/5565) produced the same Git tree in all six merge orders. For the runtime check I also included [the keyframe index](https://github.com/CapSoftware/Cap/pull/5503), [bounded compositing](https://github.com/CapSoftware/Cap/pull/5515) and [the camera preview pool](https://github.com/CapSoftware/Cap/pull/5528). The [merge script](driver/merge.py) pins every head. [Tree hashes](merges.txt) include each pair and the six-PR tree.

## What ran

Apple M1 Pro, 16 GB, macOS 27.2.1, Rust 1.88.0, FFmpeg CLI 9.0.2. Root Cargo workspace, unoptimized dev profile, test hooks, debug info and incremental compilation off. The driver loads the editor core with headless audio, renders a preview and waits for both tracks. It runs the standard 720p30 Social MP4 exporter. It does not open the desktop window or exercise the camera UI. See the [separate camera-window tests](../review/camera/README.md).

Each case used a fresh copy of a loop of segment 0 from the [public fixture](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e). Both source tracks used the same codec, either finalized AAC from Cap’s writer or Ogg Opus. The microphone was mono and system audio stereo at 48 kHz. I used the last ten seconds before a one-second tail. Music cases used a bundled MP3 with a half-second trim, fades and −18 dB gain. Replacements started with an existing MP4. [Input details](inputs.json)

| Case, once per source codec | Streaming on main | Streaming combined | Tracks reused combined |
| --- | --- | --- | --- |
| 60 s, new file | Yes | Yes | 2 |
| 60 s, replace | No | Yes | 2 |
| 60 s, new file with music | No | Yes | 2 |
| 60 s, replace with music | No | Yes | 2 |
| 20 s, replace with music | No | Yes | 0 |
| 60 s, replace with music, omit editor snapshot | No | Yes | 0 |

## Results and limits

All 12 [ordinary pairs](results.json) had matching decoded video and timestamps, 300 video frames and 480,000 stereo sample frames. Only the requested file remained in each output directory. The short and missing-snapshot controls used ordinary streaming. The latter still opened the editor but omitted the call to `with_editor_audio`.

Decoded AAC differed in all 12 pairs across binaries. The largest absolute difference in the floating-point decode was 0.0016654, rounded up, on the short Opus control. For both source codecs, the combined executable produced identical decoded audio for the 60-second music overwrite with and without reuse.

I then repeated the 12 pairs with the same trace points added to both builds. All 960,000 interleaved mixer samples per export matched byte for byte. The input bytes, sample counts and timestamps of all 469 frames sent to the encoder also matched in each pair. Decoded AAC still differed. This localizes the observed difference downstream of the measured inputs. Its cause remains open. [Trace hashes and decoded differences](trace-results.json)

I also replayed the packaged procedure from fresh source archives. All 12 video comparisons and all 12 encoder input comparisons passed again. Decoded AAC still differed in every cross-build pair.

The combined tree passed 338 editor and 102 export library tests, with ten ignored. All six MP4 output-path tests passed, including the normally ignored cases. Seven focused Metal and geometry tests passed. Nine AVAssetReader tests passed, then the extra corpus test passed with [74 matching index results and six scan fallbacks](keyframes.txt) across 76 test files and four reference tracks. Those separate focused tests complement the export cases. They do not cover the packaged app, Windows or Linux.

## Reproduction

Run `python3 verify.py` in this directory to check the supplied results. It validates the case set, source selection, timing, video and audio input hashes and reports decoded differences. With a local replay directory as its argument it also recomputes frame and input hashes from local files.

For a fresh run on an Apple Silicon Mac, use a full Cap clone with the native dependencies and Cargo configuration from `node scripts/setup.js`. Use Python 3.10 or newer, Git with `merge-tree --write-tree`, Rust 1.88 and FFmpeg with libx264 and ffprobe on PATH. Set `LAB` to the absolute path of this directory. Set `FIXTURE` to the absolute path of the public `reference-recording.cap` bundle at the revision above. From the root of the prepared clone, fetch the PR objects if needed and run the script.

```sh
for pr in 5503 5515 5523 5528 5530 5565; do
  git fetch --no-tags https://github.com/CapSoftware/Cap.git "refs/pull/$pr/head"
done
export FIXTURE
bash "$LAB/reproduce.sh"
```

The script reads the pinned commits and writes archives, binaries, temporary media and logs to a new directory. It leaves the checkout and its branches untouched. Updated PR heads may require fetching the specific commits listed in the merge script. Do not compare timings from these debug or instrumented runs. Compare outputs within a run as the hardware encoders and FFmpeg versions can change the files.

For the editor, exporter and output-path suites, run these from the generated `combined` directory after the script completes.

```sh
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
export DYLD_LIBRARY_PATH="$PWD/target/native-deps/lib:$PWD/target/native-deps/onnxruntime/lib"
cargo test --locked -p cap-editor -p cap-export --lib -- --test-threads=1
cargo test --locked -p cap-export --features test-hooks --test mp4_output_path -- --include-ignored --test-threads=1
cargo test --locked -p cap-video-decode --lib -- avassetreader:: --test-threads=1
cargo test --locked -p cap-rendering --lib -- scissor_tests bounded_composites_match_full_draws scissored_overlays_leave cursor_and_ripple_pixels_follow --test-threads=1
```

The optional corpus test takes a colon-separated list of MP4 and MOV paths in `CAP_KEYFRAME_INDEX_FILES`. The original 76 local test clips included a native Ultra recording and generated H.264/HEVC files. No recordings are included here.
