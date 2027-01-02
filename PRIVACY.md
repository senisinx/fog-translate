# Datenschutzerklärung – Fog Translate

*English version below.*

Fog Translate ist ein Programm für Windows mit öffentlich einsehbarem Quelltext (Nutzungsbedingungen: `LICENSE`), das auf deinem PC läuft. Es gibt keinen Server des Programms, kein Konto, keine Telemetrie und keine Werbung; der Autor erhält keine Daten. Zum Übersetzen schickt es ein Bild des Chats an den Dienst, den du auswählst. Mit Ollama bleibt das Bild auf deinem PC.

## Was das Programm sendet

| Funktion | Wohin | Was | Wann |
|---|---|---|---|
| Übersetzen mit Claude | Anthropic (`api.anthropic.com`) | Das Bild des markierten Bereichs, die Zielsprache, eine feste Anweisung und dein API-Key. **Das Bild kann Namen und Nachrichten anderer Spieler zeigen** | Nur nach deiner Bestätigung des Hinweises und nur, während die Übersetzung läuft und der Bereich nach neuem Chat-Text aussieht. Das erkennt das Programm am Bild; irrt es sich, geht mit, was dort gerade zu sehen ist |
| Übersetzen mit Gemini | Google (`generativelanguage.googleapis.com`) | Dasselbe, mit der Angabe, Anfrage und Antwort nicht in deinem Google-Projekt zu speichern (`store: false`, seit 1.0) | Ebenso; vor der Bestätigung (Abrechnung, ab 18 Jahren) geht gar keine Anfrage an Google |
| Übersetzen mit ChatGPT | OpenAI (`api.openai.com`) | Dasselbe, mit der Angabe, die Antwort nicht zu speichern (`store: false`) | Wie bei Claude |
| Übersetzen mit Ollama | Nur `127.0.0.1` (dein eigener PC), nie über einen Proxy | Das Bild, die Zielsprache und die Anweisung. Modelle, die Ollama in der Cloud ausführt, bietet das Programm nicht an | Während die Übersetzung läuft |
| Modell-Liste | Der gewählte Dienst | Nur dein API-Key, kein Bild | Vor der ersten Übersetzung nach jedem Start der Übersetzung, vor „Dienst testen“, wenn ein Modell wegfällt, und auf „Modelle laden“ |
| „Dienst testen“ | Der gewählte Dienst | Ein erfundener Beispiel-Chat statt deines Bildschirms, sonst wie beim Übersetzen. Beim Aufruf mit `--test BILD` das Bild, das du angibst | Nur auf Klick oder Aufruf |
| Updates (installiertes Programm) | GitHub (`api.github.com`, Downloads von `github.com` und dessen Speicher-Host) | Nur die Anfrage selbst mit der Kennung `FogTranslate-updater` | Kurz nach dem Start (ohne Antwort bis zu drei weitere Versuche; abschaltbar: „Nicht nach Updates suchen“) und auf Klick. Das Setup wird erst nach deinem Klick geladen, mit „Automatisch installieren“ ohne Klick |
| Updates (Start über `start.bat`) | GitHub (`github.com` oder `raw.githubusercontent.com`), Pakete von `pypi.org` | `git fetch` oder das Lesen der Versionsnummer; Download der Pakete | Updates nur auf Klick, Pakete beim ersten Start und wenn sie sich geändert haben |

„Antworten vorschlagen“ (Optionen, anfangs aus) schickt nach einer Übersetzung mit neuen fremdsprachigen Nachrichten eine zweite Anfrage an denselben Dienst. Darin stehen der Text von bis zu drei dieser Nachrichten, deren Sprache, die Zielsprache und eine feste Anweisung, dazu dein API-Key. Das Bild und die Namen der Absender gehen nicht mit; nennt jemand im Text einen Namen, steht er darin. Bei Gemini und ChatGPT gilt auch hier `store: false`, bei Ollama bleibt alles auf deinem PC. Die Anfrage zählt zum Tageslimit. Die Vorschläge stehen nur im Arbeitsspeicher. Kopierst du einen, liegt er in der Zwischenablage von Windows, auch in deren Verlauf oder in der Cloud, wenn du das in Windows eingeschaltet hast. Was schon in der Zwischenablage ist, liest das Programm nicht.

Jeder dieser Dienste sieht dabei, wie bei jeder Internetverbindung, deine IP-Adresse. Die Anfragen an Claude, Gemini und ChatGPT laufen über **deinen eigenen API-Key und dein Konto** dort. Was der Anbieter mit den Daten macht und wie lange er sie aufbewahrt, bestimmen seine Bedingungen:

