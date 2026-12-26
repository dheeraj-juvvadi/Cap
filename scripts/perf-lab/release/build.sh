set -euo pipefail

test "$LAB_RUNNER_TYPE" = github-hosted
test "$GITHUB_REPOSITORY" = dheeraj-juvvadi/Cap
git diff --exit-code "$CANDIDATE_SHA" HEAD -- crates apps Cargo.toml Cargo.lock
git diff --exit-code "$BASE_SHA" "$CANDIDATE_SHA" -- apps/desktop-gpui Cargo.toml Cargo.lock

out="$RUNNER_TEMP/desktop/bin"
mkdir -p "$out"
suffix=
if [[ "$RUNNER_OS" == Windows ]]; then
  suffix=.exe
  cp target/native-deps/dxc/{dxcompiler,dxil}.dll "$out/"
else
  MACOSX_DEPLOYMENT_TARGET="$(node scripts/build-macos-packages.mjs --deployment-target)"
  export MACOSX_DEPLOYMENT_TARGET
  ln -s "$PWD/target/Frameworks" "$out/../Frameworks"
  ln -s ../Frameworks "$out/Frameworks"
  ln -s "$PWD/apps/desktop-gpui/assets" "$out/assets"
  cp target/native-deps/onnxruntime/lib/libonnxruntime.dylib "$out/"
fi

node scripts/sync-desktop-versions.mjs
bash scripts/prepare-gpui-dependency.sh
paths=()
while IFS= read -r path; do
  paths+=("$path")
done < <(git diff --name-only "$BASE_SHA" "$CANDIDATE_SHA" -- crates)
test "${#paths[@]}" -eq 12

example=apps/desktop-gpui/examples/music-export.rs
test ! -e "$example"
cp scripts/perf-lab/release/music-export.rs "$example"
rustfmt +1.95.0 --edition 2024 "$example"

for side in base head; do
  rev="$BASE_SHA"
  if [[ "$side" == head ]]; then rev="$CANDIDATE_SHA"; fi
  git restore --source="$rev" -- "${paths[@]}"
  git diff --exit-code "$rev" -- crates
  (
    cd apps/desktop-gpui
    if [[ "$side" == head ]]; then
      cargo +1.95.0 check --locked --release --example music-export --target "$RUST_TARGET_TRIPLE" -p cap-desktop-gpui
    fi
    if [[ "$RUNNER_OS" == Windows ]]; then
      MSYS_NO_PATHCONV=1 cargo +1.95.0 rustc --target "$RUST_TARGET_TRIPLE" --locked --release --example music-export -- -C link-arg=/STACK:16777216
    else
      cargo +1.95.0 build --target "$RUST_TARGET_TRIPLE" --locked --release --example music-export
    fi
    cp "target/$RUST_TARGET_TRIPLE/release/examples/music-export$suffix" "$out/$side$suffix"
  )
  shasum -a 256 "$out/$side$suffix" 2>/dev/null || sha256sum "$out/$side$suffix"
done
git diff --exit-code HEAD -- crates
