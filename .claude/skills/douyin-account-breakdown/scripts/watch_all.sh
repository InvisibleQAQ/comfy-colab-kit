#!/usr/bin/env bash
# usage: watch_all.sh <gemini|qwen> <prompt.txt> <jobs.txt> <llm_dir> [parallel=3]
# jobs.txt: one "<key> <proxy.mp4>" per line. Runs watch.py for every job, <parallel> at a time, writing
# <llm_dir>/appraise_<key>.md and .log. Jobs that already have a non-empty .md are skipped, so a failed
# batch can simply be rerun.
set -euo pipefail
model=$1; prompt=$2; jobs=$3; dir=$4; par=${5:-3}
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$dir"
export model prompt dir here
# "|| [ -n "$k" ]" keeps a last line that has no trailing newline; xargs -r runs nothing when no job is left
tr -d '\r' < "$jobs" | while read -r k f || [ -n "$k" ]; do
  if [ -n "$k" ] && [ ! -s "$dir/appraise_$k.md" ]; then echo "$k $f"; fi
done | xargs -r -P "$par" -L 1 bash -c \
  'python "$here/watch.py" "$model" "$prompt" "$dir/appraise_$0.md" "$1" > "$dir/appraise_$0.log" 2>&1; echo "$0 exit $?"'
ls -la "$dir"/appraise_*.md
