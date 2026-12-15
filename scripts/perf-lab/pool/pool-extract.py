"""Use the two camera converters as modules of one native benchmark."""
from pathlib import Path
import sys

source, destination, variant = sys.argv[1:]
if variant not in ("before", "after"):
    raise ValueError(variant)
text = Path(source).read_text()
start = text.index("\nmod frame {") + 1
end = text.index("\n}\n\n#[derive(Debug, Clone, Copy, PartialEq, Eq)]\nenum ResizeCorner", start) + 2
module = text[start:end].replace("mod frame {", f"mod {variant} {{", 1)
Path(destination).write_text(module + "\n")
