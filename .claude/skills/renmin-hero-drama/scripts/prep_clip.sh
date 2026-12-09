#!/usr/bin/env bash
# Crop an AutoDL H3 render (1344x768, not quite 16:9) to 1344x756 so assemble_film.py can scale it to 1280x720
# without stretching. Optional delogo "x:y:w:h:t0:t1" blurs a burned-in subtitle the model drew by itself.
# GPU decode/encode picked like film_kit.py: VideoToolbox on macOS, CUDA (NVDEC/NVENC) on Windows;
# KIT_VIDEO_BACKEND=cuda|videotoolbox overrides. Crop and delogo run on the CPU. Audio is copied.
# usage: prep_clip.sh <in.mp4> <out.mp4> [x:y:w:h:t0:t1]
set -euo pipefail
in=$1; out=$2; dl=${3:-}
vf="crop=1344:756:0:6"
if [ -n "$dl" ]; then
  IFS=: read -r x y w h t0 t1 <<<"$dl"
  vf="delogo=x=$x:y=$y:w=$w:h=$h:enable='between(t,$t0,$t1)',$vf"
fi
backend=${KIT_VIDEO_BACKEND:-$([ "$(uname -s)" = Darwin ] && echo videotoolbox || echo cuda)}
case "$backend" in
  videotoolbox) dec=(-hwaccel videotoolbox); enc=(-c:v h264_videotoolbox) ;;
  cuda)         dec=(-hwaccel cuda);         enc=(-c:v h264_nvenc -preset p5) ;;
  *) echo "KIT_VIDEO_BACKEND must be cuda or videotoolbox, got $backend" >&2; exit 2 ;;
esac
mkdir -p "$(dirname "$out")"
ffmpeg -hide_banner -loglevel error -y "${dec[@]}" -i "$in" -vf "$vf,format=yuv420p" \
  "${enc[@]}" -b:v 20M -maxrate 24M -bufsize 40M -c:a copy "$out"
ffprobe -v error -select_streams v:0 -show_entries stream=width,height:format=duration -of csv=p=0 "$out" | tr '\n' ' '; echo " $out"
