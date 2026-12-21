#!/bin/sh
# 一条命令：录自己的直播（只录声音和留言）→ 下播或 Ctrl+C 后本机转写 → 出一页复盘。
# 用法: ./practice.sh <直播间号或 live.douyin.com 链接>
# 前台运行，结束即退出；不装后台服务，不开机自启，不登录任何账号。
set -eu
[ $# -ge 1 ] || { echo "用法: ./practice.sh <直播间号或链接>" >&2; exit 2; }
cd "$(dirname "$0")"
for tool in uv ffmpeg ffprobe /opt/homebrew/bin/node; do
  command -v "$tool" >/dev/null || { echo "缺少 $tool" >&2; exit 1; }
done
for m in asr/model.pt vad/model.pt punc/model.pt embed/model.safetensors; do
  [ -f "models/$m" ] || { echo "模型不全，先运行: uv run --group asr python coach/fetch_models.py" >&2; exit 1; }
done
uv sync --quiet --group asr
rm -f data/sessions/last_session
caffeinate -i -w $$ &   # 运行期间不让电脑睡眠，本脚本一结束它就退出
trap : INT               # Ctrl+C 只结束录制，后面的转写照常进行
.venv/bin/python coach/record.py "$@"
[ -f data/sessions/last_session ] || exit 0
session=$(cat data/sessions/last_session)
echo "录完了，开始本机转写…"
trap '' INT   # 转写阶段忽略多余的 Ctrl+C
.venv/bin/python coach/transcribe.py "$session"
.venv/bin/python coach/report.py "$session"
echo "复盘页: $session/一页复盘.html"
[ -n "${NO_OPEN:-}" ] || open -a "ego lite" "$session/一页复盘.html"
