#!/bin/sh
# 双击启动：本机开一个提示网页，房间号在网页里填。页面点“退出”或关掉这个窗口就全部停止。
# 不装后台服务，不开机自启，不登录任何账号。
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$(dirname "$0")" || exit 1
for tool in uv ffmpeg ffprobe claude /opt/homebrew/bin/node; do
  command -v "$tool" >/dev/null || { echo "缺少 $tool"; read -r _; exit 1; }
done
uv sync --quiet --group asr || { echo "依赖安装失败"; read -r _; exit 1; }
exec .venv/bin/python coach/live.py --open
