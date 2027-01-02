# Fog Translate

**English** · [Deutsch](README.de.md) · [Italiano](README.it.md) · [Русский](README.ru.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

Fog Translate translates the Dead by Daylight chat while you play. You mark the chat once; new messages in other languages then appear translated in a small window right above it. For Windows, the program is free of charge and has no account of its own.

**[Download the latest release](https://github.com/senisinx/fog-translate/releases/latest)** · [Website](https://fogforge.app/translate/) · [Manual](docs/MANUAL.md)

> **Unofficial fan tool – use at your own risk.** Fog Translate is not affiliated with Behaviour Interactive, Epic Games (Easy Anti-Cheat) or the providers of the translation services and is **not approved** by them. There is **no guarantee against warnings or bans**. It comes without warranty and without liability; the terms of use are in [`LICENSE`](LICENSE) (all rights reserved). What it reads and what it does not do: [Fair play](#fair-play).

## What it does

- **Reads any script:** Cyrillic, Korean, Japanese, Chinese, Latin with accents and more. The language is detected by itself.
- **Translates into 13 languages:** German, English, French, Spanish, Italian, Portuguese, Polish, Russian, Turkish, Dutch, Chinese (Simplified), Japanese and Korean.
- **Stays out of the way:** your clicks go through the translations to the game, and they disappear with the chat.
- **Your choice of service:** Claude, Gemini or ChatGPT with your own API key, or Ollama on your own PC.

The program speaks English, German, Italian, Russian, Chinese, Japanese and Korean. It runs independently of [Fog Scout](https://github.com/senisinx/fog-scout), also side by side.

## Installation

1. Download `FogTranslate-Setup-<version>.exe` from the [latest release](https://github.com/senisinx/fog-translate/releases/latest).
2. Run it. The setup is not signed, so Windows SmartScreen may warn you: "More info" → "Run anyway". Only do this with a file from this page; you can [check the download](SECURITY.md#check-a-download--download-prüfen) first. Administrator rights are not needed.
3. Accept the terms of use. At the first start, the setup assistant helps you with the service and the API key.

After starting, Fog Translate asks GitHub for a new version and by default installs it only if you agree ("Options").

## First steps

1. Choose a service and the language you want to read. Enter the API key and confirm the notice.
2. Open Dead by Daylight in a lobby with the chat visible and click "Mark chat area". Drag a box around the whole chat, including its input line ("Enter text…" in the English game) and a little wider than the longest line.
3. Click "Save". The translation then starts by itself, otherwise click "Start".

`Ctrl+Alt+T` hides and shows the translations. If you like, Fog Translate suggests answers in their language; a click or `Ctrl+Shift+1`, `2` or `3` copies one.

## Services and costs

| Service | What you need | Cost |
|---|---|---|
| **Claude** (Anthropic) | [API key](https://console.anthropic.com) | a fraction of a cent per request (Haiku), about 0.5–1 cent (Opus) |
| **Gemini** (Google) | [API key](https://aistudio.google.com/apikey) of a Google project with [active billing](https://aistudio.google.com/billing); 18 or older | usually less than a cent per request (Flash) |
| **ChatGPT** (OpenAI) | [API key](https://platform.openai.com/api-keys) with credit; a ChatGPT subscription does not include it | a fraction of a cent per request (GPT Luna) |
| **Ollama** (on your PC) | [Ollama](https://ollama.com) with a vision model and a suitable graphics card | none |

You pay the provider directly; the amounts are estimates. The program sends a request only when the chat has changed, at most 300 a day. You can change this daily limit.

## Requirements

- Windows 10 or 11 (64-bit) and Dead by Daylight in a window or in "Windowed Fullscreen".
- An internet connection and an API key, or Ollama. For Ollama with `qwen2.5vl:7b`, a graphics card with 8 GB or more.

## Questions

**Can I get banned for this?** Nobody can promise that you will not. The decision is BHVR's. If you do not want that risk, do not use Fog Translate.

**Nothing is translated.** The line at the top of the window says what is missing, and "Show me" leads there. "Show last capture" shows the picture that was sent last. If lines are cut off, mark the area again, a little wider.

**Is the translation always right?** No. AI models can misread or mistranslate a message, so do not rely on a translation alone, for example when reporting someone.

**Can viewers of my stream see the translations?** Yes, unless you tick "Hide the translation in screenshots and recordings".

**Where is my data?** In `%LOCALAPPDATA%\FogTranslate`. Uninstalling (Windows Settings → Apps) leaves this folder; delete it by hand.

## Fair play

**What it does not do:** it sends no input to the game, writes nothing into the chat, does not access the game process or its memory, and does not read or change game files.

**What it reads:** the screen pixels of the area you marked, and window information, to find the game and to see whether another window covers the chat.

**What the rules say:** we know of no official approval for translation overlays, and Fog Translate is not approved. The decision is Behaviour's. Following the game's rules is your responsibility.

## Privacy

With Claude, Gemini or ChatGPT, a picture of the marked area goes to the provider you chose. **It can show other players' names and messages**, and they do not know about it. With Ollama the picture stays on your PC.

Fog Translate has no server of its own, no account, no telemetry and no advertising. It does not store pictures, messages or translations. API keys are stored encrypted with Windows (DPAPI). It also goes online for updates (GitHub). Details: [`PRIVACY.md`](PRIVACY.md#privacy-policy--fog-translate).

## Report a problem

- **Bugs and ideas:** [open an issue](https://github.com/senisinx/fog-translate/issues). The log `fogtranslate.log` is in the folder named above; look through it before you share it, because error messages can contain your Windows user name.
- **Pictures of the chat** show player names. Make them unreadable before you share them.
- **Security problems:** please report them privately, see [`SECURITY.md`](SECURITY.md).

## Running it from source

For developers; everyone else should use the setup. With Python 3.12 to 3.14, clone the repository and run `start.bat`. It sets up its own environment. The branch `main` is the released state. If an update broke off and `start.bat` itself is damaged (it does nothing or ends with an error), run `.venv\Scripts\python.exe -I .git\fogtranslate-repair.py --repair` in the program folder. If that does not help or there is no such file, clone the repository again; your settings are kept elsewhere and stay. Tests: `python -m pytest tests`.

## License

Copyright (c) 2026 senisinx. All rights reserved. You may use Fog Translate and share it **unmodified**, both free of charge; the easiest way is the link to this page. Modifying it or publishing modified versions needs written permission, and selling it is not permitted. Third-party parts have their own licenses: [`THIRD_PARTY.md`](THIRD_PARTY.md). The terms in [`LICENSE`](LICENSE) apply.

Dead by Daylight is a trademark of Behaviour Interactive.
