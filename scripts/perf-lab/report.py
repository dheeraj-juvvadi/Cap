import json
import sys
from pathlib import Path
src=Path(sys.argv[1])
measurements=json.loads((src/'summary.json').read_text())
labels={
    'ultra':'Studio Ultra writer, 100 s at 3024×1964 60 fps',
    'reordered':'x264 with B-frames, 10 min at 1080p30',
    'baseline':'x264 without B-frames, 10 min at 1080p30',
    'official':'Cap reference recording, original tracks'
}

def metric(key):
    print('| Input | Base | Patch | Median change | Paired change range | Faster pairs |')
    print('|---|---:|---:|---:|---:|---:|')
    for name,row in measurements.items():
        if key not in row:continue
        r=row[key]
        ratios=[100*(b/a-1) for a,b in zip(r['base_rounds'],r['head_rounds']) if a>0]
        if not ratios: continue
        print(f'| {labels.get(name,name)} | {r["base"]:.2f} ms | {r["head"]:.2f} ms | {r["median_change_pct"]:+.1f}% | {min(ratios):+.1f}% to {max(ratios):+.1f}% | {r["fast_pairs"]}/{r["pairs"]} |')
    print()
print('# Editor preview measurements\n')
print('The isolated Cap binaries used the same optimized development profile, a warm filesystem cache and a prewarmed renderer. Each pair ran the two versions back to back with order reversed on successive pairs. Each process opened the editor five times. The results below report the median of the per-process medians. The paired range shows how much individual pairs varied.\n')
for name,key in [('Frame request to preview callback','preview_ms'),('Editor creation and first preview together','time_to_frame_ms'),('Editor creation alone','startup_ms'),('Keyframe index from diagnostic logs, rounded down to milliseconds','index_ms')]:
    print('## '+name+'\n')
    metric(key)
print('The Ultra track was produced with Cap’s own non-fragmented Studio Ultra encoder using frames from its public fixture. The x264 tracks use a repeated ten-second test pattern. The untouched Cap reference recording and the x264 track without B-frames are controls. These timings cover the editor library. They exclude GPUI application launch and preflight.\n')
