"""The update button of the control window: check → (download → install | update and restart), each on its own
click. The installed .exe also looks after the start (0.15, as in Fog Scout; without an answer up to three times
more) and then, by ``update_mode``, asks in a pop-up or installs by itself – only while DBD is not running. Git/ZIP installations use ``update.py``, the installed .exe
``relupdate.py``. A mix-in of ``app.MainWindow``: it uses the window's ``results`` queue, ``update_btn``, ``_say``,
``running``/``toggle`` and ``quit``."""
from __future__ import annotations

import logging
import sys
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from . import __version__, single
from .i18n import N_, tr

log = logging.getLogger(__name__)

MODES = {"ask": N_("Show a pop-up"), "auto": N_("Install automatically"), "off": N_("Do not look for updates")}
LOOK_AFTER_MS = {"ask": 20000, "auto": 5000}     # auto restarts the program – before anything has begun in it
LOOK_AGAIN_MS = (60000, 300000, 900000)          # no answer (e.g. no network yet right after the logon)
WAIT_MS = 15000                                  # until the next look whether it is a quiet moment


class UpdateFlow:
    def _init_update_state(self):
        self._update = None          # last update.Check (git / ZIP installation)
        self._release = None         # installed .exe: the release found, then (path, sha256) once downloaded
        self._setup_file = None
        self._downloading = False
        self._percent = 0
        self._looks_failed = 0       # looks after the start without an answer
        self._offer = None           # release found after the start, not asked about or fetched yet
        self._agreed = ""            # "ask" (pop-up answered) | "auto": install without another click once downloaded
        self._offer_held = self._offer_told = False
        self._offer_box = None
        self._broken_box = None      # the message after an update that left two versions
        self._offer_timer = QTimer(self, singleShot=True, interval=WAIT_MS, timeout=self._offer_due)
        self._update_note = ("", 0.0)    # the check's result on the button itself, until then (where the click was)

    UPDATE_TEXT = {
        "current": N_("Fog Translate is up to date."),
        "dirty": N_("Cannot update: files in the program folder were changed."),
        "branch": N_("Cannot update: not on the \"main\" branch."),
        "ahead": N_("Cannot update: the program folder has its own commits."),
        "moved": N_("The update is not the one that was checked any more – please check for updates again."),
        "busy": N_("Another Fog Translate is updating this folder right now – please try again in a moment."),
        "git": N_("Another git program is working in the program folder. Close it, then check for updates again. If none is "
                  "running: restart the PC, then delete the file .git\\%s."),
        "in the way": N_("Cannot update: the update brings \"%s\", and something of that name is in the program folder already. "
                         "Please move it away or rename it, then check for updates again."),
        "unfit": N_("The update cannot be installed in this folder (see log). The installed version stays as it is."),
        "error": N_("Update check failed (no connection to GitHub?)."),
    }

    UPDATE_BROKEN = N_(
        "Update incomplete: the program files are not certain to be of one version. Only files that look like the "
        "update are taken back, each one looked at again right before; your own changes are left alone as far as "
        "possible.\n\n"
        "1. Close programs that have files of the program folder open, then check for updates again.\n"
        "2. If this message stays: \"git status\" in the program folder shows the files. First copy your own files somewhere "
        "else. Then \"git stash -u\" puts all changes aside. Check for updates again, and copy your own files back one by "
        "one. Do not use \"git stash pop\": it brings back half-written files of the update too.\n"
        "3. If git reports \"index.lock\": first close other git programs or restart the PC, then delete the file "
        ".git\\index.lock and go on with step 2.\n\n"
        "Until then Fog Translate does not start again.")

    def _update_button(self):
        """The button says what the next click does."""
        c, text, on = self._update, tr("Check for updates"), True
        if self._downloading:
            text, on = "%s %d %%" % (tr("Downloading …"), self._percent), False
        elif self._setup_file is not None:
            text = tr("Install and restart")
        elif self._release is not None:
            text = tr("Download update")
        elif c is not None and c.state == "behind":
            text = tr("Update and restart")
        elif c is not None and c.state == "newer":
            text = tr("Open download page")
        elif self._update_note[1] > time.monotonic():
            text = self._update_note[0]
        self.update_btn.setText(text)
        self.update_btn.setEnabled(on)

    def _self_updating(self) -> bool:
        """The installed .exe on Windows updates itself from the releases (relupdate.py)."""
        from . import update
        return update.frozen() and sys.platform == "win32"

    # ---- after the start: look once, then a pop-up or by itself
    def look_after_start(self):
        """Locked settings: the defaults apply, not the saved choice (perhaps "off") – no look by itself then; the
        button still works."""
        mode = self.settings["update_mode"]
        if self._self_updating() and mode != "off" and not self.settings.locked:
            QTimer.singleShot(LOOK_AFTER_MS[mode], self._quiet_check)

    def _quiet_check(self):
        if self.settings["update_mode"] == "off" or self._release is not None or self._downloading:
            return
        from . import relupdate
        import threading
        threading.Thread(target=lambda: self.results.put(("offer", relupdate.check(__version__))), name="update",
                         daemon=True).start()

    def _offer_found(self, value):
        """Nothing new or no connection: only the log says so – nobody asked."""
        state, rel, detail = value
        log.info("Update-Prüfung nach dem Start: %s %s", state, detail)
        if state == "error" and self._looks_failed < len(LOOK_AGAIN_MS):
            QTimer.singleShot(LOOK_AGAIN_MS[self._looks_failed], self, self._quiet_check)
            self._looks_failed += 1
        if state != "available" or self._release is not None:
            return
        self._release = self._offer = rel
        self._update_button()
        self._offer_due()

    def _quiet_moment(self) -> bool:
        """Nothing a pop-up or a restart would interrupt: no DBD, no marking, no assistant, no check by hand."""
        from . import window
        return (window.find_game() is None and self.picker is None and self._offer_box is None
                and getattr(self, "wizard", None) is None and not self._downloading)

    def _offer_due(self):
        """The next step of a found update, in a quiet moment – else looked at again every ``WAIT_MS``."""
        self._offer_timer.stop()
        mode = self.settings["update_mode"]
        if self._agreed == "auto" and mode != "auto":              # switched off while it was downloading
            self._offer, self._agreed = self._release, ""
        if not self._agreed and (self._offer is None or mode == "off"):
            self._offer = None
            return
        if self._agreed and self._setup_file is None:
            return                                                  # still downloading: _release_downloaded goes on
        if not self._quiet_moment():
            self._offer_held = True
            self._offer_timer.start()
        elif self._offer_held:                                      # quiet again: only if it stays so (DBD restarts)
            self._offer_held = False
            self._offer_timer.start()
        elif self._agreed:
            self._offer_install()
        elif mode == "auto" and self.settings["update_tried"] != self._offer.version:
            self._offer_accept("auto")
        else:
            self._offer_ask()

    def _offer_accept(self, how: str):
        self._offer, self._agreed = None, how
        if self._setup_file is not None:
            self._offer_due()
        else:
            self._release_download()

    def _offer_install(self):
        by_itself, self._agreed = self._agreed == "auto", ""
        if by_itself:
            # a setup that fails starts this version again: without this note on disk it would try for ever
            self.settings["update_tried"] = self._release.version
            if not self.settings.save():
                self._offer = self._release
                self._offer_ask()
                return
        self._release_install()

    def _offer_ask(self):
        """The pop-up. With the window in the tray or minimised only a note; it follows once the window is open."""
        rel = self._offer
        if not self.isVisible() or self.isMinimized():
            if self.tray is not None and not self._offer_told:
                self._offer_told = True
                self.tray.showMessage(tr("Update available"),
                                      tr("Fog Translate %s is here – open the window to install it.") % rel.version)
            self._offer_timer.start()
            return
        text = tr("Fog Translate %s is here (installed: %s). Download and install it now? The program closes and "
                  "starts again.") % (rel.version, __version__)
        if self.settings["update_tried"] == rel.version:
            text = tr("The automatic installation of this update did not finish.") + "\n\n" + text
        self._offer = None                                          # asked once per start; the button stays
        box = self._offer_box = QMessageBox(self)
        box.setWindowTitle(tr("Update available"))
        box.setText(text)
        yes = box.addButton(tr("Install"), QMessageBox.ButtonRole.AcceptRole)
        later = box.addButton(tr("Later"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(later)                                 # Enter typed elsewhere must not install anything
        box.setEscapeButton(later)
        box.finished.connect(lambda _r: self._offer_answered(box.clickedButton() is yes, rel))
        box.open()

    def _offer_answered(self, yes: bool, rel):
        box, self._offer_box = self._offer_box, None
        if box is not None:
            box.deleteLater()
        if yes and self._release is rel and not self._downloading:
            self._offer_accept("ask")

    def _mode_changed(self, _index=None):
        self.settings["update_mode"] = self.update_mode.currentData()
        self.settings.save()

    def update_clicked(self):
        from . import update
        self._offer = None                                          # the button instead of the pop-up
        if self._setup_file is not None:
            self._release_install()
            return
        if self._release is not None:
            self._release_download()
            return
        c = self._update
        if c is not None and c.state == "behind":
            self._update_apply()
            return
        if c is not None and c.state == "newer":
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(update.download_page()))
            return
        self.update_btn.setEnabled(False)
        self.update_btn.setText(tr("Checking …"))
        import threading
        if self._self_updating():
            from . import relupdate
            work = lambda: self.results.put(("release", relupdate.check(__version__)))      # noqa: E731
        else:
            work = lambda: self.results.put(("update", update.check()))                    # noqa: E731
        threading.Thread(target=work, name="update", daemon=True).start()

    def _update_checked(self, c):
        self._update = c
        if c.state == "broken":
            self._update_is_broken()
        elif c.state == "behind":
            self._say(tr("Update available (%d changes).") % c.behind)
        elif c.state == "newer":
            self._say(tr("Version %s is available (installed: %s).") % (c.remote_version, __version__))
        else:
            if c.state == "git":
                self._say(self._git_text(c.detail), 60)
            elif c.state == "in the way":
                self._say(tr(self.UPDATE_TEXT[c.state]) % c.detail, 15)
            else:
                self._say(tr(self.UPDATE_TEXT.get(c.state, c.state)))
            self._note_update(c.state)
        self._update_button()
        log.info("Update-Prüfung: %s %s", c.state, c.detail)

    def _note_update(self, state: str, seconds: float = 6.0):
        """Nothing to install: say so on the button too – the status line is at the other end of the window, and
        the button only flickering looked as if nothing had happened (Saru, 11.11.2026)."""
        text = {"current": tr("Up to date"), "error": tr("Check failed")}.get(state)
        if text:
            self._update_note = (text, time.monotonic() + seconds)

    # the installed .exe: check → download → install, each on its own click
    def _release_checked(self, value):
        state, rel, detail = value
        self._release = rel
        if state == "available":
            self._say(tr("Version %s is available (installed: %s).") % (rel.version, __version__))
        else:
            state = "current" if state == "current" else "error"
            self._say(tr(self.UPDATE_TEXT[state]))
            self._note_update(state)
        self._update_button()
        log.info("Update-Prüfung: %s %s", state, detail)

    def _release_download(self):
        from . import relupdate
        from .config import data_dir
        rel, put, folder = self._release, self.results.put, data_dir()
        self._downloading, self._percent = True, 0
        self._update_button()
        self._say(tr("Downloading version %s …") % rel.version, 600)

        last = [0]

        def progress(got, size):
            percent = got * 100 // size
            if percent != last[0]:
                last[0] = percent
                put(("progress", percent))

        def work():
            try:
                put(("downloaded", (relupdate.download(rel, folder, progress=progress), rel.sha256)))
            except (OSError, ValueError) as e:
                log.warning("Update: Download fehlgeschlagen (%s: %s)", type(e).__name__, e)
                put(("downloaded", None))

        import threading
        threading.Thread(target=work, name="update", daemon=True).start()

    def _release_progress(self, percent: int):
        self._percent = percent
        self._update_button()

    def _release_downloaded(self, value):
        self._downloading = False
        self._setup_file = value
        if value is not None and self._agreed:
            self._update_button()
            self._offer_due()
            return
        self._agreed = ""
        if value is None:
            self._say(tr("Download failed or the file did not match its checksum – nothing was installed."))
        else:
            self._say(tr("Version %s is downloaded and checked. Click “Install and restart”.")
                      % self._release.version, 600)
        self._update_button()

    def _release_install(self):
        """Start the checked setup and end the program; the setup waits for that and starts the new version."""
        from . import relupdate
        from .config import data_dir
        path, sha = self._setup_file
        if self.running:
            self.toggle()
        if not self._count_the_rest():                   # the new version reads what is saved. Else no setup
            self._say(tr("Update failed (see log)."))
            self._update_button()
            log.warning("Update: Einstellungen nicht gespeichert, Setup nicht gestartet")
            return
        if not relupdate.start_setup(path, sha, data_dir()):
            self._setup_file = None
            self._say(tr("Update failed (see log)."))
            self._update_button()
            log.warning("Update: Setup nicht gestartet")
            return
        log.info("Update: Setup gestartet, Programm endet")
        self.quit()

    def _git_text(self, lock: str) -> str:
        """``lock``: the file in .git, as update.py names it."""
        return tr(self.UPDATE_TEXT["git"]) % lock.replace("/", "\\")

    def _update_is_broken(self):
        """The folder may hold two versions (update.py could not take it back): no restart, what to do instead. The next
        click tries again; start.bat starts nothing until then."""
        from . import update
        self._say(tr("Update incomplete"), 600)
        text = tr(self.UPDATE_BROKEN)
        lock = update.other_git()
        if lock:
            text = self._git_text(lock) + "\n\n" + text
        box = self._broken_box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("Update incomplete"))
        box.setText(text)
        box.open()

    def _update_apply(self):
        from . import update
        if self.running:
            self.toggle()
        found, self._update = self._update, None         # whatever comes of it: the next click looks again
        r = update.apply(update.ROOT, found.commit)
        if r.state == "broken":
            self._update_button()
            self._update_is_broken()
            log.error("Update: unvollständig, kein Neustart (%s: %s)", r.reason, r.detail)
            return
        if r.state != "done":
            self._update_button()
            text = self.UPDATE_TEXT.get(r.reason) if r.reason != "error" else None
            text = tr(text) if text else tr("Update failed (see log).")
            if r.reason == "git":
                self._say(self._git_text(r.detail), 60)
            else:
                self._say(text % r.detail if r.reason == "in the way" else text, 15)
            log.warning("Update: nicht installiert (%s: %s)", r.reason, r.detail)
            return
        log.info("Update installiert, Neustart")
        if self._count_the_rest():                       # saved: the new copy reads it. Else no restart by itself
            single.release()                             # the new copy must not take this one for a running one
            if update.restart() or not single.claim():   # not started, but another copy is there by now: it shows itself
                self.close()
                QApplication.quit()
                return
        self._say(tr("Update installed – please restart Fog Translate."))
