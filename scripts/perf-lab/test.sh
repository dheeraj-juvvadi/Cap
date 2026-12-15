set -euo pipefail
git rev-parse HEAD
rustc --version
if [[ "$RUNNER_OS" == Windows ]]; then
  powershell -NoProfile -Command '(Get-Item "$env:windir\system32\d3d10warp.dll").VersionInfo.FileVersion'
fi
cargo test --locked -p cap-rendering --lib -- bounded_composites scissor cursor_and_ripple_pixels --nocapture --test-threads=1
cargo test --locked -p cap-rendering --test downscale_filter --test camera_frame_geometry --test motion_blur_path --test display_layout -- --test-threads=1
test ! -e crates/rendering/examples/verify-composite-bounds.rs
sed 's/u.draw_in_bounds(/u.draw_scissored(/' scripts/perf-lab/randomized.rs >crates/rendering/examples/verify-composite-bounds.rs
cargo run --locked -p cap-rendering --example verify-composite-bounds