- Anthropic: <https://www.anthropic.com/legal/privacy>
- Google: <https://policies.google.com/privacy> und die Bedingungen der Gemini API <https://aistudio.google.com/docs/terms>. `store: false` betrifft nur die Speicherung in deinem Projekt; zur Missbrauchsprüfung bewahrt Google Anfragen und Antworten getrennt davon 55 Tage auf: <https://aistudio.google.com/docs/usage-policies>
- OpenAI: <https://openai.com/policies/privacy-policy/>
- GitHub: <https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement>

## Was auf deinem PC gespeichert wird

Einstellungen, Keys und Logs liegen in `%LOCALAPPDATA%\FogTranslate`:

- **`settings.json`**: deine Einstellungen, der markierte Bereich und die gelernte Stelle der Chat-Eingabezeile (nur Zahlen), deine Bestätigungen, die Version, deren Neuigkeiten du zuletzt geschlossen hast (seit 1.1), die Zahl der Anfragen je Tag (laufender Monat) und die geschätzten Kosten je Monat (höchstens zwölf Monate).
- **API-Keys** stehen in dieser Datei nur verschlüsselt mit der Windows-Datenschutz-API (DPAPI, an dein Windows-Konto gebunden). Ist sie nicht verfügbar, gilt der Key nur bis zum Beenden und wird nicht gespeichert. Einen Key aus `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` oder `OPENAI_API_KEY` liest das Programm nur, es speichert ihn nicht.
- **`fogtranslate.log`**: Zeiten, Programmversion, Dienst und Modell, Lage des Spielfensters, Zahl der gelesenen Nachrichten und Fehler. Keine Chat-Texte, keine Spielernamen, keine Keys. Fehlermeldungen können Dateipfade und damit deinen Windows-Benutzernamen enthalten: sieh das Log durch, bevor du es weitergibst.
- **`crash.txt`**: nur nach einem Absturz gefüllt, mit den Stellen im Programmcode.
- **`settings.json.broken`**: eine Kopie, falls die Einstellungen einmal nicht lesbar waren.
- **`settings.lock`** (seit 1.1): eine leere Datei, damit nur ein Fog Translate zugleich die Einstellungen schreibt. Sie bleibt liegen.
- **`update\`**: das geladene Setup, bis es beim nächsten Start gelöscht wird.

Nur bei einer Installation mit `git clone` oder als ZIP (Start über `start.bat`) liegen dazu im Programmordner, ohne dass etwas davon gesendet wird:

- **`.git\fogtranslate-update.json`** (Merker): nur während eines Updates und nach einem abgebrochenen, bis der Ordner wieder ganz ist. Darin stehen die alte und die neue Version (Commit-IDs) und die Namen von Dateien und Ordnern, die das Update neu bringt: welche davon schon da waren und welche Ordner noch fehlten. Keine Inhalte.
- **`.git\fogtranslate.lock`** und **`.venv\fogtranslate.lock`** (als ZIP nur die zweite): leere Dateien, damit nur ein Update oder eine Paket-Installation zugleich läuft. Sie bleiben liegen.
- **`.venv\requirements.sha256`**: die Prüfsumme der installierten Paketliste, während der Installation mit der Endung `.new`. Die Datei mit `.new` kann nach einem Abbruch oder bei gesperrter Datei liegen bleiben, bis wieder Pakete installiert werden.
- **`.git\fogtranslate-repair.py`**: eine Kopie des Updaters, mit der `start.bat` ein abgebrochenes Update zurücknimmt. Sie verschwindet normalerweise zusammen mit dem Merker. Bricht das Update ab oder ist die Datei gerade gesperrt, kann sie bis zum nächsten Update liegen bleiben.
- **Zwischendateien des Updates**: `.git\index.lock` (die Sperre von git, mit dem Text „Fog Translate update“), `.git\fogtranslate-git.run` (leer), `.git\fogtranslate-index` mit den Endungen `.lock`, `.mark` und `.file` (eine Kopie der Dateiliste von git und kurz eine einzelne Programmdatei) und `.git\fogtranslate-update.json.tmp`. Sie verschwinden normalerweise mit dem Ende des Updates. Nach einem Abbruch oder bei gesperrter Datei können sie liegen bleiben, meist bis zum nächsten Start oder Update.

**Nie gespeichert** werden Bilder des Chats, Nachrichten, Namen und Übersetzungen. Sie sind nur im Arbeitsspeicher und mit dem Beenden weg.

## Löschen

- Beende das Programm und lösche den Ordner `%LOCALAPPDATA%\FogTranslate`. Damit sind Einstellungen, Keys und Log weg.
- Nur einen API-Key löschst du im Reiter „Dienst“ mit „Löschen“, je Dienst. Eine laufende Übersetzung hält dabei an, und das Programm schickt keine weitere Anfrage mit diesem Key.
- Gibt es die Datei `settings.json.broken`, können darin noch ältere Keys stehen, ebenfalls verschlüsselt. Lösche sie von Hand.
- Das Deinstallieren entfernt das Programm, lässt diesen Ordner aber stehen.
- Die Dateien des Updates gehen mit dem Programmordner. Lösche sie nicht einzeln: Ohne den Merker startet das Programm auch mit gemischten Dateien. Bleibt etwas liegen, hilft „Nach Updates suchen“ oder die Anleitung in der Meldung.
- Beim Anbieter bleibt ein gelöschter Key gültig, bis du ihn dort sperrst. Was schon dort ist, löschst du über dein Konto beim Anbieter.

## Andere Spieler, Streams und Aufnahmen

Andere Spieler wissen nicht, dass ihre Namen und Nachrichten an einen KI-Dienst gehen. Wer das nicht möchte, nimmt Ollama. **Wenn du streamst oder aufnimmst**, können die Übersetzungen mit den Namen und Nachrichten anderer auch im Bild sein: „Übersetzung in Screenshots und Aufnahmen ausblenden“ blendet sie dort aus. Für die Veröffentlichung bist du verantwortlich.

## Kontakt

Fragen und Hinweise: über die Issues dieses Repositorys (<https://github.com/senisinx/fog-translate/issues>). Issues sind öffentlich – schreib keine Keys und keine persönlichen Daten hinein.

---

# Privacy Policy – Fog Translate

Fog Translate is a program for Windows with publicly viewable source code (terms of use: `LICENSE`) that runs on your PC. The program has no server, no account, no telemetry and no advertising; the author receives no data. To translate, it sends a picture of the chat to the service you choose. With Ollama the picture stays on your PC.

## What the program sends

| Feature | Where to | What | When |
|---|---|---|---|
| Translating with Claude | Anthropic (`api.anthropic.com`) | The picture of the marked area, the target language, a fixed instruction and your API key. **The picture can show other players' names and messages** | Only after you confirmed the notice, and only while the translation runs and the area looks like new chat text. The program tells this from the picture; when it is wrong, whatever is seen there goes along |
| Translating with Gemini | Google (`generativelanguage.googleapis.com`) | The same, asking not to store request and answer in your Google project (`store: false`, since 1.0) | Likewise; before the confirmation (billing, 18 or older) no request goes to Google at all |
| Translating with ChatGPT | OpenAI (`api.openai.com`) | The same, asking not to store the answer (`store: false`) | As with Claude |
| Translating with Ollama | Only `127.0.0.1` (your own PC), never through a proxy | The picture, the target language and the instruction. Models that Ollama runs in the cloud are not offered | While the translation runs |
| List of models | The chosen service | Your API key only, no picture | Before the first translation each time translating starts, before "Test service", when a model is gone, and on "Load models" |
| "Test service" | The chosen service | A made-up sample chat instead of your screen, otherwise as for translating. When called with `--test PICTURE`, the picture you name | Only on your click or call |
| Updates (installed program) | GitHub (`api.github.com`, downloads from `github.com` and its storage host) | Only the request itself, with the name `FogTranslate-updater` | Shortly after the start (without an answer up to three more tries; can be switched off: "Do not look for updates") and on your click. The setup is downloaded only after your click, with "Install automatically" without one |
| Updates (started with `start.bat`) | GitHub (`github.com` or `raw.githubusercontent.com`), packages from `pypi.org` | `git fetch` or reading the version number; download of the packages | Updates only on your click, packages at the first start and when they changed |

"Suggest answers" (Options, off at first) sends a second request to the same service after a translation with new messages in another language. It holds the text of up to three of these messages, their language, the target language and a fixed instruction, with your API key. The picture and the senders' names do not go along; a name someone wrote in the text is part of it. With Gemini and ChatGPT `store: false` holds here, too, and with Ollama everything stays on your PC. The request counts toward the daily limit. The suggestions are in memory only. When you copy one, it is in the Windows clipboard, also in its history or in the cloud if you switched that on in Windows. What is in the clipboard already is never read.

As with every internet connection, each of these services sees your IP address. Requests to Claude, Gemini and ChatGPT use **your own API key and your account** there. What the provider does with the data and how long it keeps them is set by its terms:

- Anthropic: <https://www.anthropic.com/legal/privacy>
- Google: <https://policies.google.com/privacy> and the terms of the Gemini API <https://aistudio.google.com/docs/terms>. `store: false` is only about storing in your project; to detect abuse, Google separately keeps requests and answers for 55 days: <https://aistudio.google.com/docs/usage-policies>
- OpenAI: <https://openai.com/policies/privacy-policy/>
- GitHub: <https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement>

## What is stored on your PC

Settings, keys and logs are in `%LOCALAPPDATA%\FogTranslate`:

- **`settings.json`**: your settings, the marked area and the learnt place of the chat's entry line (numbers only), your confirmations, the version whose news you closed last (since 1.1), the number of requests per day (current month) and the estimated cost per month (twelve months at most).
- **API keys** are in this file only encrypted with the Windows Data Protection API (DPAPI, bound to your Windows account). When it is not available, a key only lasts until you quit and is not stored. A key from `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` or `OPENAI_API_KEY` is only read, never stored.
- **`fogtranslate.log`**: times, program version, service and model, position of the game window, number of messages read, and errors. No chat texts, no player names, no keys. Error messages can contain file paths and with them your Windows user name: look through the log before you pass it on.
- **`crash.txt`**: filled only after a crash, with the places in the program code.
- **`settings.json.broken`**: a copy, if the settings could not be read once.
- **`settings.lock`** (since 1.1): an empty file, so that only one Fog Translate writes the settings at a time. It stays.
- **`update\`**: the downloaded setup, until it is deleted at the next start.

Only with an installation by `git clone` or from the ZIP (started with `start.bat`) there are also these in the program folder; nothing of them is sent:

- **`.git\fogtranslate-update.json`** (note): only during an update and after one that broke off, until the folder is whole again. It holds the old and the new version (commit ids) and the names of files and folders the update brings: which of them were there already and which folders were missing. No contents.
- **`.git\fogtranslate.lock`** and **`.venv\fogtranslate.lock`** (ZIP: only the second): empty files, so that only one update or installation of packages runs at a time. They stay.
- **`.venv\requirements.sha256`**: the checksum of the installed list of packages, with the ending `.new` during the installation. The file with `.new` can stay after an installation that broke off, or when it is locked, until packages are installed again.
- **`.git\fogtranslate-repair.py`**: a copy of the updater, with which `start.bat` takes back an update that broke off. It normally goes together with the note. If the update breaks off or the file is locked just then, it can stay until the next update.
- **Files in between of the update**: `.git\index.lock` (git's lock, with the text "Fog Translate update"), `.git\fogtranslate-git.run` (empty), `.git\fogtranslate-index` with the endings `.lock`, `.mark` and `.file` (a copy of git's list of files and, for a moment, a single program file) and `.git\fogtranslate-update.json.tmp`. They normally go when the update ends. After one that broke off, or when a file is locked, they can stay, mostly until the next start or update.

**Never stored** are pictures of the chat, messages, names and translations. They are in memory only and gone when you quit.

## Deleting

- Quit the program and delete the folder `%LOCALAPPDATA%\FogTranslate`. Settings, keys and log are gone with it.
- To delete only an API key, use "Delete" on the "Service" tab, for each service. A running translation stops, and the program sends no further request with that key.
- If there is a file `settings.json.broken`, older keys may still be in it, encrypted as well. Delete it by hand.
- Uninstalling removes the program but keeps this folder.
- The files of the update go with the program folder. Do not delete them one by one: without the note the program starts from mixed files too. If something stays, "Check for updates" or the instructions in the message help.
- At the provider a deleted key stays valid until you revoke it there. What is already there you delete through your account at the provider.

## Other players, streams and recordings

Other players do not know that their names and messages go to an AI service. If you do not want that, use Ollama. **When you stream or record**, the translations with other people's names and messages can be in the picture too: "Hide the translation in screenshots and recordings" leaves them out there. You are responsible for what you publish.

## Contact

Questions and remarks: through the issues of this repository (<https://github.com/senisinx/fog-translate/issues>). Issues are public – do not put keys or personal data in them.
