@echo off
rem Fog Translate starten. Beim ersten Mal wird .venv angelegt; geaenderte Pakete (nach einem Update)
rem installiert fogtranslate.deps vor jedem Start nach.
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" goto :deps
set "PY="
py -3.14 -c "" >nul 2>&1 && set "PY=py -3.14" && goto :found
py -3.13 -c "" >nul 2>&1 && set "PY=py -3.13" && goto :found
py -3.12 -c "" >nul 2>&1 && set "PY=py -3.12" && goto :found
echo Python 3.12 bis 3.14 nicht gefunden. Bitte von python.org installieren.
pause
exit /b 1
:found
echo Richte Fog Translate ein ...
%PY% -m venv .venv || goto :fail
:deps
rem Ein Update brach mittendrin ab (Merker von fogtranslate\update.py): erst den alten Stand zurueckholen. Das
rem macht die Kopie in .git: Die Dateien des Programms selbst koennen beschaedigt sein. Bleibt der
rem Merker, startet nichts. Alles in DERSELBEN ZEILE: start.bat selbst kann zu den Dateien gehoeren, die sich dabei aendern.
if exist ".git\fogtranslate-update.json" ((if exist ".git\fogtranslate-repair.py" (".venv\Scripts\python.exe" -I ".git\fogtranslate-repair.py" --repair) else (".venv\Scripts\python.exe" -m fogtranslate.update --repair)) & if exist ".git\fogtranslate-update.json" (echo. & echo Fog Translate startet nicht: Ein Update ist nicht vollstaendig. & echo Bitte Programme schliessen, die Dateien dieses Ordners offen haben, und noch einmal starten. & echo Bleibt die Meldung: Vorher eigene Dateien anderswohin kopieren. Dann im Programmordner "git stash -u" ausfuehren. Das legt alle Aenderungen beiseite, auch eigene. & echo Meldet git "index.lock": zuerst andere git-Programme schliessen oder den PC neu starten, dann .git\index.lock loeschen. & echo. & echo Fog Translate does not start: an update is not complete. & echo Please close programs that have files of this folder open, and start again. & echo If this stays: First copy your own files somewhere else. Then run "git stash -u" in the program folder. It puts all changes aside, your own too. & echo If git reports "index.lock": first close other git programs or restart the PC, then delete .git\index.lock. & echo. & pause & exit /b 4) else (cmd /d /c "".\%~nx0"" & exit /b))
".venv\Scripts\python.exe" -m fogtranslate.deps || goto :fail
start "" ".venv\Scripts\pythonw.exe" -m fogtranslate
exit /b 0
:fail
echo Einrichtung fehlgeschlagen.
pause
exit /b 1
