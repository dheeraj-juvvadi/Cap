# Playback and native decoder parity

The ordinary editor playback path uses custom AVIO to bind each decoded track to the compressed bytes FFmpeg actually read. This is an independent correctness check for that change. It contains no timing results.

On macOS 27.2.1 with Apple M1 Pro, Rust 1.88.0, Python 3.15.2 and FFmpeg CLI 9.0.2, all 158 cases agreed with the original native input path. The driver used the project's FFmpeg libraries for decoding. The command-line FFmpeg installation generated supplemental files.

| Input group | Identical PCM | Both rejected | Matched source proof |
| --- | ---: | ---: | ---: |
| Ogg Opus | 8 | 0 | 8 |
| Cap AAC in M4A | 8 | 0 | 8 |
| Other formats and two-track AAC | 6 | 0 | 0 |
| Damaged or chained Ogg | 36 | 52 | 36 |
| Damaged M4A | 17 | 31 | 17 |

The Rust driver compares every output sample by its exact f32 bit pattern from direct AudioStream, generic progressive loading, and the editor playback loader. It checked 67,651,071 values across 75 decodable inputs. On the 16 intact Opus and AAC inputs, it also compared 13,372 demuxed packets, including bytes, stream number, timestamps, duration and packet side data. Cap's fragmented AAC writer produced three AudioToolbox inputs and one software AAC input. Each was also remuxed through Cap. The Ogg inputs include four original Cap fixture tracks plus mono and stereo tones and silence.

An available proof must belong to the exact decoded Arc. Both cancellation flags must independently prevent reuse. The generic loader never offers a proof. This exercises ordinary project loading. Preparing and managed handoffs retain the existing reader.

The damaged cases introduce truncation, byte flips, trailing data or chaining **before loading**. FFmpeg can accept damaged data on both paths. A match proves what was read, without asserting that the recording was well formed. The comparison checks successful PCM or failure on both paths. It does not compare diagnostic strings. Post-load replacements, coverage gaps and same-size changes with restored timestamps are separate regression tests in the PR.

## Verify the published data

Run `python3 check.py` in this directory. This checks file hashes and result consistency offline. The Rust assertions in a new run perform the actual audio comparisons.

## Reproduce on macOS

Use a clean checkout of the PR with the standard Cap native dependencies installed, Python 3.10 or newer, and an FFmpeg CLI with libopus, native Vorbis, FLAC and ALAC encoding. Use the [public fixture repository](https://github.com/CapSoftware/cap-performance-fixtures/tree/75c8ed2ed92da26685c3b3590644b54c2460e55e) at the linked revision. Set EVIDENCE to this directory and FIXTURES to that repository. Run from the Cap checkout.

```sh
cp "$EVIDENCE/source-parity.rs" crates/editor/examples/source-parity.rs
cargo build --locked -p cap-editor --example source-parity
RESULTS="$(mktemp -d)/capture"
python3 "$EVIDENCE/run.py" --fixture "$FIXTURES/reference-recording.cap" \
  --driver target/debug/examples/source-parity --out "$RESULTS"
python3 "$EVIDENCE/check.py" "$RESULTS"
```

The published run linked the same driver directly with the debug Cargo libraries for cap-audio using rustc. The example command uses cap-editor's existing development dependencies for convenience. The Python script keeps generated media in a temporary directory and stores the file digest, byte count, outcomes and counts in JSON Lines. Encoder versions, random Ogg serials and FFmpeg handling of damaged media may change file hashes and totals between runs.
