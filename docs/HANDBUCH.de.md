<img src="../assets/logo.png" alt="" width="96" align="right">

# Fog Translate – Handbuch

*English: [MANUAL.md](MANUAL.md) · Kurzfassung: [README](../README.de.md)*

Live-Übersetzung des **Dead by Daylight**-Chats. Du markierst einmal den Chat-Bereich; sobald dort neue Zeilen
stehen, liest ein KI-Modell sie (jede Schrift: Kyrillisch, Koreanisch, Japanisch, Chinesisch, Latein mit
Akzenten …), erkennt die Sprache und übersetzt sie. Die Übersetzung erscheint in einem kleinen, klickdurchlässigen Fenster
direkt über dem Chat.

Eigenständiges Programm, unabhängig von [Fog Scout](https://github.com/senisinx/fog-scout) – beide laufen
nebeneinander.

## So funktioniert es

1. **Chat-Bereich markieren** macht ein Standbild des DBD-Fensters; du ziehst einen Rahmen um den Chat und klickst **Speichern**.
   Der Bereich wird relativ zum Spielfenster gespeichert und passt auch bei anderer Fenstergröße.
2. Nach **Start** schaut das Programm zweimal pro Sekunde auf diesen Bereich (nur Bildschirmpixel). Ist der Bereich
   markiert und der Dienst eingerichtet, startet es beim Öffnen von selbst („Start automatically …“, abschaltbar).
3. Verglichen wird nur die **Schrift** im Bereich (helle, scharfe Striche auf dem dunklen Chat-Feld) – die bewegte
   Lobby dahinter zählt nicht. Hat sich die Schrift geändert, geht das Bild des Bereichs an den gewählten Dienst –
   höchstens alle 2 s (Gemini: 6,5 s), höchstens 300-mal am Tag (einstellbar: „Tageslimit“). Geschickt wird nur der
   Streifen mit den neuen Zeilen – das Programm erkennt, wie weit der Chat gescrollt ist. Zeigt der Bereich keine
   Chat-Zeilen (Chat zu, dahinter das Spielbild), wird nichts geschickt; liest der Dienst in einem Bild gar keine
   Nachricht, wartet das Programm vor der nächsten Anfrage (15 s, dann jeweils doppelt so lang, höchstens 5 min; seit 1.0
   nur, bis der Chat aufgeht oder du den Bereich neu markierst). Seit 1.0 bleibt eine Nachricht, die in dieser Pause kommt,
   bis zur nächsten Anfrage aufgehoben, auch wenn inzwischen eine Runde beginnt. Steht die Schrift noch da, in der nichts
   gelesen wurde, geht sie genau einmal nochmals hinaus, grösser und mit dem ganzen Bereich; das zählt ins Tageslimit. In
   einem kleinen Spielfenster (unter 1440 Pixel hoch) wird das Bild vor dem Senden vergrössert.
4. Der Dienst liest jede Nachricht, fügt umgebrochene Zeilen zusammen, erkennt die Sprache und übersetzt in deine
   Zielsprache; zurück kommen Name, Original, Sprache und Übersetzung.
   Läuft der Chat schnell, hebt das Programm Zwischenbilder auf und schickt sie gestapelt mit der nächsten Anfrage,
   damit keine Nachricht verloren geht, die schon aus dem Feld gescrollt ist.
5. Schon gezeigte Nachrichten werden erkannt und nicht doppelt gezeigt; eine bessere Lesung ersetzt die alte.
6. Fremdsprachige Nachrichten erscheinen im Overlay über dem Chat (Sprache, Name, Übersetzung, Original klein) und
   in der Liste im Hauptfenster. Das Overlay blendet nach 25 s ohne Neues aus.

## Was das Programm tut – und was nicht

- Liest **nur Bildschirmpixel** des markierten Bereichs (wie OBS oder Discord-Bildschirmfreigabe). Nur
  solange kein anderes Fenster über dem Chat liegt, seit 0.13 auch mit DBD im Vordergrund (Benachrichtigung,
  angeheftetes Fenster); im Zweifel gilt der Chat als verdeckt. Lesen im Hintergrund ist abschaltbar.
- **Keine Eingaben ans Spiel**, kein Zugriff auf den Spielprozess, keine Spieldateien. Es schreibt nichts in den
  Chat.
- Das Übersetzungsfenster ist in Screenshots und Aufnahmen sichtbar; wer das nicht will, setzt das Häkchen
  „Übersetzung in Screenshots und Aufnahmen ausblenden“. Das Programm liest seine eigene Übersetzung nie mit.
- Die Oberfläche gibt es auf Deutsch, Englisch, Italienisch, Russisch, Chinesisch (vereinfacht), Japanisch und Koreanisch
  („Sprache“, Standard: wie Windows, sonst Englisch) und in Hell oder Dunkel („Aussehen“).
- **Internet:** nur zum gewählten Dienst (siehe unten). Gesendet wird das Bild des markierten Bereichs – **es kann
  Spielernamen und Nachrichten anderer Spieler zeigen** – und die Zielsprache. Nur wenn sich dort etwas geändert
  hat, höchstens alle 2 s (Gemini: 6,5 s), höchstens 300 Anfragen am Tag (einstellbar im Fenster: „Tageslimit“, 10–5000; danach Pause bis Mitternacht).
  Findet der Dienst keine Nachricht, macht das Programm eine Pause: höchstens 30 s, und erst wenn heute schon ein
  Viertel des Tageslimits so verbraucht ist, bis zu 5 Minuten (geht der Chat neu auf, wieder höchstens 30 s; seit 1.0 endet die Pause, sobald das Chatfeld erscheint).
- Ein Cloud-Dienst sendet erst, wenn sein Hinweis bestätigt ist – auch beim Wechsel des Dienstes während des
  Laufens (sonst stoppt das Programm). Antworten, die der Dienst berechnet, aber nicht lesbar sind, zählen
  zum Tageslimit.
- API-Keys werden mit Windows-DPAPI verschlüsselt gespeichert, nie im Klartext und nie im Log.
  Leerzeichen und Umbrüche in einem eingefügten Key stören nicht. Bei einem Fehler nennt das Log nur Art und Stelle.
  „Löschen“ im Reiter „Dienst“ löscht den Key des gewählten Dienstes wieder (seit 1.0).

## Dienste

**Modell: „Automatisch“ (Standard, seit 0.14).** Das Programm fragt den gewählten Dienst, welche Modelle es gerade gibt,
und nimmt das passende: bei Claude das neueste Haiku, bei Gemini das neueste Flash, bei ChatGPT das neueste
GPT Luna, bei Ollama ein installiertes Bildmodell.
Gibt es ein Modell nicht mehr – auch ein selbst gewähltes –, nimmt es von selbst das nächste ähnliche und
sagt, welches. „Modelle laden“ zeigt alle Modelle, die der Dienst anbietet. Für die Liste wird kein Bild gesendet.
Ist ein Modell überlastet oder antwortet es nicht (seit 0.15.1), springt bei „Automatisch“ für zehn Minuten ein anderes
ein – nie ein teureres. Gibt es bei Claude, Gemini oder ChatGPT kein gleich günstiges Modell mehr, hält das Programm an
und warnt (seit 1.0), statt ein teureres zu nehmen; dann wählst du selbst. ChatGPT braucht API-Guthaben, das vom ChatGPT-Abo getrennt ist.

**Gemini nur mit Abrechnung (seit 1.0).** Google verlangt für Nutzer im EWR, in der Schweiz und in Großbritannien den
bezahlten Dienst und ein Alter ab 18. Fog Translate verlangt beides von allen und fragt nicht nach dem Land. Wer Gemini schon
benutzt hat, bestätigt das einmal neu; bis dahin geht keine Anfrage an Google, der Key bleibt gespeichert. Ob die Abrechnung
aktiv ist, kann das Programm nicht erkennen.

**Gemini ohne Speicherung im Projekt (seit 1.0).** Bei Google-Projekten, die seit dem 26.10.2026 angelegt wurden, speichert Google
Anfragen und Antworten sonst bis zu 55 Tage im Projekt. Fog Translate bittet bei jeder Übersetzung, das nicht zu tun
(`store: false`). Nimmt Google die Angabe nicht an, hält die Übersetzung an und sagt es. Googles Missbrauchsprüfung bleibt davon
unberührt (siehe `PRIVACY.md`).

Am schnellsten übersetzen **Claude Haiku** und **Gemini Flash-Lite**; Claude Opus liest schwierige
Schriften am zuverlässigsten, braucht aber länger.

| Dienst | Was du brauchst | Kosten | Daten |
|---|---|---|---|
| **Claude** (Anthropic) | API-Key von https://console.anthropic.com | je Anfrage grob 0,5–1 Cent (Opus), Haiku ein Bruchteil | gehen an Anthropic |
| **Gemini** (Google) | API-Key von https://aistudio.google.com/apikey aus einem Google-Projekt mit [aktivierter Abrechnung](https://aistudio.google.com/billing); ab 18 Jahren | je Anfrage meist unter 1 Cent (Flash) | gehen an Google |
| **ChatGPT** (OpenAI, seit 0.14) | API-Key mit Guthaben von https://platform.openai.com/api-keys – ein ChatGPT-Abo enthält die API nicht | je Anfrage ein Bruchteil eines Cents (GPT Luna) | gehen an OpenAI |
| **Ollama** (lokal) | [Ollama](https://ollama.com) + Bildmodell, z. B. `ollama pull qwen2.5vl:7b` (6,0 GB Download, Grafikkarte ≥ 8 GB) oder `gemma3:4b` (3,4 GB) | gratis | bleiben auf dem PC |

Bei Ollama spricht das Programm nur mit `127.0.0.1` (Port einstellbar, Standard 11434), auch an einem
eingestellten Proxy vorbei – das Bild verlässt den PC nicht. „Modelle laden“
füllt die Liste mit den installierten Modellen; Cloud-Modelle von Ollama werden dabei ausgelassen.

Der Einrichtungs-Assistent sagt, wie weit Ollama ist und was als Nächstes kommt (seit 1.1): Antwortet es nicht, den Link zu
ollama.com; fehlt noch ein Bildmodell, den Befehl zum Kopieren (Downloads: `qwen2.5vl:7b` 6,0 GB, `gemma3:12b` 8,2 GB,
`qwen2.5vl:3b` 3,2 GB, `gemma3:4b` 3,4 GB); danach den Namen des gefundenen Modells. „Erneut prüfen“ sieht noch einmal nach.
Kann das eingestellte Modell keine Bilder lesen, stellt ein Klick auf „Automatisch“ um.
Fog Translate selbst lädt, installiert und startet dabei nichts, und das Nachsehen zählt nicht als Anfrage.

Seit 0.12 spricht das Programm Claude direkt an (ohne das Anthropic-SDK): 16 Pakete weniger, schnellerer Start.
Schreiben alle gleichzeitig, gehen mehrere Chat-Bilder in einer Anfrage in Spalten nebeneinander statt in einer
langen Reihe – so bleibt die Schrift lesbar groß. „Dienst testen“ zählt auch im Assistenten als Anfrage.

Seit 0.16 (aus Fog Scout übernommen): Ein zweiter Start – etwa ein Klick auf die Verknüpfung, während das Programm im
Infobereich läuft – zeigt das vorhandene Fenster, statt ein zweites Programm zu öffnen. Ist `settings.json` gerade
von einem anderen Programm gesperrt, wird sie nicht mehr mit Standardwerten überschrieben; eine beschädigte bleibt
als `settings.json.broken` erhalten. In schmalen Fenstern stehen auf „Dienst“ Modell und Zielsprache untereinander; „Optionen“ lässt sich seitlich scrollen.

Seit 1.0 sendet das Programm nur noch, wenn der Chat wirklich offen ist. Vorher hielt es in der Runde oft Perk-Symbole
für Schrift, verbrauchte damit Anfragen und machte danach Pause, gerade wenn der Chat aufging. Jetzt erkennt es die
Eingabezeile des Chats und auf Monitoren breiter als 16:9 auch den schwarzen Rand neben dem Bild der Runde. Wo die
Zeile liegt, lernt es beim ersten gelesenen Chat; bis dahin arbeitet es wie zuvor, nur mit schwarzem Rand sendet es
nichts. Der Rahmen sollte deshalb die Zeile „Enter text…“ mit einschließen. Gespeichert werden nur vier Zahlen je Ort,
nie ein Bild. Nach „Chat-Bereich markieren“ oder bei anderer Fenstergröße lernt es neu.

Seit 1.1 vergisst neues Markieren die gelernten Orte immer, auch bei gleichem Rahmen. Und Schrift, die einige
Sekunden still steht, geht auch ohne Zeile hinaus, solange der schmale Streifen neben dem 16:9-Bild beleuchtet ist
(das Zeichen, dass keine Runde läuft) – ein solcher Versuch höchstens alle 30 Sekunden. Das hilft auf Monitoren breiter
als 16:9, deren markierter Bereich bis zu diesem Streifen reicht; auf 16:9, in einer sehr dunklen Lobby oder mit einem
Rahmen neben dem Streifen wartet solche Schrift weiterhin bis zu 15 Minuten. Vorher konnten Nachrichten immer so lange
warten, wenn die Eingabezeile knapp am Rand des Rahmens lag. Lass beim Markieren unter der Eingabezeile etwas Platz.

## Installieren

**Einfach:** Unter [Releases](https://github.com/senisinx/fog-translate/releases/latest) die Datei
`FogTranslate-Setup-<Version>.exe` laden und starten – keine Admin-Rechte, kein Python nötig. Das Setup ist nicht
signiert: Windows SmartScreen fragt beim ersten Start (Weitere Informationen → Trotzdem ausführen). Updates:
**Nach Updates suchen** zeigt eine neue Version, **Update herunterladen** lädt das Setup und prüft seine SHA-256,
**Installieren und neu starten** installiert es und startet neu – Einstellungen und Keys bleiben. Das Setup selbst gibt es
auch auf Italienisch, Russisch, Chinesisch, Japanisch und Koreanisch – samt Nutzungsbedingungen in der gewählten
Sprache (Übersetzungen zur Orientierung; maßgeblich ist der englische Text in `LICENSE`).

**Aus dem Quelltext:**

1. Python 3.12–3.14 von python.org installieren.
2. `start.bat` doppelklicken (beim ersten Mal werden die Pakete installiert, alle Versionen fest und per SHA-256
   geprüft).
3. Beim ersten Start führt der **Einrichtungs-Assistent** durch Dienst, API-Key (mit Test) und Hinweis – später
   jederzeit über „Einrichtungs-Assistent“. Der Key wird nie im Installer abgefragt, sondern im Programm und dort sofort
   verschlüsselt gespeichert. Solange der Assistent offen ist, lässt sich das Hauptfenster nicht bedienen.
4. DBD öffnen (Lobby mit sichtbarem Chat), **Chat-Bereich markieren**: das Programm zeigt ein Standbild des Spiels – Rahmen um
   den ganzen Chat ziehen (etwas breiter als die längste Zeile), **Speichern** – danach startet es von selbst (sonst **Start**).

Test ohne Spiel: `.venv\Scripts\python -m fogtranslate --test chat.png [--service gemini]` übersetzt einen
Bildausschnitt einmal. Dafür
gelten dieselben Regeln wie für „Dienst testen“: Der Hinweis muss im Programm bestätigt sein, der Test zählt zum Tageslimit,
und Fog Translate darf dabei nicht laufen. Lassen sich die Einstellungen nicht speichern, wird nichts gesendet. Keys gehen auch über `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` bzw. `OPENAI_API_KEY`.

**Welchen Stand du bekommst:** Ein **Release** ist eine fertige Version mit Setup und Prüfsumme – das Richtige für
fast alle. Es entsteht nur von Hand, aus `main`, und erst wenn die Tests für genau diesen Stand grün sind. Der Zweig
**`main`** ist der freigegebene Stand, aus dem die Releases kommen; `git clone` und das ZIP liefern ihn, er kann dem
letzten Release kurz voraus sein. **`develop`** ist die geprüfte, aber noch nicht freigegebene Arbeit und kommt mit dem
nächsten Release nach `main`; eine dringende Reparatur kann auch direkt dorthin gehen. Aktualisiert wird nur ein
Ordner auf `main`.

## Bedienung

- **Fenster** (seit 0.13 neu): Links die Seitenleiste mit den drei Seiten **Übersetzungen** (die übersetzten
  Nachrichten mit Sprache und Uhrzeit), **Dienst** (Dienst, Modell, Zielsprache, Key, Hinweis, Tageslimit, Test) und
  **Optionen** (Übersetzungsfenster, Verhalten, Sprache, Aussehen), darunter Verbrauch, Assistent und Updates. Oben
  steht, was das Programm gerade tut (Punkt: grau = gestoppt, grün = liest, gelb = wartet, rot = Fehler), unten der
  nächste Schritt – fehlt etwas, führt **Zeig es mir** an die Stelle. Der Knopf, der jetzt dran ist, ist orange.
- **Letzte Aufnahme zeigen** öffnet neben den Nachrichten genau das Bild, das zuletzt gesendet wurde.
- **Start** führt zum fehlenden Schritt, statt mit einem Fehler zu enden: ohne bestätigten Hinweis oder Key zeigt es
  die Stelle, ohne markierten Bereich öffnet es das Markieren und startet danach. Ein eingetippter, noch nicht
  gespeicherter Key wird dabei übernommen (Enter im Feld speichert ihn auch).
- **Zielsprache:** Deutsch, Englisch, Französisch, Spanisch, Italienisch, Portugiesisch, Polnisch, Russisch,
  Türkisch, Niederländisch, Chinesisch (vereinfacht), Japanisch, Koreanisch. Gelesen wird jede Sprache und Schrift.
- **Dienst testen** prüft Key, Modell und Dienst mit einem erfundenen Beispiel-Chat und zeigt die Antwortzeit. Am Tageslimit schickt der Test nichts.
- **Overlay:** Schriftgröße und Anzeigedauer unter „Optionen“; **Vorschau** zeigt für ein paar Sekunden eine
  Beispiel-Übersetzung an der Stelle, an der die echten erscheinen (ohne Spiel in der Bildschirmmitte) – auch
  beim Ändern der Schriftgröße. Dafür wird nichts gelesen oder gesendet. Die Übersetzungen stehen
  direkt über dem Chat; mit **Position wählen** legst du auf einem Standbild des Spiels eine andere Stelle fest
  (Rahmen ziehen, die Übersetzungen beginnen an seiner linken oberen Ecke; nicht auf dem Chat selbst), **Position zurücksetzen** stellt sie zurück. Mit der Maus verschieben lässt sich das Fenster nicht: es lässt jeden Klick zum
  Spiel durch, ausser auf einen Antwortvorschlag. **Strg+Alt+T** blendet die Übersetzungen aus und wieder ein
  (auch über das Symbol im Infobereich).
- **Antworten vorschlagen** (unter „Optionen“, anfangs aus): Zur neuesten fremdsprachigen Nachricht stehen unter den
  Übersetzungen drei kurze Antworten in der Sprache des anderen, daneben oder darunter ihre Bedeutung. Ein Klick darauf oder **Strg+Umschalt+1**, **2** oder **3**
  kopiert eine davon; das Spiel bleibt dabei vorn. Einfügen (Strg+V) und senden musst du sie selbst, das Programm tippt nie etwas ins Spiel. Die Tasten
  gehören Fog Translate nur, solange Antworten zu sehen sind. Unter „Optionen“ lassen sie sich auf Strg+Alt ändern (dann schreibt AltGr+1, 2 und 3 so lange nichts, etwa kein @ oder #) oder
  abschalten; belegt ein anderes Programm sie, fehlt der Hinweis auf die Tasten über den Antworten. Auf „Übersetzungen“ stehen die Antworten auch bei
  älteren Nachrichten, mit **Kopieren**. Vorschläge bekommen nur die drei neuesten fremden Nachrichten, nie Systemzeilen, „gg“ oder deine
  eigene Sprache. Eine Antwort, die du kopiert und abgeschickt hast, bekommt selbst keine. Fehlt der Platz über und unter dem
  Chat, fallen ältere Übersetzungen weg, damit der Chat frei bleibt, und wenn das nicht reicht, auch die Antworten. Die Übersetzung wartet nicht auf die Antworten: Diese
  holt eine zweite Anfrage an denselben Dienst, nur mit dem Text der Nachrichten, ohne die Namen der Absender. Sie zählt zum Tageslimit, zusammen kostet
  eine neue Nachricht etwa 1,5- bis 2,5-mal so viel (geschätzt). Bei Gemini folgen die Antworten wegen des Abstands zwischen zwei Anfragen einige Sekunden später, und sind Nachrichten zum Übersetzen da, gehen diese vor. Kleine Ollama-Modelle liefern nicht immer brauchbare Antworten; die
  Übersetzung bleibt trotzdem. Lies die Bedeutung, bevor du etwas abschickst: Die Antworten schreibt eine KI.
- **Nur mit Chat:** Die Übersetzungen stehen nur da, solange im markierten Bereich der Chat zu sehen ist. Verschwindet
  er (Match, Menü ohne Chat, anderes Fenster darüber, DBD minimiert), sind sie nach etwa einer Sekunde weg und
  kommen mit dem Chat wieder. Abschaltbar: „Übersetzungen nur zeigen, solange der Chat zu sehen ist“.
- **Infobereich (Tray):** Fenster zeigen, Start/Stopp, Übersetzungen aus/ein, Beenden. Mit „Im Infobereich weiterlaufen, wenn ich das Fenster schließe“ läuft das Programm weiter, wenn du das Fenster schließt.
- Über den Nachrichten steht, ob das Spiel gefunden ist und wie lange die letzte Antwort gebraucht hat.

## Updates

Knopf **Nach Updates suchen** unten rechts – das Programm fragt GitHub. Das Ergebnis steht
oben in der Statuszeile; gibt es nichts Neues, zeigt auch der Knopf kurz „Aktuell“ (oder „Suche fehlgeschlagen“).

- Mit `git clone` installiert: zeigt, ob es Neues gibt; **Aktualisieren und neu starten** holt es (nur wenn im
  Ordner nichts geändert wurde) und startet neu. `start.bat` installiert geänderte Pakete dabei automatisch. Ein Klon
  unter dem alten GitHub-Kontonamen wird dabei auf `github.com/senisinx/fog-translate` umgestellt.
  Installiert wird genau der Stand, den die Suche gefunden hat; hat sich der Ordner seither geändert, bleibt alles, wie
  es ist, und das Programm sagt, warum – auch wenn dort, wo das Update eine neue Datei bringt, schon eine eigene liegt.
  Bricht ein Update mittendrin ab (eine Datei ist gerade offen, das Programm wird beendet), holt das Programm den alten
  Stand soweit möglich zurück – meist sofort oder beim nächsten Start über `start.bat`. Nach einem Stromausfall geht das
  nur mit dem, was Windows noch auf die Platte geschrieben hat. Ist nicht sicher, dass alle Dateien zu einer Version
  gehören, startet `start.bat` das Programm nicht, und die Meldung nennt den Weg (`git status`, `git stash -u`, ein
  liegen gebliebenes `.git\index.lock`). Eigenes bleibt dabei soweit möglich unberührt: Zurückgeholt wird, was dem Update
  gleicht oder nach der Reihenfolge der Dateien nur von ihm stammen kann. Im Zweifel bleibt eine Datei liegen, und das
  Programm sagt es, spätestens beim nächsten Update. Jede Datei wird unmittelbar vor dem Zurückholen noch einmal
  angesehen. Wer genau in diesem Augenblick in einer Programmdatei speichert, kann diese Änderung trotzdem
  verlieren. Die Sperre eines anderen git-Programms bleibt liegen.
- Als ZIP installiert: zeigt die neue Versionsnummer und öffnet die Download-Seite.
- Mit dem Setup installiert (.exe), seit 0.15 wie bei Fog Scout: Kurz nach dem Start fragt das Programm einmal GitHub
  nach dem neuesten Release (ohne Antwort bis zu dreimal erneut, nach 1, 5 und 15 Minuten). Unter „Optionen“ → **Wenn es ein Update gibt** legst du fest, was dann geschieht: **Hinweisfenster zeigen** (Standard: „Installieren“ lädt, prüft und installiert ohne weitere Rückfrage, „Später“ fragt beim nächsten Start
  wieder), **Automatisch installieren** (ohne Klick, je Version höchstens ein Versuch, danach das Pop-up) oder **Nicht nach Updates suchen**. Solange Dead by Daylight läuft, warten Pop-up und Installation. Ist `settings.json` beim Start
  gesperrt, sucht es nicht von selbst (seit 0.16) – deine Wahl ist dann nicht lesbar; der Knopf geht weiter.
- Von Hand geht es weiter mit drei Klicks auf denselben Knopf. **Nach Updates suchen** fragt nur das neueste Release dieses Repositorys ab. **Update herunterladen** lädt das Setup von dort
  (nur `github.com/senisinx/fog-translate/releases/download/…`) nach `%LOCALAPPDATA%\FogTranslate\update` und
  behält es nur, wenn die SHA-256 zur Prüfsumme des Releases passt. **Installieren und neu starten** prüft die Datei noch
  einmal, startet das Setup und beendet das Programm; das Setup wartet darauf, installiert ohne Fragen und startet
  die neue Version. Bricht es ab, startet die alte wieder. Benutzt ein anderes Programm gerade eine
  Programmdatei, bricht das Setup ab, bevor es etwas ändert (seit 0.16).

Seit 1.1 zeigt das Fenster nach einem Update, was seit der vorher benutzten Version neu ist, in der Sprache des
Fensters – bei jedem Start, bis du auf **Schließen** klickst. Es wartet, solange Dead by Daylight läuft, ein Bereich markiert wird oder der
Assistent offen ist. Die Texte bringt das Programm mit ([`HISTORY.de.md`](../HISTORY.de.md)), geladen wird dafür nichts.
Nach einer Version vor 1.1 lässt sich nur erkennen, ob schon 1.0 die Einstellungen gespeichert hat: Dann steht dort „Neu
seit 1.0“, sonst „Neu seit 0.16“, auch nach einer älteren.

## Wenn etwas nicht stimmt

- **Letzte Aufnahme zeigen** zeigt genau das Bild, das zuletzt verschickt wurde. Sind Zeilen rechts
  abgeschnitten, den Bereich neu markieren – etwas breiter als der Chat.
- Log: `%LOCALAPPDATA%\FogTranslate\fogtranslate.log`, bei einem Absturz zusätzlich `crash.txt`.

## Einstellungen

`%LOCALAPPDATA%\FogTranslate\settings.json` (Log: `fogtranslate.log` daneben).

## Lizenz / License

Nutzen und **unverändert** weitergeben ist erlaubt (am besten den Link zu diesem Repository teilen).
**Bearbeiten, Verändern und das Veröffentlichen veränderter Fassungen nur mit meiner schriftlichen Erlaubnis** –
frag einfach per GitHub-Issue. Inoffizielles Fan-Tool, Nutzung auf eigene Gefahr. Details: [LICENSE](../LICENSE),
Bibliotheken: [THIRD_PARTY.md](../THIRD_PARTY.md), Datenschutz: [PRIVACY.md](../PRIVACY.md).

Use and sharing the **unmodified** program is allowed (best: share the link to this repository). **Modifying it or
publishing modified versions requires my written permission** – just ask in a GitHub issue. Unofficial fan tool,
use at your own risk. Details: [LICENSE](../LICENSE), libraries: [THIRD_PARTY.md](../THIRD_PARTY.md).

