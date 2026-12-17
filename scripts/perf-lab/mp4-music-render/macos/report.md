**PASS** on macos-15 (9.7 min)

| row | base from | metric | base | head | change | verdict |
|---|---|---|---|---|---|---|
| golden.project | no baseline | project_reference | a8aec858373a2687 | a8aec858373a2687 | exact | SAME |
| golden.project | no baseline | project_zoom | 3da4e8cc81c45f95 | 3da4e8cc81c45f95 | exact | SAME |
| golden.project | no baseline | project_edited | 720cedd2deb1d471 | 720cedd2deb1d471 | exact | SAME |
| golden.frames | no baseline | frames_all | 9dc566f096c80a87 | 9dc566f096c80a87 | exact | SAME |
| golden.frames | no baseline | frames_reference | d542a76d20dcb7b1 | d542a76d20dcb7b1 | exact | SAME |
| golden.frames | no baseline | frames_zoom | 0c50cba7a1badcc4 | 0c50cba7a1badcc4 | exact | SAME |
| golden.frames | no baseline | frames_edited | ba7ea1d3e32802a3 | ba7ea1d3e32802a3 | exact | SAME |
| export.reference | no baseline | exit | 0 | 0 | exact | SAME |
| export.reference | no baseline | encoded_sha | 5894d7cdb92baa73 | 5894d7cdb92baa73 | exact | SAME |
| export.reference | no baseline | frames | 1850 | 1850 | exact | SAME |
| export.reference | no baseline | wall_s | 25.03 | 25.92 | +3.5% (env 11.89%) | SAME |
| export.reference | no baseline | cpu_s | 43.32 | 45.02 | +3.9% (env 15.07%) | SAME |
| export.reference | no baseline | psnr_vs_main_db | >= 40 | 999.0 | worst frame | SAME |
| export.edited | no baseline | exit | 0 | 0 | exact | SAME |
| export.edited | no baseline | encoded_sha | None | c3142e25c123c291/c4a542b88b34a209/ffe1d38c47b64939 | exact | SAME (nondeterministic here) |
| export.edited | no baseline | frames | 402 | 402 | exact | SAME |
| export.edited | no baseline | wall_s | 10.37 | 9.78 | -5.7% (env 15.45%) | SAME |
| export.edited | no baseline | cpu_s | 16.86 | 17.42 | +3.3% (env 7.3%) | SAME |
| export.edited | no baseline | psnr_vs_main_db | >= 40 | 51.1 | worst frame | SAME |
