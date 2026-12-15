#!/usr/bin/env bash
set -euo pipefail
source="${1:?Supply the reference project’s first display.mp4}"
dst="${2:?Supply a new empty destination .cap directory name}"
frames="${3:-6000}"
test "$(uname -s)" = Darwin
test -f "$source"
test ! -e "$dst"
test -e target/native-deps/include/libavformat/avformat.h
dir=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d "${TMPDIR:-/tmp}/cap-ultra.XXXXXX")
cleanup_native_fixture_build() {
    rm -rf -- "$tmp"
}
trap cleanup_native_fixture_build EXIT
cargo build -j 3 --locked -p cap-video-decode -p cap-enc-avfoundation --message-format=json > "$tmp/build.jsonl"
python3 - "$tmp" "$dir" <<'PY'
from pathlib import Path
import json,sys,subprocess
work=Path(sys.argv[1])
source=Path(sys.argv[2])/'native.rs'
files={}
for line in (work/'build.jsonl').read_text().splitlines():
    item=json.loads(line)
    if item['reason']!='compiler-artifact':continue
    for path in item.get('filenames',[]):
        if path.endswith('.rlib'):files[item['target']['name']]=path
clang=Path(subprocess.check_output(['clang','-print-resource-dir'],text=True).strip())
deps=Path(files['cidre']).parent
cmd=['rustc','--edition=2024','-O','-L',f'dependency={deps}','-L','native=target/native-deps/lib','-L',f'native={clang}/lib/darwin']
for name in ['cap_video_decode','cap_enc_avfoundation','cap_media_info','tokio','ffmpeg_next','cidre']:
    alias='ffmpeg' if name=='ffmpeg_next' else name
    cmd+=['--extern',f'{alias}={files[name]}']
subprocess.run([*cmd,str(source),'-o',str(work/'write-ultra')],check=True)
PY
mkdir -p "$dst/content"
DYLD_LIBRARY_PATH="$PWD/target/native-deps/lib" "$tmp/write-ultra" "$source" "$dst/content/display.mp4" 60 "$frames"
printf '%s\n' '{"platform":"MacOS","pretty_name":"Studio Ultra","segments":[{"display":{"path":"content/display.mp4","fps":60,"start_time":0}}],"status":{"status":"Complete"}}' > "$dst/recording-meta.json"
ffprobe -v error -show_entries stream=codec_name,has_b_frames,duration,nb_frames,width,height:format=size -of compact "$dst/content/display.mp4"
