#!/bin/sh
# 重做演示 GIF：正式页面文件 + 虚构数据 → 逐帧导出（ego lite 后台页）→ ffmpeg 合成。
set -eu
cd "$(dirname "$0")/.."
out="0_交付/01_20261220_直播提示演示_中文.gif"
rm -rf demo/build
mkdir -p demo/build 0_交付
ego-browser nodejs < demo/frames.mjs
ffmpeg -v error -y -framerate 12.5 -i demo/build/f%04d.png \
  -vf "split[a][b];[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" \
  -loop 0 "$out"
ls -lh "$out"
