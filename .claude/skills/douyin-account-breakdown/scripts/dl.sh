#!/usr/bin/env bash
# usage: dl.sh <out_dir> <video_url> <audio_url>
# Downloads the separate Douyin DASH streams (media-video-* and media-audio-*) and muxes them losslessly
# into <out_dir>/ref.mp4. <out_dir> must be an empty directory used only for downloads (untrusted data).
set -euo pipefail
out=$1; v=$2; a=$3
mkdir -p "$out"
UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36'
curl -sSL --fail -H 'Referer: https://www.douyin.com/' -A "$UA" -o "$out/v.mp4" "$v"
curl -sSL --fail -H 'Referer: https://www.douyin.com/' -A "$UA" -o "$out/a.m4a" "$a"
# -c copy is a remux, no decode or encode
ffmpeg -v error -y -i "$out/v.mp4" -i "$out/a.m4a" -c copy "$out/ref.mp4"
rm -f "$out/v.mp4" "$out/a.m4a"
ffprobe -v error -show_entries format=duration:stream=codec_name,width,height -of compact "$out/ref.mp4"
