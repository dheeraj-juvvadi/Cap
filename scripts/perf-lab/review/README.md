# Cap compositor review

[Patch on #5515](https://github.com/CapSoftware/Cap/pull/5515/commits/94e11320e688c91f34ad38100a3fa57884ca0a94) · [Original benchmark report](https://github.com/dheeraj-juvvadi/Cap/tree/7db146356e6d5049285a3e39f1dec3bbfad69bb3/scripts/perf-lab/render)

**Windows.** The camera comparison on Server 2022 WARP changed pixels just inside the scissor. The full draw did not extend beyond it. Expanding each edge outward to a whole 2×2 pixel quad fixed the reproduced difference. Production remains restricted to macOS. [Layer isolation, exact pixel coordinates, edge sweep and cursor controls](warp/README.md)

**4K BGRA.** The original +52.2% unpaced result was real. Its exact cause remains unknown. Rendering each decoded frame both ways took less GPU time in all ten matched runs. Separate unpaced processes gave mixed results and used different GPU performance states. [Command-buffer timestamps, controls and limitations](metal/README.md)

**Revised code.** The updated bounds passed byte comparisons on the original Windows Server 2022 driver, Windows Server 2025, Linux software Vulkan and Apple M1 Pro Metal. The M1 and two hosted Macs each matched 3,120 frame hashes. Render time in the new unpaced 4K BGRA batches fell by 28.9% on the M1, 7.7% on hosted arm64 and 13.4% on hosted x86_64. Full editor mean time fell 5.0%, with p95 up 2.8%. [Fresh builds, timings, input checksums and reproduction](final/README.md)

**Camera window on #5528.** On the physical M1 Pro with synthetic inputs and an active display, the ring and pool presented every steady frame at 1080p30 and 4K30, and each missed four of 1,260 at 1080p60. Both builds missed more frames in the Intel VM, mostly before conversion. The pool never exhausted in ordinary runs on either host. Holding all six buffers deliberately produced a 458 ms gap. [Metal presentation timestamps and the pressure control](camera/README.md)

The diagnostic probes and raw results live only on the contributor fork. To verify the saved files from this directory, run `shasum -a 256 --check SHA256SUMS`. Each section has an offline checker and links to the relevant runner or source.
