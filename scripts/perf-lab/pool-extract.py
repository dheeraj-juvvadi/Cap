import sys
from pathlib import Path
p=Path(sys.argv[1]); src=p.read_text()
m=src.index('\nmod frame {')+1
n=src.index('\n}\n\n#[derive(Debug, Clone, Copy, PartialEq, Eq)]\nenum ResizeCorner',m)+2
Path(sys.argv[2]).write_text(src[m:n].replace('mod frame {','mod '+sys.argv[3]+' {',1)+'\n')
