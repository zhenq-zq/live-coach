# Live Coach · 应答星语

**直播时，观众的问题自动整理，每题一份可以照着讲的提示。** Real-time question hints for live streams.

*A local macOS tool: it listens to a Douyin live room (audio and comments), merges similar viewer questions, and shows each one with a "host's answer" and an "AI answer" hint on one screen. It works on your own stream or any public room, and a recap after the stream helps with deliberate practice. The interface is in Chinese.*

<img src="docs/demo.gif" alt="演示：收听语音 → 总结留言 → 总结问题 → 输出提示 → 直播复盘" width="640">

完整演示视频（56 秒，带配乐，页面里的昵称和直播间信息已打码）：

https://github.com/user-attachments/assets/a0d1f4f7-92cd-40a8-abc8-a74d97024f51

（打不开可下载 [docs/demo.mp4](docs/demo.mp4)）

## 能做什么

- **收听语音**：直播语音在本机转成字幕（不联网），并区分说话人。
- **总结留言**：相近的观众问题合并，按提问人数排序，最新两题固定在最上面。
- **输出提示**：每题一张卡，分“主播回答”（只整理直播里已讲过的话，每句可在字幕里找到原话）和“AI 回答”（先判断观众真正想问什么，再顺着主播的结论讲得更专业）；“深度解析”给完整思路。
- **直播复盘**：播后汇总几人问、当时怎么答、建议的回答和后续选题，用于刻意练习。
- 可用于自己的直播，也可用于任何公开直播间：收集问题做选题研究，或对照别人的讲法练习。

## 安装

需要 macOS、[uv](https://docs.astral.sh/uv/)、ffmpeg、Node.js 20+，以及本机已登录的 [Claude Code](https://claude.com/claude-code) 命令行（`claude`）。

```sh
git clone https://github.com/zhenq-zq/live-coach.git && cd live-coach

# 1. 第三方弹幕采集器（MIT），放到 vendor/，不随本仓库分发
mkdir -p vendor && git clone https://github.com/xhynice/DouyinBarrage.git vendor/DouyinBarrage
git -C vendor/DouyinBarrage checkout 2c74499   # 本项目测试过的版本

# 2. 依赖和语音模型（约 1.4 GB）
uv sync --group asr
uv run --group asr python coach/fetch_models.py

# 3. 启动
./直播提示.command     # 或：uv run --group asr python coach/live.py --open
```

页面在 `http://127.0.0.1:8765`，粘贴直播间链接或房间号，点“开始”。播完点“停止”，全部关掉点“退出”。
详细说明见 [docs/实时提示.md](docs/实时提示.md) 和 [docs/使用说明.md](docs/使用说明.md)。

## 隐私与边界

- 只监听本机 `127.0.0.1`；不装后台服务，不开机自启，不登录任何账号，不在直播间发言。
- 发给模型的只有留言和像提问的字幕句子，且已去掉 @、昵称、7 位以上数字和联系方式；可在“更多设置”里关掉字幕。
- 语音识别和声纹在无网络的沙箱里运行；不勾“保存录音”就不保存任何音频。
- 识别和归类可能出错；AI 回答没有联网核实，涉及数据请自行确认。
- 请遵守平台规则和直播间主播的权益，只用于学习和研究。

## 致谢

弹幕采集使用 [xhynice/DouyinBarrage](https://github.com/xhynice/DouyinBarrage)（MIT）。

## 许可

MIT，见 [LICENSE](LICENSE)。
