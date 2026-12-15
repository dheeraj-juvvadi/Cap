# Why two AAC exports can differ despite identical PCM

On a physical Apple M1 Pro running macOS 27.2.1, a single PCM input for each project reproduced both the original and the patched export’s complete AAC packet sequences. This experiment calls [Apple's AudioConverter](https://developer.apple.com/documentation/AudioToolbox/encoding-and-decoding-audio) directly. Cap's mixer, decoder, renderer, MP4 muxer and video encoder are absent during the replay.

## Recorded results

[Full results and ordered packet fingerprints](proof.json) use the first uninstrumented GPUI benchmark pair per project. Independent instrumented exports of each project captured the codec inputs. For each pair the full traces, including sample counts and timestamps, were identical. The two sets of exports are separate because instrumentation can itself change the compressed output.

In one Python 3.15.2 process, the same two callback variants recreated both GPUI packet sequences across all three projects. Each pair of numbers below specifies the number of unused integer arguments accepted by an outer callback during regular encoding and final drain. The arguments passed to Apple's API stay the same.

| Project | Stereo sample frames | Different AAC packets | (0, 0) matches before | (2, 3) matches after |
| --- | ---: | ---: | ---: | ---: |
| Trim with music | 720,000 | 203 | 706 / 706 | 706 / 706 |
| Reference with music | 1,479,280 | 734 | 1,447 / 1,447 | 1,447 / 1,447 |
| Reference without music | 1,479,280 | 682 | 1,447 / 1,447 | 1,447 / 1,447 |
| **All three** | **3,678,560** | **1,619** | **3,600 / 3,600** | **3,600 / 3,600** |

The same 16-variant sweep produced two distinct outputs for the trim and four for each reference case. The specific callback counts can shift between invocations. Compare fingerprints and match counts.

Each match covers a complete, uninterrupted replay. The reference recording includes two clips, microphone and system sound. The music version adds an intro and outro. The trim uses a 15-second excerpt with a longer spoken recording and both music cues. The control contains no music and both GPUI versions already stream its recorded audio. In the separately instrumented control, both exports produced the same compressed output.

## Try it without a recording

In this directory, use Python 3 on a Mac. The demo needs only the standard library and AudioToolbox.

```sh
python3 replay.py
```

The [script](replay.py) generates a deterministic stereo test signal in memory. On this Mac that signal produced two different 143-packet streams. The report prints the input hash, each distinct compressed result and the call variants that produced it. A count above one reproduces sensitivity to the native call context. Machine, OS and Python versions can affect the result. An unchanged output on another machine is a valid observation.

## Compare your own captures

The capture helper saves a trace next to each export, with names such as `trim-mp4-1-before.mp4.codec`. Supply the two MP4 files to extract each AAC payload hash with FFprobe and verify both traces are byte-identical. Neither the exports nor the traces are modified.

```sh
python3 replay.py --before trim-mp4-1-before.mp4 --after trim-mp4-1-after.mp4
```

For separate files, the script accepts a single codec trace and two lists of SHA-256 packet hashes. Provide `--other-trace` to check the second input as well. Each list may be FFprobe CSV or a bare hexadecimal hash per line.

```sh
for side in before after
do
    ffprobe -v error -select_streams a:0 -show_packets \
        -show_entries packet=pts,dts,duration,size,data_hash -show_data_hash sha256 \
        -of csv "$side.mp4" > "$side.packets"
done
python3 replay.py --trace before.codec --other-trace after.codec \
    --before before.packets --after after.packets
```

The packaged fingerprints let you replay a matching trace without FFprobe. Choose `trim`, `official` or `control`.

```sh
python3 replay.py --case trim --trace trim-mp4-1-before.mp4.codec
```

To check all three saved cases in one process with the capture helper’s file names, run the following in this directory.

```sh
python3 -B - <<'PY'
import sys
import replay
for case in ("trim", "official", "control"):
    sys.argv = ["replay.py", "--case", case, "--trace", f"{case}-mp4-1-before.mp4.codec"]
    if replay.main():
        raise SystemExit(f"{case} did not reproduce both fingerprints")
PY
```

With references, exit status 0 requires a complete ordered match for each supplied stream. Without references, it requires at least two distinct streams. A failed match exits 1. Traces contain recorded audio, so keep them private.

## How the check works

- Each trace record has a 32-byte little-endian header (`<qQQQ`) containing PTS, sample frames, plane count and bytes per plane, followed by the active plane bytes. This probe expects contiguous 48 kHz packed stereo signed 16-bit PCM in blocks of 1,024 sample frames. The final block may be short.
- A new AAC-LC converter receives identical PCM, 320 kbps long-term average bitrate and codec quality 96 on every pass. These match the [FFmpeg AudioToolbox encoder settings](https://github.com/FFmpeg/FFmpeg/blob/n7.1/libavcodec/audiotoolboxenc.c). The final partial block is zero padded. The converter reports its own [priming length](https://developer.apple.com/documentation/quicktime-file-format/background_aac_encoding). The comparison retains every AAC packet starting before the original sample count, the same boundary Cap uses for MP4 export. Here the delay was 2,112 samples and one padding-only packet was discarded in each replay.
- All 16 runs use the [documented six arguments to AudioConverterFillComplexBuffer](https://developer.apple.com/documentation/audiotoolbox/audioconverterfillcomplexbuffer%28_%3A_%3A_%3A_%3A_%3A_%3A%29). An outer Python `ctypes` callback accepts 0 through 7 unused integer arguments. For each count the final partial block and drain use either the same count or the next count modulo 8. These are the pairs in `calls`. This varies native call context without changing the input samples or codec settings. Cap also has separate regular and flush call paths. The grid is fixed before comparing any hashes.
- The fingerprint is SHA-256 over the concatenated **binary** SHA-256 hashes of all retained AAC payloads in order. PTS and decoded sample counts are separate checks in the export results.

This isolates sensitivity in the system encoding path. It does not establish the internal cause or guarantee identical decoded samples across machines. The measurements compare AAC bitstreams, with no claim about perceived audio quality.
