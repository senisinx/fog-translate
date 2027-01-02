# Fog Translate

[English](README.md) · [Deutsch](README.de.md) · [Italiano](README.it.md) · [Русский](README.ru.md) · **简体中文** · [日本語](README.ja.md) · [한국어](README.ko.md)

Fog Translate 在你游戏时翻译 Dead by Daylight 的聊天。你只需标记一次聊天区域，之后其他语言的新消息就会译好，显示在聊天正上方的小窗口中。适用于 Windows；程序免费，也不需要注册它自己的账号。

**[下载最新版本](https://github.com/senisinx/fog-translate/releases/latest)** · [网站](https://fogforge.app/translate/) · [手册（英文）](docs/MANUAL.md)

> **非官方粉丝工具，使用风险自负。** Fog Translate 与 Behaviour Interactive、Epic Games（Easy Anti-Cheat）以及各翻译服务的提供商没有任何关联，也 **未经其认可**。 **不保证不会受到警告或封禁。** 本程序不提供任何担保，也不承担责任；使用条款见 [`LICENSE`](LICENSE)（保留所有权利，[中文译文](installer/terms/terms_zh.txt)）。它读取什么、不做什么，见 [公平游戏](#公平游戏)。

*本页为译文。如有出入，以 [英文版](README.md) 为准。*

## 功能

- **能读各种文字：** 西里尔文、韩文、日文、中文、带重音符号的拉丁文等，并自动识别语言。
- **可译成 13 种语言：** 德语、英语、法语、西班牙语、意大利语、葡萄牙语、波兰语、俄语、土耳其语、荷兰语、简体中文、日语和韩语。
- **不妨碍游戏：** 鼠标点击会穿过译文直达游戏，译文会随聊天一起消失。
- **服务任选：** 使用你自己的 API 密钥连接 Claude、Gemini 或 ChatGPT，或在自己的电脑上使用 Ollama。

程序界面提供英语、德语、意大利语、俄语、中文、日语和韩语。它独立于 [Fog Scout](https://github.com/senisinx/fog-scout) 运行，也可以同时使用。

## 安装

1. 从 [最新版本](https://github.com/senisinx/fog-translate/releases/latest) 下载 `FogTranslate-Setup-<版本>.exe`。
2. 运行该文件。安装程序没有签名，因此 Windows SmartScreen 可能会发出警告：“更多信息” → “仍要运行”。请只对从本页面下载的文件这样做；你可以先 [检查下载的文件](SECURITY.md#check-a-download--download-prüfen)。不需要管理员权限。
3. 接受使用条款。首次启动时，设置向导会帮助你选择服务并填写 API 密钥。

启动后，Fog Translate 会向 GitHub 查询新版本；在默认设置下，只有经你同意才会安装（“选项”）。

## 第一步

1. 选择服务和你想阅读的语言，输入 API 密钥并确认提示。
2. 在能看到聊天的大厅中打开 Dead by Daylight，点击“标记聊天区域”。用方框框住整个聊天，包括输入行（英文版游戏中为 “Enter text…”），并比最长的一行稍宽一些。
3. 点击“保存”。之后翻译会自动开始，否则请点击“开始”。

`Ctrl+Alt+T` 可隐藏或重新显示译文。需要时，Fog Translate 会用对方的语言建议回复；点击或按 `Ctrl+Shift+1`、`2` 或 `3` 可复制其中一条。

## 服务与费用

| 服务 | 你需要什么 | 费用 |
|---|---|---|
| **Claude** (Anthropic) | [API 密钥](https://console.anthropic.com) | 每次请求只需一美分的几分之一（Haiku），约 0.5–1 美分（Opus） |
| **Gemini** (Google) | [API 密钥](https://aistudio.google.com/apikey)，所属 Google 项目须 [已启用结算](https://aistudio.google.com/billing)；年满 18 岁 | 每次请求通常不到 1 美分（Flash） |
| **ChatGPT** (OpenAI) | 有余额的 [API 密钥](https://platform.openai.com/api-keys)；ChatGPT 订阅不包含此项 | 每次请求只需一美分的几分之一（GPT Luna） |
| **Ollama**（在你的电脑上） | [Ollama](https://ollama.com)、一个图像模型和合适的显卡 | 无 |

费用直接付给提供商；以上金额为估算。只有聊天发生变化时程序才会发送请求，每天最多 300 次。你可以更改这个每日上限。

## 系统要求

- Windows 10 或 11（64 位），Dead by Daylight 以窗口或“无边框窗口全屏”模式运行。
- 网络连接和 API 密钥，或者 Ollama。用 Ollama 运行 `qwen2.5vl:7b` 时，需要显存 8 GB 或以上的显卡。

## 常见问题

**我会因此被封禁吗？** 没有人能保证不会。决定权在 BHVR。如果你不想承担这种风险，请不要使用 Fog Translate。

**什么都没有翻译。** 窗口顶部的一行会说明缺少什么，点击“前往”即可到达相应位置。“显示上次截图”会显示最近发送的图片。如果文字被截断，请重新标记区域，并稍微放宽。

**译文总是正确的吗？** 不是。AI 模型可能读错或译错消息，所以不要只依赖译文，例如在你想举报某人的时候。

**观看我直播的人能看到译文吗？** 能，除非你勾选“在截图和录像中隐藏翻译”。

**我的数据在哪里？** 在 `%LOCALAPPDATA%\FogTranslate` 中。卸载程序（Windows 设置 → 应用）后该文件夹会保留，请手动删除。

## 公平游戏

**它不做什么：** 不向游戏发送任何输入，不在聊天中写入内容，不访问游戏进程或其内存，也不读取或更改游戏文件。

**它读取什么：** 你所标记区域的屏幕像素，以及窗口信息，用来找到游戏并判断聊天是否被其他窗口遮挡。

**规则怎么说：** 据我们所知，官方没有认可过任何翻译悬浮窗，Fog Translate 也未经认可。决定权在 Behaviour。遵守游戏规则是你自己的责任。

## 隐私

使用 Claude、Gemini 或 ChatGPT 时，标记区域的图片会发送给你选择的提供商。 **图片中可能有其他玩家的名字和消息**，而他们并不知情。使用 Ollama 时，图片留在你的电脑上。

Fog Translate 没有自己的服务器，没有账号、遥测或广告。它不保存图片、消息和译文。API 密钥由 Windows（DPAPI）加密保存。此外，程序会为更新而联网（GitHub）。详情（英文）：[`PRIVACY.md`](PRIVACY.md#privacy-policy--fog-translate)。

## 报告问题

- **错误和建议：** [提交 issue](https://github.com/senisinx/fog-translate/issues)。日志 `fogtranslate.log` 位于上述文件夹中；分享前请先查看，因为错误信息可能包含你的 Windows 用户名。
- **聊天图片** 会显示玩家名字。分享前请将其遮盖到无法辨认。
- **安全问题：** 请私下报告，见 [`SECURITY.md`](SECURITY.md)。

## 从源代码运行

面向开发者；其他人请使用安装程序。准备好 Python 3.12 至 3.14，克隆本仓库并运行 `start.bat`。它会建立自己的环境。`main` 分支是已发布的状态。如果更新中断且 `start.bat` 本身已损坏（没有任何反应或以错误结束），请在程序文件夹中运行 `.venv\Scripts\python.exe -I .git\fogtranslate-repair.py --repair`。如果仍无法解决或没有该文件，请重新克隆仓库；您的设置保存在别处，不会丢失。测试：`python -m pytest tests`。

## 许可

Copyright (c) 2026 senisinx。保留所有权利。你可以免费使用 Fog Translate，也可以免费分享 **未经修改** 的程序；最简单的方式是分享本页链接。修改程序或发布修改版需要书面许可，禁止出售。第三方组成部分适用各自的许可证：[`THIRD_PARTY.md`](THIRD_PARTY.md)。以 [`LICENSE`](LICENSE) 中的条款为准。

Dead by Daylight 是 Behaviour Interactive 的商标。
