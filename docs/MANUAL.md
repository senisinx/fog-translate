<img src="../assets/logo.png" alt="" width="96" align="right">

# Fog Translate – Manual

*Deutsch: [HANDBUCH.de.md](HANDBUCH.de.md) · Short version: [README](../README.md)*

Live translation of the **Dead by Daylight** chat. You mark the chat area once; whenever new lines appear there,
an AI model reads them (any script: Cyrillic, Korean, Japanese, Chinese, Latin with accents …), detects the
language and translates them. The translation appears in a small click-through window right above the chat.

A standalone program, independent of [Fog Scout](https://github.com/senisinx/fog-scout) – both can run side by
side. Unofficial fan tool, not affiliated with Behaviour Interactive.

## How it works

1. **Mark chat area** takes a still picture of the DBD window; you drag a box around the chat and click **Save**.
   The area is stored relative to the game window, so it survives another window size.
2. After **Start**, the program looks at that area twice a second (screen pixels only). Once the area is marked and
   the service is set up, it starts by itself when it opens ("Start automatically …", can be switched off).
3. It compares only the **text** in the area (bright, sharp strokes on the dark chat panel), so the moving lobby
   behind the chat does not count. When the text has changed, the picture of the area is sent to the chosen
   service – at most every 2 s (Gemini: 6.5 s) and at most 300 times a day (set in the window: "Daily limit", 10–5000; after that it pauses until midnight).
4. The service reads every message, joins wrapped lines, detects the language and translates it into your target
   language, returning name, original, language and translation.
   When the chat moves fast, the program keeps intermediate pictures and sends them stacked with the next request,
   so messages that already scrolled out of the area are not lost. If the area shows no chat lines (chat closed, the
   game behind it, since 1.0 also anything without the chat's "Enter text…" line), nothing is sent; if the service reads no message at all in a picture, the program waits before
   the next request (15 s, then twice as long each time, 5 min at most; since 1.0 only until the chat opens or the area is marked again).
   Since 1.0 a message that arrives during this pause is kept until the next request, also when a match begins meanwhile. If the
   text nothing was read in is still there, it is sent once more, larger and with the whole area; that counts in the daily limit.
   In a small game window (less than 1440 pixels high) the picture is enlarged before it is sent.
5. Messages already shown are recognised and not shown again; a better reading of a message replaces the old one.
6. Foreign messages appear in the overlay above the chat (language, name, translation, original in small print)
   and in the list in the main window. The overlay fades after 25 s without anything new.

## What it does – and what it doesn't

- Reads **only screen pixels** of the marked area (like OBS or Discord screen sharing). Only while
  no other window covers the chat – since 0.13 also with DBD in front (a notification, a window kept on top).
  Reading in the background can be turned off.
- **No input to the game**, no access to the game process, no game files. It never writes into the chat.
- The translation window is visible in screenshots and recordings; tick "Hide the translation in screenshots and
  recordings" if you don't want that. The program never reads its own translations.
- **Internet:** only the chosen service (see below). Sent are the picture of the marked area – **it can show other
  players' names and messages** – and the target language.
- API keys are stored encrypted with Windows DPAPI, never in plain text and never in the log.
  Spaces and line breaks in a pasted key do not matter. For an error, the log names only its kind and place.
  "Delete" on the "Service" tab removes the key of the chosen service again (since 1.0).

## Services

**Model: "Automatic" (default, since 0.14).** The program asks the chosen service which models it has right now and takes
the right one: the newest Haiku for Claude, the newest Flash for Gemini, the newest GPT Luna for ChatGPT, an installed vision model for Ollama. If a
model is gone – also one you picked yourself – it takes the next similar one and tells you which. "Load models" shows
every model the service offers. No picture is sent for the list.
If a model is overloaded or does not answer (since 0.15.1), another one steps in for ten minutes with "Automatic" – never
a dearer one. If Claude, Gemini or ChatGPT has no equally cheap model left, the program stops and warns you (since 1.0)
instead of taking a dearer one; then you choose. ChatGPT needs API credit, which is separate from a ChatGPT subscription.

**Gemini only with billing (since 1.0).** Google asks for the paid service and an age of 18 or older for users in the EEA,
Switzerland and the UK. Fog Translate asks everybody for both and does not ask for your country. If you have used Gemini
before, you confirm this once again; until then no request goes to Google, and your key stays stored. The program cannot
tell whether billing is active.

**Gemini without storing in the project (since 1.0).** For Google projects created since 26 October 2026, Google otherwise stores
requests and answers in the project for up to 55 days. Fog Translate asks it not to with every translation (`store: false`). If
Google does not accept this, the translation stops and says so. Google's checks for abuse are not affected (see `PRIVACY.md`).

Fastest are **Claude Haiku** and **Gemini Flash-Lite**; Claude Opus reads difficult scripts most
reliably but takes longer.

| Service | What you need | Cost | Data |
|---|---|---|---|
| **Claude** (Anthropic) | API key from https://console.anthropic.com | roughly 0.5–1 cent per request (Opus), Haiku a fraction of that | sent to Anthropic |
| **Gemini** (Google) | API key from https://aistudio.google.com/apikey of a Google project with [active billing](https://aistudio.google.com/billing); 18 or older | usually less than a cent per request (Flash) | sent to Google |
| **ChatGPT** (OpenAI, since 0.14) | API key with credit from https://platform.openai.com/api-keys – a ChatGPT subscription does not include the API | a fraction of a cent per request (GPT Luna) | sent to OpenAI |
| **Ollama** (local) | [Ollama](https://ollama.com) + a vision model, e.g. `ollama pull qwen2.5vl:7b` (6.0 GB download, GPU with 8 GB+) or `gemma3:4b` (3.4 GB) | free | stays on your PC |

With Ollama the program only talks to `127.0.0.1` (port configurable, default 11434), never through a proxy –
the picture never leaves your PC. "Load models" fills
the list with your installed models; Ollama's cloud models are left out.

The setup assistant says how far Ollama is and what is next (since 1.1): if it does not answer, the link to ollama.com; if it has
no vision model yet, the command to copy (downloads: `qwen2.5vl:7b` 6.0 GB, `gemma3:12b` 8.2 GB, `qwen2.5vl:3b` 3.2 GB,
`gemma3:4b` 3.4 GB); then the name of the model it found. "Check again" looks again.
If the model set in the program cannot read pictures, one click changes it to "Automatic". Fog Translate itself downloads, installs
and starts nothing of it, and looking does not count as a request.

Since 0.12 the program talks to Claude directly (without the Anthropic SDK): 16 fewer packages, a faster start.
When everybody types at once, several chat pictures go into one request side by side in columns instead of one
long strip – so the text stays large enough to read. "Test service" also counts as a request in the assistant.

Since 0.16 (taken over from Fog Scout): a second start – such as a click on the shortcut while the program sits in the
notification area – shows the open program's window instead of starting another one. If another program is holding
`settings.json`, it is no longer overwritten with the defaults; a damaged one is kept as `settings.json.broken`. In
narrow windows "Service" puts model and target language one below the other; "Options" can be scrolled sideways.

Since 1.0 the program sends only while the chat is really open. Before, it often took perk icons in a match for text,
spent requests on them and then paused just when the chat opened. Now it recognises the chat's entry line and, on
screens wider than 16:9, the black bar beside the picture of a match. It learns where the line is from the first chat it
reads; until then it works as before, except that nothing is sent while the black bar is there. So the box should
include the "Enter text…" line. Only four numbers per place are stored, never a picture. After "Mark chat area" or with
another window size it learns again.

Since 1.1 marking the area again always forgets the learnt places, also when the box is the same. And text that
stands still for a few seconds goes out without the line, as long as the narrow strip beside the 16:9 picture is lit
(the sign that no match is running) – such an attempt at most every 30 seconds. This helps on screens wider than 16:9
whose marked area reaches that strip; on 16:9, in a very dark lobby or with a box beside the strip such text still
waits up to 15 minutes. Before, messages could wait that long whenever the input line lay right at the edge of the
box. Leave a little room below the input line when you mark the area.

## Installing

**Easy:** download `FogTranslate-Setup-<version>.exe` from
[Releases](https://github.com/senisinx/fog-translate/releases/latest) and run it – no admin rights, no Python
needed. The setup is not signed: Windows SmartScreen asks on the first start (More info → Run anyway). Updates:
**Check for updates** shows a new version, **Download update** fetches the setup and checks its SHA-256,
**Install and restart** installs it and starts again – settings and keys stay. The window comes in English,
German, Italian, Russian, Chinese (Simplified), Japanese and Korean ("Language", default: as Windows, else English) and in a
light or dark look ("Appearance"); the setup itself speaks these languages too and shows the terms of use in
the chosen language (translations for convenience; the English text in `LICENSE` is the one that applies).

**From source:**

1. Install Python 3.12–3.14 from python.org.
2. Download this repository (green **Code** button → **Download ZIP**, or `git clone`) and double-click
   `start.bat` (the first start installs the packages; every version is pinned and checked by SHA-256).
3. At the first start the **setup assistant** walks through service, API key (with a test) and the notice – later
   any time via "Setup assistant". The key is never asked for by the installer, only in the program, where it is
   stored encrypted at once. While the assistant is open, the main window cannot be used.
4. Open DBD (lobby with the chat visible), **Mark chat area**: drag a box around the whole chat (a little wider
   than the longest line), **Save** – it then starts by itself (otherwise **Start**).

Test without the game: `.venv\Scripts\python -m fogtranslate --test chat.png [--service gemini]` translates one
picture once. The rules
are those of "Test service": the notice must be confirmed in the program, the test counts towards the daily limit, and
Fog Translate must not be running. When the settings cannot be saved, nothing is sent. Keys can also come from `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` or `OPENAI_API_KEY`.

**Which state you get:** a **release** is a finished version with setup and checksum – the right one for almost
everybody. It is only made by hand, from `main`, and only when the tests of exactly that state have passed. The branch
**`main`** is the approved state the releases come from; `git clone` and the ZIP give you that one, and it may be a little
ahead of the latest release. **`develop`** is reviewed work that is not approved yet; it reaches `main` with the next
release. An urgent repair may go there directly. Only a folder on `main` is updated.

## Using it

- **Window** (new in 0.13): the sidebar has the three pages **Translations** (the translated messages with language
  and time), **Service** (service, model, target language, key, notice, daily limit, test) and **Options**
  (translation window, behaviour, language, appearance), below them usage, assistant and updates. The top says what
  the program is doing (dot: grey = stopped, green = reading, yellow = waiting, red = error), the bottom names the
  next step – if something is missing, **Show me** leads to it. The button whose turn it is is orange.
- **Show last capture** opens exactly the picture that was sent last, beside the messages.
- **Start** leads to the missing step instead of ending in an error: without the confirmed notice or a key it shows
  where to add it, without a marked area it opens the marking and starts afterwards. A key typed but not saved yet
  is taken along (Enter in the field saves it too).
- **Target language:** German, English, French, Spanish, Italian, Portuguese, Polish, Russian, Turkish, Dutch,
  Chinese (Simplified), Japanese, Korean. Messages in any language and script are read.
- **Test service** checks key, model and service with a made-up sample chat and shows the answer time. At the daily limit it sends nothing.
- **Overlay:** text size and display time are on "Options"; **Preview** shows a sample translation for a few
  seconds where the real ones appear (in the middle of the screen without the game) – also when the text size
  changes. Nothing is read or sent for it. The translations sit right above the chat; **Choose
  position** sets another place on a still picture of the game (drag a box, the translations start at its top
  left corner; not on the chat itself), **Reset position** puts them back. The window cannot be dragged with the
  mouse: it lets every click through to the game, except on a suggested answer. **Ctrl+Alt+T** hides and shows the translations
  (also from the tray icon).
- **Suggest answers** (on "Options", off at first): below the translations stand three short answers to the newest
  message in another language, in that language, with their meaning beside or below them. A click on one or **Ctrl+Shift+1**, **2** or **3** copies it, and the game stays in front; you
  paste (Ctrl+V) and send it yourself, the program never types anything into the game. The keys belong to Fog Translate
  only while answers are on screen. On "Options" they can be changed to Ctrl+Alt (then AltGr+1, 2 and 3 write nothing meanwhile) or switched off; when another program
  holds them, the line over the answers does not name them. On "Translations" the answers also stand with older messages,
  each with **Copy**. Only the three newest foreign messages get suggestions, never system lines, "gg" or your own
  language. An answer you copied and sent gets none itself. Without enough room above and below the chat, older
  translations are left out so that the chat stays free, and if that is not enough, the answers, too. The translation does not wait for the answers: a
  second request to the same service fetches them, with the text of the messages only, without the senders' names. It counts toward the daily limit, and together a new
  message costs about 1.5 to 2.5 times as much (estimated). With Gemini the answers follow a few seconds later because of the distance between two requests, and messages to translate go first. Small Ollama models do not always give usable answers; the translation
  stays all the same. Read the meaning before you send something: an AI writes these answers.
- **Only with the chat:** translations are on screen only while the marked area shows the chat. When it goes away
  (match, a menu without chat, another window over it, DBD minimised) they are gone after about a second and come
  back with the chat. Can be switched off: "Show translations only while the chat is visible".
- **Tray icon:** show window, start/stop, hide/show translations, quit. With "Keep running in the tray when I close
  the window" the program keeps translating after you close the window.
- The strip above the messages shows whether the game was found and how long the last answer took.

## Updates

**Check for updates** (bottom right) – the program asks GitHub. The result is in the status
line at the top; when there is nothing new, the button itself says "Up to date" (or "Check failed") for a moment.

- Installed with `git clone`: shows whether there is something new; **Update and restart** fetches it (only if
  nothing in the folder was changed) and restarts. `start.bat` installs changed packages automatically. A clone
  under the old GitHub account name is switched to `github.com/senisinx/fog-translate` on the way.
  What gets installed is exactly the state the check found; if the folder has changed since, everything stays as it is and
  the program says why – also when a file of your own is where the update brings a new one. If an update breaks off halfway
  (a file is open just then, the program is ended), the program brings the old state back as far as possible – mostly at
  once, or at the next start through `start.bat`. After a power cut that only works with what Windows had written to the
  disk by then. Where it is not certain that all files belong to one version, `start.bat` does not start the program, and
  the message says what to do (`git status`, `git stash -u`, a `.git\index.lock` that was left behind). What is yours is left
  alone as far as possible: taken back is what equals the update or, by the order of the files, can only come from it. In
  doubt a file stays, and the program says so, at the next update at the latest. Every file is looked at once more right
  before it is taken back. If you save a program file at that very moment, that change can still be lost. The lock of
  another git program is left alone.
- Installed from a ZIP: shows the new version number and opens the download page.
- Installed with the setup (.exe), since 0.15 as in Fog Scout: shortly after the start the program asks GitHub once for
  the latest release (without an answer up to three times more, after 1, 5 and 15 minutes). "Options" → **When there is an update** sets what happens then: **Show a pop-up** (default:
  "Install" downloads, checks and installs without another question, "Later" asks again at the next start), **Install
  automatically** (no click, at most one try per version, then the pop-up) or **Do not look for updates**. While Dead
  by Daylight is running, the pop-up and the installation wait. If `settings.json` is locked at the start, it does not
  look by itself (since 0.16) – your choice cannot be read then; the button still works.
- By hand it still takes three clicks on the same button. **Check for
  updates** asks only for the latest release of this repository. **Download update** fetches the setup from there
  (only `github.com/senisinx/fog-translate/releases/download/…`) into `%LOCALAPPDATA%\FogTranslate\update` and
  keeps it only if its SHA-256 matches the release's checksum. **Install and restart** checks the file once more,
  starts the setup and ends the program; the setup waits for that, installs without questions and starts the new
  version. If it breaks off, the old one starts again. If another program is using a program file, the setup stops
  before it changes anything (since 0.16).

Since 1.1 the window shows after an update what is new since the version you used before, in the window's language – at
every start until you click **Close**. It waits while Dead by Daylight is running, an area is being marked, or the assistant is open. The
texts come with the program ([`HISTORY.md`](../HISTORY.md)), nothing is fetched for them. Coming from a version before
1.1, the program can only tell whether 1.0 had already saved the settings: it then says "New since 1.0", else "New since
0.16", also after an older one.

## If something is wrong

- **Show last capture** shows exactly the picture that was sent last. If lines are cut off, mark the area again –
  a little wider than the chat.
- The status line says when the marked area shows no text.
- Log: `%LOCALAPPDATA%\FogTranslate\fogtranslate.log`, after a crash also `crash.txt`. Settings:
  `settings.json` in the same folder.

## License

Using the program and sharing it **unmodified** is allowed (best: share the link to this repository). **Modifying
it or publishing modified versions requires my written permission** – just ask in a GitHub issue. Unofficial fan
tool, use at your own risk. Details: [LICENSE](../LICENSE), libraries: [THIRD_PARTY.md](../THIRD_PARTY.md), privacy: [PRIVACY.md](../PRIVACY.md#privacy-policy--fog-translate).
