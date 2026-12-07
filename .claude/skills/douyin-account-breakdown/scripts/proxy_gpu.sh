#!/usr/bin/env bash
# usage: proxy_gpu.sh <in.mp4> <out.mp4>
# Low-bitrate proxy for a video model, GPU only, 12 fps, ~190 kbps. A 7-minute video comes out around 10 MB.
#   Windows (RTX 4090): NVDEC decode -> scale_cuda (long side 768, aspect kept) -> h264_nvenc
#   macOS:              VideoToolbox decode -> scale_vt (long side 768, aspect kept) -> h264_videotoolbox
# KIT_VIDEO_BACKEND=cuda|videotoolbox overrides the choice.
# Audio is re-encoded to 48 kbps mono AAC to keep the request small (audio is not video work).
# Never swap in libx264 or a CPU scale filter: video work on this machine must stay on the GPU.
set -euo pipefail
in=$1; out=$2
backend=${KIT_VIDEO_BACKEND:-}
if [ -z "$backend" ]; then
  if [ "$(uname -s)" = Darwin ]; then backend=videotoolbox; else backend=cuda; fi
fi
# s=x and tr: Windows ffprobe ends the line with CR, which breaks the integer comparison below
dims=$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0:s=x "$in" | tr -d '\r\n')
w=${dims%x*}; h=${dims#*x}
if [ "$w" -gt "$h" ]; then tw=768; th=-2; else tw=-2; th=768; fi
case "$backend" in
  cuda)
    ffmpeg -v error -y -hwaccel cuda -hwaccel_output_format cuda -i "$in" \
      -vf "scale_cuda=$tw:$th" -r 12 -c:v h264_nvenc -preset p4 -rc vbr -b:v 190k -maxrate 300k -bufsize 600k \
      -c:a aac -b:a 48k -ac 1 "$out" ;;
  videotoolbox)
    ffmpeg -v error -y -hwaccel videotoolbox -hwaccel_output_format videotoolbox_vld -i "$in" \
      -vf "scale_vt=w=$tw:h=$th" -r 12 -c:v h264_videotoolbox -b:v 190k -maxrate 300k -bufsize 600k \
      -c:a aac -b:a 48k -ac 1 "$out" ;;
  *) echo "KIT_VIDEO_BACKEND=$backend: use cuda or videotoolbox" >&2; exit 2 ;;
esac
ffprobe -v error -show_entries format=duration,size:stream=codec_name,width,height -of compact "$out"
