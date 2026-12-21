#!/bin/sh
# Extract the audio track from every recording under a directory, verify it, then delete the video file.
# usage: to_audio.sh DIR
set -eu
find "$1" -type f \( -name '*.ts' -o -name '*.mp4' -o -name '*.flv' \) | while read -r v; do
  a="${v%.*}.m4a"
  ffmpeg -nostdin -v error -n -i "$v" -vn -c:a copy "$a"
  want=$(ffprobe -v error -select_streams a:0 -show_entries stream=duration -of csv=p=0 "$v" | head -1)
  got=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$a")
  if awk -v w="$want" -v g="$got" 'BEGIN { exit !(g > 0 && g >= w - 1) }'; then
    rm "$v"; echo "ok ${got}s $a"
  else
    echo "KEPT video, audio too short (${got}s of ${want}s): $v" >&2
  fi
done
