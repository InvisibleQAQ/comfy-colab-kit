#!/usr/bin/env bash
# usage: proxy_gpu.sh <in.mp4> <out.mp4>
# Low-bitrate proxy for a video model, GPU only: NVDEC decode -> scale_cuda (long side 768, aspect kept)
# -> h264_nvenc, 12 fps, ~190 kbps. A 7-minute video comes out around 10 MB.
# Audio is re-encoded to 48 kbps mono AAC to keep the request small (audio is not video work).
# Never swap in libx264 or a CPU scale filter: video work on this machine must stay on the GPU.
set -euo pipefail
in=$1; out=$2
# s=x and tr: Windows ffprobe ends the line with CR, which breaks the integer comparison below
dims=$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0:s=x "$in" | tr -d '\r\n')
w=${dims%x*}; h=${dims#*x}
if [ "$w" -gt "$h" ]; then size=768:-2; else size=-2:768; fi
ffmpeg -v error -y -hwaccel cuda -hwaccel_output_format cuda -i "$in" \
  -vf "scale_cuda=$size" -r 12 -c:v h264_nvenc -preset p4 -rc vbr -b:v 190k -maxrate 300k -bufsize 600k \
  -c:a aac -b:a 48k -ac 1 "$out"
ffprobe -v error -show_entries format=duration,size:stream=codec_name,width,height -of compact "$out"
