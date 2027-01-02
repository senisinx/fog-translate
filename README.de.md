# Fog Translate

[English](README.md) · **Deutsch** · [Italiano](README.it.md) · [Русский](README.ru.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

Fog Translate übersetzt den Chat von Dead by Daylight, während du spielst. Du markierst den Chat einmal; neue Nachrichten in anderen Sprachen erscheinen dann übersetzt in einem kleinen Fenster direkt darüber. Für Windows, das Programm ist kostenlos und braucht kein eigenes Konto.

**[Neueste Version herunterladen](https://github.com/senisinx/fog-translate/releases/latest)** · [Website](https://fogforge.app/translate/) · [Handbuch](docs/HANDBUCH.de.md)

> **Inoffizielles Fan-Tool – Nutzung auf eigene Gefahr.** Fog Translate ist nicht mit Behaviour Interactive, Epic Games (Easy Anti-Cheat) oder den Anbietern der Übersetzungsdienste verbunden und von ihnen **nicht genehmigt**. Es gibt **keine Garantie gegen Verwarnungen oder Sperren**. Das Programm kommt ohne Gewähr und ohne Haftung; die Nutzungsbedingungen stehen in [`LICENSE`](LICENSE) (alle Rechte vorbehalten). Was es liest und was es nicht tut: [Fair Play](#fair-play).

## Was es kann

- **Liest jede Schrift:** Kyrillisch, Koreanisch, Japanisch, Chinesisch, Latein mit Akzenten und mehr. Die Sprache erkennt es selbst.
- **Übersetzt in 13 Sprachen:** Deutsch, Englisch, Französisch, Spanisch, Italienisch, Portugiesisch, Polnisch, Russisch, Türkisch, Niederländisch, Chinesisch (vereinfacht), Japanisch und Koreanisch.
- **Stört nicht:** Deine Klicks gehen durch die Übersetzungen hindurch zum Spiel, und sie verschwinden mit dem Chat.
- **Dienst nach Wahl:** Claude, Gemini oder ChatGPT mit deinem eigenen API-Key, oder Ollama auf deinem PC.

Die Oberfläche gibt es auf Deutsch, Englisch, Italienisch, Russisch, Chinesisch, Japanisch und Koreanisch. Das Programm läuft unabhängig von [Fog Scout](https://github.com/senisinx/fog-scout), auch gleichzeitig.

## Installation

1. `FogTranslate-Setup-<Version>.exe` aus dem [neuesten Release](https://github.com/senisinx/fog-translate/releases/latest) laden.
2. Datei starten. Das Setup ist nicht signiert, deshalb kann Windows SmartScreen warnen: „Weitere Informationen“ → „Trotzdem ausführen“. Mach das nur mit einer Datei von dieser Seite; du kannst den [Download vorher prüfen](SECURITY.md#check-a-download--download-prüfen). Administratorrechte sind nicht nötig.
3. Nutzungsbedingungen annehmen. Beim ersten Start hilft dir der Einrichtungs-Assistent mit Dienst und API-Key.

Nach dem Start fragt Fog Translate bei GitHub nach einer neuen Version und installiert sie in der Grundeinstellung nur, wenn du zustimmst („Optionen“).

## Erste Schritte

1. Dienst und Zielsprache wählen, API-Key eingeben und den Hinweis bestätigen.
2. Dead by Daylight in einer Lobby mit sichtbarem Chat öffnen und „Chat-Bereich markieren“ klicken. Zieh einen Rahmen um den ganzen Chat, samt der Eingabezeile („Enter text…“ im englischen Spiel) und etwas breiter als die längste Zeile.
3. „Speichern“ klicken. Danach startet die Übersetzung von selbst, sonst mit „Start“.

`Strg+Alt+T` blendet die Übersetzungen aus und wieder ein. Auf Wunsch schlägt Fog Translate Antworten in deren Sprache vor; ein Klick oder `Strg+Umschalt+1`, `2` oder `3` kopiert eine davon.

## Dienste und Kosten

| Dienst | Was du brauchst | Kosten |
|---|---|---|
| **Claude** (Anthropic) | [API-Key](https://console.anthropic.com) | je Anfrage ein Bruchteil eines Cents (Haiku), etwa 0,5–1 Cent (Opus) |
| **Gemini** (Google) | [API-Key](https://aistudio.google.com/apikey) aus einem Google-Projekt mit [aktivierter Abrechnung](https://aistudio.google.com/billing); ab 18 Jahren | je Anfrage meist unter 1 Cent (Flash) |
| **ChatGPT** (OpenAI) | [API-Key](https://platform.openai.com/api-keys) mit Guthaben; ein ChatGPT-Abo enthält das nicht | je Anfrage ein Bruchteil eines Cents (GPT Luna) |
| **Ollama** (auf deinem PC) | [Ollama](https://ollama.com) mit einem Bildmodell und eine passende Grafikkarte | keine |

Du bezahlst direkt beim Anbieter; die Beträge sind Schätzungen. Das Programm schickt nur dann eine Anfrage, wenn sich der Chat geändert hat, höchstens 300 am Tag. Dieses Tageslimit kannst du ändern.

## Voraussetzungen

- Windows 10 oder 11 (64 Bit) und Dead by Daylight im Fenster oder im „Fenster-Vollbild“.
- Internet und ein API-Key, oder Ollama. Für Ollama mit `qwen2.5vl:7b` eine Grafikkarte mit mindestens 8 GB.

## Fragen

**Kann ich dafür gebannt werden?** Niemand kann dir versprechen, dass das nicht passiert. Den Entscheid trifft BHVR. Wenn du dieses Risiko nicht willst, nutze Fog Translate nicht.

**Es wird nichts übersetzt.** Oben im Fenster steht, was fehlt, und „Zeig es mir“ führt dorthin. „Letzte Aufnahme zeigen“ zeigt das zuletzt gesendete Bild. Sind Zeilen abgeschnitten, markiere den Bereich neu und etwas breiter.

**Stimmt die Übersetzung immer?** Nein. KI-Modelle können Nachrichten falsch lesen oder falsch übersetzen. Verlass dich deshalb nicht allein darauf, etwa wenn du jemanden melden willst.

**Sehen Zuschauer in meinem Stream die Übersetzungen?** Ja, außer du setzt das Häkchen „Übersetzung in Screenshots und Aufnahmen ausblenden“.

**Wo liegen meine Daten?** In `%LOCALAPPDATA%\FogTranslate`. Beim Deinstallieren (Windows-Einstellungen → Apps) bleibt dieser Ordner; lösche ihn von Hand.

## Fair Play

**Was es nicht tut:** Es schickt keine Eingaben ans Spiel, schreibt nichts in den Chat, greift nicht auf den Spielprozess oder dessen Speicher zu und liest oder ändert keine Spieldateien.

**Was es liest:** die Bildschirmpixel des markierten Bereichs und Fensterinformationen, um das Spiel zu finden und zu sehen, ob ein anderes Fenster den Chat verdeckt.

**Was die Regeln sagen:** Eine offizielle Freigabe für Übersetzungs-Overlays kennen wir nicht, und Fog Translate ist nicht freigegeben. Den Entscheid trifft Behaviour. Die Regeln des Spiels einzuhalten, liegt bei dir.

## Datenschutz

Mit Claude, Gemini oder ChatGPT geht ein Bild des markierten Bereichs an den gewählten Anbieter. **Es kann Namen und Nachrichten anderer Spieler zeigen**, und diese wissen nichts davon. Mit Ollama bleibt das Bild auf deinem PC.

Fog Translate hat keinen eigenen Server, kein Konto, keine Telemetrie und keine Werbung. Bilder, Nachrichten und Übersetzungen speichert es nicht. API-Keys sind mit Windows (DPAPI) verschlüsselt gespeichert. Ins Internet geht es außerdem für Updates (GitHub). Einzelheiten: [`PRIVACY.md`](PRIVACY.md).

## Problem melden

- **Fehler und Ideen:** [Issue öffnen](https://github.com/senisinx/fog-translate/issues). Das Log `fogtranslate.log` liegt im oben genannten Ordner; sieh es durch, bevor du es teilst, denn Fehlermeldungen können deinen Windows-Benutzernamen enthalten.
- **Bilder vom Chat** zeigen Spielernamen. Mach sie unkenntlich, bevor du sie teilst.
- **Sicherheitsprobleme:** bitte vertraulich melden, siehe [`SECURITY.md`](SECURITY.md).

## Aus dem Quelltext starten

Für Entwickler; alle anderen nehmen das Setup. Mit Python 3.12 bis 3.14 das Repository klonen und `start.bat` starten. Es richtet seine eigene Umgebung ein. Der Zweig `main` ist der freigegebene Stand. Ist ein Update abgebrochen und `start.bat` selbst beschädigt (es tut nichts oder endet mit einem Fehler), im Programmordner `.venv\Scripts\python.exe -I .git\fogtranslate-repair.py --repair` ausführen. Hilft das nicht oder fehlt die Datei, das Repository neu klonen; deine Einstellungen liegen woanders und bleiben. Tests: `python -m pytest tests`.

## Lizenz

Copyright (c) 2026 senisinx. Alle Rechte vorbehalten. Du darfst Fog Translate nutzen und **unverändert** weitergeben, beides kostenlos; am einfachsten teilst du den Link zu dieser Seite. Verändern oder Veröffentlichen veränderter Fassungen braucht eine schriftliche Erlaubnis, Verkaufen ist nicht gestattet. Fremde Bestandteile haben eigene Lizenzen: [`THIRD_PARTY.md`](THIRD_PARTY.md). Es gelten die Bedingungen in [`LICENSE`](LICENSE).

Dead by Daylight ist eine Marke von Behaviour Interactive.
