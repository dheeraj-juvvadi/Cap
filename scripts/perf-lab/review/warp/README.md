# Camera scissor pixel audit

[Reproduction on Server 2022 and 2025](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49585899265) · [Edge sweep on Server 2022](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49590169630) · [Tests on the revised source](https://github.com/dheeraj-juvvadi/Cap/actions/runs/49589089946)

The original [Windows job](https://github.com/CapSoftware/Cap/actions/runs/49498962054/job/152384209522) recorded the failing fixture and a separate cursor failure. Its camera assertion did not record coordinates. The coordinates below come from reproducing the failure on the same Windows Server 2022 WARP version (DX12, Microsoft Basic Render Driver 10.0.20348.5756).

## Which layer changed?

I held the display draw fixed and varied only the camera scissor on a 320×240 target. The fractional camera starts at (100.25, 90.75), measures 80×70 and has a 4 px border, 32 px rounding and a shadow. The test reads visible RGBA bytes, omitting row padding. Coordinates start at zero and the upper ends of rectangles are exclusive.

1. Adding the full camera to the display changed 18,952 pixels. They fit inside [67, 214) × [57, 194). **Zero** lay outside the proposed [63, 218) × [53, 198) scissor. Full vs full matched in all 18 repeat checks.
2. Clipping just the camera changed 159 pixels twice and 161 pixels 19 times on Server 2022. The maximum absolute channel delta was 169. The first difference was at (63, 53), from [230, 245, 255, 255] to [228, 243, 252, 255]. That is a background pixel **inside** the scissor. Repeated bounded draws could disagree with each other at (63, 192) and (63, 193).
3. The same 21 full vs bounded comparisons were byte-identical on [Server 2025](original-warp25.jsonl) and the [M1 Pro](original-m1.jsonl). On [Server 2022](original-warp22.jsonl), a second, offscreen camera with a visible shadow also differed by 132 pixels. The other two camera positions matched.

## What removes the difference?

The [edge sweep](edges-warp22.jsonl) changes each of the four edges by zero or one pixel outward, independently. It retains every changed pixel for the fractional case. The rows below use the same right and bottom limits of 218 and 198. Each count repeated in all three sweeps.

| Left | Top | Changed pixels | Location |
| ---: | ---: | ---: | --- |
| 63 | 53 | 161 | First column and first row |
| 62 | 53 | 156 | First row only |
| 63 | 52 | 84 | First column only |
| 62 | 52 | 0 | Exact match |

With the shadow disabled the original rectangle was [94, 187) × [84, 167). There were 92 changes on y = 166. Extending the bottom to 168 removed them. Across all eight fixtures and all edge masks, every mismatch lay on the inner perimeter of the tested rectangle. All fully even rectangles matched. This identifies a reproducible boundary condition. I did not determine the driver's internal cause.

The cursor test also depends on the camera. With the original bounds, the full-draw and display-only scissor controls passed 3/3 each. Scissoring only the camera failed 2/3. Scissoring both failed 3/3. In a reproduced floating layout the stray pixels were on x = 525, the camera scissor's left edge, including y = 420 and 421. [Test exit codes and pixel samples](exits.jsonl) distinguish the isolated runs from the original CI diagnostics. With aligned bounds, all three full-scene cursor runs and both camera-only trials passed.

[The fix](https://github.com/CapSoftware/Cap/pull/5515/commits/94e11320e688c91f34ad38100a3fa57884ca0a94) rounds out to whole 2×2 pixel quads and then clamps to the actual attachment, including odd-sized targets. Production stays macOS-only. The native test explicitly calls the scissored helper on every adapter and separately checks the full camera's footprint. Deliberately cutting six rows off the top in a disposable local copy triggered the new coverage check at (106, 57) for a one-level change in green and blue.

## Reproduce

Run `python3 check.py` in this directory to audit the saved measurements. For the original runs use the [probe and workflow](https://github.com/dheeraj-juvvadi/Cap/tree/253293e131d6f64a519063041881068fe8ab88e9/scripts/perf-lab) and for the edge sweep use [the second probe](https://github.com/dheeraj-juvvadi/Cap/tree/98ed273e62e8e898fca9f67fa843f1dd2ed936a5/scripts/perf-lab). Both use the renderer from `6546dda866a5` before the platform guard. The first Windows workflow fails by design when the unchanged strict comparison detects the original error. Each invocation saves all test statuses. Neither probe is part of the production patch.

In the tables of individual reads, `rect` is the original x, y, width, height. `outside` counts differences beyond this original rectangle. For rows marked `edges`, the actual expanded rectangle is `bound` in left, top, right, bottom order. The bit mask in `sample` expands left, top, right and bottom by one with bits 1, 2, 4 and 8. The five entries of `edges` count left, top, right, bottom and interior differences relative to that actual rectangle, assigning corners to the first matching edge. `bbox` is inclusive and only meaningful when there are differences. The RGBA pairs in `examples` list reference bytes first.
