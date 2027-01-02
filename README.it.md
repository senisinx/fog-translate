# Fog Translate

[English](README.md) · [Deutsch](README.de.md) · **Italiano** · [Русский](README.ru.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

Fog Translate traduce la chat di Dead by Daylight mentre giochi. Selezioni la chat una sola volta; i nuovi messaggi in altre lingue appaiono poi tradotti in una piccola finestra subito sopra. Per Windows; il programma è gratuito e non richiede un proprio account.

**[Scarica l'ultima versione](https://github.com/senisinx/fog-translate/releases/latest)** · [Sito web](https://fogforge.app/translate/) · [Manuale (in inglese)](docs/MANUAL.md)

> **Strumento non ufficiale creato da un fan – usalo a tuo rischio.** Fog Translate non è affiliato a Behaviour Interactive, Epic Games (Easy Anti-Cheat) o ai fornitori dei servizi di traduzione e **non è approvato** da loro. **Non c'è alcuna garanzia contro avvertimenti o ban.** È fornito senza garanzie e senza responsabilità; le condizioni d'uso sono in [`LICENSE`](LICENSE) (tutti i diritti riservati, [traduzione italiana](installer/terms/terms_it.txt)). Che cosa legge e che cosa non fa: [Fair play](#fair-play).

*Questa pagina è una traduzione. In caso di differenze vale la [versione inglese](README.md).*

## Che cosa fa

- **Legge ogni scrittura:** cirillico, coreano, giapponese, cinese, latino con accenti e altre. Riconosce la lingua da solo.
- **Traduce in 13 lingue:** tedesco, inglese, francese, spagnolo, italiano, portoghese, polacco, russo, turco, olandese, cinese (semplificato), giapponese e coreano.
- **Non disturba:** i tuoi clic passano attraverso le traduzioni e arrivano al gioco, e le traduzioni scompaiono insieme alla chat.
- **Servizio a scelta:** Claude, Gemini o ChatGPT con la tua chiave API, oppure Ollama sul tuo PC.

Il programma è disponibile in inglese, tedesco, italiano, russo, cinese, giapponese e coreano. Funziona in modo indipendente da [Fog Scout](https://github.com/senisinx/fog-scout), anche contemporaneamente.

## Installazione

1. Scarica `FogTranslate-Setup-<versione>.exe` dall'[ultima versione](https://github.com/senisinx/fog-translate/releases/latest).
2. Avvialo. Il setup non è firmato, quindi Windows SmartScreen può mostrare un avviso: «Ulteriori informazioni» → «Esegui comunque». Fallo solo con un file preso da questa pagina; prima puoi [verificare il download](SECURITY.md#check-a-download--download-prüfen). Non servono diritti di amministratore.
3. Accetta le condizioni d'uso. Al primo avvio la configurazione guidata ti aiuta con il servizio e la chiave API.

Dopo l'avvio Fog Translate chiede a GitHub se c'è una nuova versione e, con l'impostazione predefinita, la installa solo se sei d'accordo («Opzioni»).

## Primi passi

1. Scegli il servizio e la lingua in cui vuoi leggere. Inserisci la chiave API e conferma l'avviso.
2. Apri Dead by Daylight in una lobby con la chat visibile e fai clic su «Seleziona area della chat». Traccia un riquadro intorno a tutta la chat, compresa la riga di immissione («Enter text…» nel gioco in inglese) e un po' più largo della riga più lunga.
3. Fai clic su «Salva». La traduzione parte poi da sola, altrimenti fai clic su «Avvia».

`Ctrl+Alt+T` nasconde e mostra le traduzioni. Se vuoi, Fog Translate suggerisce risposte nella loro lingua; un clic o `Ctrl+Shift+1`, `2` o `3` ne copia una.

## Servizi e costi

| Servizio | Che cosa ti serve | Costo |
|---|---|---|
| **Claude** (Anthropic) | [chiave API](https://console.anthropic.com) | una frazione di centesimo per richiesta (Haiku), circa 0,5–1 centesimi (Opus) |
| **Gemini** (Google) | [chiave API](https://aistudio.google.com/apikey) di un progetto Google con [fatturazione attiva](https://aistudio.google.com/billing); dai 18 anni | di solito meno di un centesimo per richiesta (Flash) |
| **ChatGPT** (OpenAI) | [chiave API](https://platform.openai.com/api-keys) con credito; un abbonamento a ChatGPT non la comprende | una frazione di centesimo per richiesta (GPT Luna) |
| **Ollama** (sul tuo PC) | [Ollama](https://ollama.com) con un modello per immagini e una scheda grafica adatta | nessuno |

Paghi direttamente il fornitore; gli importi sono stime. Il programma invia una richiesta solo quando la chat è cambiata, al massimo 300 al giorno. Puoi modificare questo limite giornaliero.

## Requisiti

- Windows 10 o 11 (64 bit) e Dead by Daylight in finestra o in «Finestra a schermo intero».
- Una connessione a Internet e una chiave API, oppure Ollama. Per Ollama con `qwen2.5vl:7b`, una scheda grafica con almeno 8 GB.

## Domande frequenti

**Posso essere bannato per questo?** Nessuno può prometterti che non succeda. La decisione spetta a BHVR. Se non vuoi correre questo rischio, non usare Fog Translate.

**Non viene tradotto nulla.** La riga in alto nella finestra dice che cosa manca, e «Mostra» ti porta lì. «Mostra ultima cattura» mostra l'ultima immagine inviata. Se le righe sono tagliate, seleziona di nuovo l'area, un po' più larga.

**La traduzione è sempre giusta?** No. I modelli di IA possono leggere o tradurre male un messaggio, quindi non affidarti solo alla traduzione, per esempio quando vuoi segnalare qualcuno.

**Chi guarda il mio stream vede le traduzioni?** Sì, a meno che tu non spunti «Nascondi la traduzione in screenshot e registrazioni».

**Dove sono i miei dati?** In `%LOCALAPPDATA%\FogTranslate`. La disinstallazione (Impostazioni di Windows → App) lascia questa cartella; eliminala a mano.

## Fair play

**Che cosa non fa:** non invia input al gioco, non scrive nulla nella chat, non accede al processo del gioco o alla sua memoria e non legge né modifica i file del gioco.

**Che cosa legge:** i pixel dello schermo nell'area che hai selezionato e informazioni sulle finestre, per trovare il gioco e capire se un'altra finestra copre la chat.

**Che cosa dicono le regole:** non conosciamo alcuna approvazione ufficiale per gli overlay di traduzione, e Fog Translate non è approvato. La decisione spetta a Behaviour. Rispettare le regole del gioco è tua responsabilità.

## Privacy

Con Claude, Gemini o ChatGPT un'immagine dell'area selezionata va al fornitore che hai scelto. **Può mostrare nomi e messaggi di altri giocatori**, che non ne sanno nulla. Con Ollama l'immagine resta sul tuo PC.

Fog Translate non ha un proprio server, né account, telemetria o pubblicità. Non salva immagini, messaggi o traduzioni. Le chiavi API sono salvate cifrate con Windows (DPAPI). Si collega a Internet anche per gli aggiornamenti (GitHub). Dettagli (in inglese): [`PRIVACY.md`](PRIVACY.md#privacy-policy--fog-translate).

## Segnalare un problema

- **Errori e idee:** [apri una issue](https://github.com/senisinx/fog-translate/issues). Il log `fogtranslate.log` è nella cartella indicata sopra; controllalo prima di condividerlo, perché i messaggi di errore possono contenere il tuo nome utente di Windows.
- **Le immagini della chat** mostrano nomi di giocatori. Rendili illeggibili prima di condividerle.
- **Problemi di sicurezza:** segnalali in privato, vedi [`SECURITY.md`](SECURITY.md).

## Avvio dal codice sorgente

Per sviluppatori; tutti gli altri usino il setup. Con Python da 3.12 a 3.14, clona il repository e avvia `start.bat`. Crea un proprio ambiente. Il ramo `main` è lo stato pubblicato. Se un aggiornamento si è interrotto e `start.bat` stesso è danneggiato (non fa nulla o termina con un errore), esegui `.venv\Scripts\python.exe -I .git\fogtranslate-repair.py --repair` nella cartella del programma. Se non basta o il file non c'è, clona di nuovo il repository; le tue impostazioni si trovano altrove e restano. Test: `python -m pytest tests`.

## Licenza

Copyright (c) 2026 senisinx. Tutti i diritti riservati. Puoi usare Fog Translate e condividerlo **senza modifiche**, in entrambi i casi gratuitamente; il modo più semplice è il link a questa pagina. Per modificarlo o pubblicarne versioni modificate serve un'autorizzazione scritta; la vendita non è consentita. I componenti di terzi hanno licenze proprie: [`THIRD_PARTY.md`](THIRD_PARTY.md). Valgono le condizioni in [`LICENSE`](LICENSE).

Dead by Daylight è un marchio di Behaviour Interactive.
