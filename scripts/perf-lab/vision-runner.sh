#!/usr/bin/env bash
set -euo pipefail
base=${1:?pass the unmodified base commit}
lab="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d "${RUNNER_TEMP:-/tmp}/cap-vision.XXXXXXXX")"
echo "Logs and results in $work"
exec > >(tee "$work/vision.log") 2>&1
src=crates/camera-effects/src
git rev-parse HEAD "$base"
uname -sm
rustc -vV
cargo fmt -p cap-camera-effects -- --check
cargo check --locked -j 3 -p cap-camera-effects
cargo test --locked -j 3 -p cap-camera-effects --lib -- --test-threads=1
cargo clippy --locked -j 3 -p cap-camera-effects --all-targets -- -D warnings
git show "$base:$src/mask_refinement.rs" > "$work/mask-before.rs"
cp "$src/mask_refinement.rs" "$work/mask-candidate.rs"
cp "$lab/vision-components.rs" "$work/"
rustc --edition=2024 --test -O "$work/vision-components.rs" -o "$work/vision-components"
"$work/vision-components" --exact compare_components --nocapture
if [[ "$(uname -s)" != Darwin ]]; then exit 0; fi

sw_vers
sysctl -n machdep.cpu.brand_string
cargo test --locked -j 3 -p cap-camera-effects --lib vision::tests::segments_asynchronously_and_discards_masks_from_before_a_reset -- --ignored --nocapture --test-threads=1
example=crates/camera-effects/examples/vision-pair
mkdir "$example"
trap 'rm -rf "$example"' EXIT
cp "$work"/mask-*.rs "$example/"
git show "$base:$src/vision.rs" | sed 's/crate::mask_refinement/crate::reference_refiner/' > "$example/before-pair.rs"
cp "$src/vision.rs" "$example/after.rs"
cp "$lab/vision-pair.rs" "$example/main.rs"
cargo build --locked -j 3 -p cap-camera-effects --example vision-pair --message-format=json-render-diagnostics > "$work/vision-build.jsonl"
binary=$(python3 - "$work/vision-build.jsonl" <<'PY'
import sys,json
for line in open(sys.argv[1]):
    item=json.loads(line)
    if item.get("executable") and item["target"]["name"]=="vision-pair":
        print(item["executable"])
PY
)
test -x "$binary"
which ffmpeg
url=https://raw.githubusercontent.com/CapSoftware/cap-performance-fixtures/75c8ed2ed92da26685c3b3590644b54c2460e55e/reference-recording.cap/content/segments
for i in 0 1; do
  curl --fail --location --silent --show-error --retry 3 --max-time 180 "$url/segment-$i/camera.mp4" -o "$work/$i.mp4"
done
(
  cd "$work"
  shasum -a 256 -c <<'SHA'
526f8e7ecce35e4c29cfccff3673bc7c22e9d8ac6385826c4a410bb268ba1584  0.mp4
b16729fb8a90e57b07adffba395d16c2e1bb2d54702b1fc44657f2ecc2d1b405  1.mp4
SHA
)
ffmpeg -threads 2 -loglevel error -i "$work/0.mp4" -vf 'fps=6,scale=960:540' -frames:v 96 -pix_fmt bgra -f rawvideo - | "$binary" 96 single
ffmpeg -threads 2 -loglevel error -i "$work/0.mp4" -i "$work/1.mp4" -filter_complex '[0:v]fps=4,scale=960:540,crop=480:540[a];[1:v]fps=4,scale=960:540,crop=480:540[b];[a][b]hstack' -frames:v 60 -pix_fmt bgra -f rawvideo - | "$binary" 60 multi
ffmpeg -threads 2 -loglevel error -f lavfi -i color=c=black:s=960x540:r=24 -frames:v 10 -pix_fmt bgra -f rawvideo - | "$binary" 10 empty
ffmpeg -threads 2 -loglevel error -i "$work/0.mp4" -vf 'fps=2,scale=960:540,fps=6' -frames:v 96 -pix_fmt bgra -f rawvideo - | PIXELS=1 "$binary" 96 single
ffmpeg -threads 2 -loglevel error -i "$work/0.mp4" -vf 'fps=3,scale=960:540' -frames:v 40 -pix_fmt bgra -f rawvideo - | CAP_CAMERA_SEGMENTATION=vision-segmentation "$binary" 40 fallback
