#!/usr/bin/env bash
# Run in a disposable Cap checkout with its GPUI and native dependencies installed.
set -eu -o pipefail
lab="$(cd "$(dirname "$0")" && pwd)"
base=832785bb50aacede2b9091b0d77a5de41932ba1e
patch=85c90c1a9aba7e9e675e60434e77ad4f9a99dcfd
test "$(git rev-parse HEAD)" = "$patch"
test -z "$(git status --porcelain)"
test -e "$FIXTURES/reference-recording.cap/recording-meta.json"
app=apps/desktop-gpui
exe="$app/target/release/examples"
demo="$app/examples/resident-pair.rs"
probe="$app/examples/adversarial"
writer=crates/export/examples/record-aac.rs
test ! -e "$demo" && test ! -e "$probe" && test ! -e "$writer"
out="$(mktemp -d)"
mkdir -p "$out/bin" "$app/examples"
changed=()
while IFS= read -r name; do changed+=("$name"); done < <(git diff --name-only "$base" "$patch")
cleanup() {
  git restore --source="$patch" -- "${changed[@]}"
  rm -f "$demo" "$probe/main.rs" "$probe/adapters.rs" "$writer"
  rmdir "$probe" 2>/dev/null || true
}
trap cleanup EXIT
for side in before after; do
  revision="$base"
  if [ "$side" = after ]; then revision="$patch"; fi
  git restore --source="$revision" -- "${changed[@]}"
  if [ "$side" = before ]; then
    cp "$lab/bench/before.rs" "$demo"
  else
    cp "$lab/bench/resident.rs" "$demo"
  fi
  (cd "$app" && cargo +stable build --locked --release --example resident-pair --features cap-editor/test-hooks,cap-export/test-hooks)
  cp "$exe/resident-pair" "$out/bin/$side"
done
cp "$lab/bench/record-aac.rs" "$writer"
cargo build --locked -p cap-export --features test-hooks --example record-aac
cp target/debug/examples/record-aac "$out/bin/"
mkdir "$probe"
cp "$lab/correctness/adversarial.rs" "$probe/main.rs"
cp "$lab/correctness/desktop.rs" "$probe/adapters.rs"
(cd "$app" && cargo +stable build --locked --release --example adversarial --features cap-editor/test-hooks,cap-export/test-hooks,cap-audio/test-support)
cp "$exe/adversarial" "$out/bin"
echo "Results in $out"
python3 "$lab/bench/compare.py" --fixture "$FIXTURES/reference-recording.cap" --bins "$out/bin" --out "$out/release" --cases reference:10 aac-short:4 aac-full:4 aac-head:6 aac-tail:6 head:4 tail:6 aac-cold:4 aac-replace:2 aac-turbo:4 aac-missing:2
python3 "$lab/bench/check.py" "$out/release"
python3 "$lab/bench/threshold.py" --fixture "$FIXTURES/reference-recording.cap" --bins "$out/bin" --out "$out/threshold.jsonl"
python3 "$lab/correctness/adversarial.py" --bin "$out/bin/adversarial" --desktop --aac-writer "$out/bin/record-aac" --out "$out/aac"
python3 "$lab/correctness/verify-adversarial.py" "$out/aac" --desktop
python3 "$lab/correctness/adversarial.py" --bin "$out/bin/adversarial" --desktop --out "$out/opus"
python3 "$lab/correctness/verify-adversarial.py" "$out/opus" --desktop
