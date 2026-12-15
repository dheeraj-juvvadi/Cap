"""Derive the baseline driver by omitting only the editor input and the new test-only counter."""
from pathlib import Path
import sys

source = Path(sys.argv[1]).read_text()
first = source.index('    let builder = if case == "missing" {')
last = source.index("    let base = builder", first)
assert source[first:last].count("with_editor_audio") == 1
needle = "let reused = base.reused_audio_tracks();"
assert source.count(needle) == 1
baseline = (source[:first] + source[last:]).replace(needle, "let reused = 0usize;")
with Path(sys.argv[2]).open("x") as f:
    f.write(baseline)
