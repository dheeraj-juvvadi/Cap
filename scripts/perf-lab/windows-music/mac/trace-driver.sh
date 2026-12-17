#!/bin/sh
set -eu
# Installed next to each -binary by the optional diagnostic procedure.
case "$1" in
  mp4)
    test ! -e "$3.codec" && test ! -e "$3.f32" && test ! -e "$3.fpcr" || exit 1
    export CAP_DUMP_AUDIO_F32="$3.f32" CAP_DUMP_CODEC_INPUT="$3.codec" CAP_DUMP_FPCR="$3.fpcr"
    ;;
  *) echo "This trace helper is only for standard MP4" >&2; exit 1 ;;
esac
exec "$0-binary" "$@"
