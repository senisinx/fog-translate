"""The setup assistant shown at the first start: choose a service, enter and test its API key, confirm the notice.

Three short pages in an ordinary window. Keys are stored the same way as from the main window (encrypted with
DPAPI, ``Settings.set_api_key``); "Test" sends only the made-up sample chat (``translate.sample_picture``).
Skipping is always possible – everything can be set later in the main window.
"""
from __future__ import annotations

import html
import logging
import queue
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import i18n, models, ollama, services, theme, translate
from .config import clean_key
from .engine import Engine
from .errlog import where
from .i18n import N_, tr
from .statusview import STATUS
from .theme import px
from .widgets import Check, ChoiceRow, Combo, box as surface, margins, rule

log = logging.getLogger(__name__)

ABOUT = {
    "claude": N_("Best at slang and difficult scripts. Needs a paid API key; with the "
              "recommended model a request costs a fraction of a cent."),
    "gemini": N_("Needs a paid API key: a Google project with active billing. Only for users aged 18 or older. With the "
              "recommended model a request usually costs less than a cent."),
    "openai": N_("ChatGPT through the OpenAI API. Needs a paid API key – a ChatGPT subscription does not include it. "
              "With the recommended model a request costs a fraction of a cent."),
    "ollama": N_("Free, nothing leaves your PC. Needs Ollama installed, a vision model pulled and a "
              "graphics card with about 8 GB."),
}


def wanted(settings) -> bool:
    """Show the assistant at start: never finished or skipped, and nothing is set up yet (a locked settings file
    says nothing about that)."""
    if settings["setup_done"] or settings.locked:
        return False
    has_key = any(settings.has_stored_key(s) for s in services.KEY_SETTING)
    return not has_key and settings["region"] is None


class SetupWizard(QWidget):
    def __init__(self, settings, done=None, make=None, relang=None, engine=None, late=None):
        super().__init__(None, Qt.WindowType.Window)
        self.setWindowTitle(tr("Fog Translate – setup"))
        self.settings = settings
        self._done = done or (lambda: None)
        self._relang = relang or (lambda: None)       # the language was changed here: the main window follows
        self._make = make                             # injectable for tests
        self._finished = False
        self._engine = engine or Engine(settings, None)      # the daily limit is one with that of the main window
        self._open: dict = {}                         # tests sent, not counted yet → the service
        self._late = late                             # the window counts what is still open here when this one is closed
        self._results: queue.Queue = queue.Queue()
        self._looks: queue.Queue = queue.Queue()      # what was found out about Ollama
        self._looking = None                          # the look under way; an older one says nothing any more
        self._timer = QTimer(self, interval=150, timeout=self._pump)
        self._build()
        self.resize(px(580), px(600))

    def _build(self):
        self.setObjectName("window")
        self.setStyleSheet(theme.sheet())
        self.pages = QStackedWidget()
        self.pages.addWidget(self._page_service())
        self.pages.addWidget(self._page_key())
        self.pages.addWidget(self._page_finish())

        self.back_btn = QPushButton(tr("Back"), clicked=self.back)
        self.next_btn = QPushButton(tr("Next"), clicked=self.next)
        self.next_btn.setDefault(True)
        self.next_btn.setStyleSheet(theme.button("primary"))
        self.skip_btn = QPushButton(tr("Skip setup"), clicked=self.skip)
        buttons = margins(QHBoxLayout(), 22, 12, 22, 14, 8)
        buttons.addWidget(self.skip_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.back_btn)
        buttons.addWidget(self.next_btn)
        root = margins(QVBoxLayout(self), 0, 0, 0, 0, 0)
        root.addWidget(self.pages, 1)
        root.addWidget(rule())
        root.addLayout(buttons)
        self._show_page(0)

    def _language_changed(self, _index=None):
        """Another language: the pages are built again (what was chosen so far is kept in the settings)."""
        code = self.language.currentData()
        if code == self.settings["ui_language"]:
            return
        self.settings["service"] = self.service()
        self.settings["target"] = self.target.currentData()
        self.settings["ui_language"] = code
        self.settings.save()
        i18n.set_language(code)
        self._old = QWidget()                          # the old pages go with this parent, once this click is over
        self._old.setLayout(self.layout())
        self._old.deleteLater()
        self._build()
        self.setWindowTitle(tr("Fog Translate – setup"))
        self._relang()

    # ---------------------------------------------------------------- pages
    @staticmethod
    def _big(text):
        return "<span style='font-size:%dpx; font-weight:600'>%s</span>" % (px(19), text)

    def _title(self, text):
        label = QLabel(self._big(text))
        label.setTextFormat(Qt.TextFormat.RichText)
        return label

    def _page_service(self):
        page = QWidget()
        box = margins(QVBoxLayout(page), 22, 20, 22, 12, 12)
        box.addWidget(self._title(tr("1 of 3 · Which translation service?")))
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("Language:")))
        self.language = Combo()
        self.language.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.language.addItem(tr("Automatic (Windows)"), "auto")
        for code, name in i18n.LANGS.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(self.settings["ui_language"])))
        self.language.activated.connect(self._language_changed)
        top.addWidget(self.language)
        top.addStretch(1)
        box.addLayout(top)
        intro = QLabel(tr("Fog Translate sends a picture of the chat to a service that reads and translates it. "
                          "Choose one – you can change it any time."))
        intro.setWordWrap(True)
        box.addWidget(intro)
        self.group = QButtonGroup(self)
        self.radios = {}
        card = surface("card")
        rows = margins(QVBoxLayout(card), 1, 1, 1, 1, 0)
        for sid, (label, _cloud) in services.SERVICES.items():
            radio = QRadioButton(tr(label))
            radio.setChecked(sid == self.settings["service"])
            self.group.addButton(radio)
            self.radios[sid] = radio
            if len(self.radios) > 1:
                rows.addWidget(rule())
            rows.addWidget(ChoiceRow(radio, tr(ABOUT[sid]), below=True))
        box.addWidget(card)
        lang = QHBoxLayout()
        lang.addWidget(QLabel(tr("Translate to:")))
        self.target = Combo()
        self.target.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for code, name in translate.LANGUAGES.items():
            self.target.addItem("%s (%s)" % (tr(name), code.upper()), code)
        self.target.setCurrentIndex(list(translate.LANGUAGES).index(self.settings["target"]))
        lang.addWidget(self.target)
        lang.addStretch(1)
        box.addLayout(lang)
        box.addStretch(1)
        return page

    def _page_key(self):
        page = QWidget()
        box = margins(QVBoxLayout(page), 22, 20, 22, 12, 12)
        self.key_title = self._title("")
        self.key_title.setWordWrap(True)
        box.addWidget(self.key_title)
        self.key_help = QLabel()
        self.key_help.setWordWrap(True)
        self.key_help.setOpenExternalLinks(True)
        self.key_help.setTextFormat(Qt.TextFormat.RichText)
        box.addWidget(self.key_help)
        box.addWidget(self._ollama_steps())
        row = QHBoxLayout()
        self.key = QLineEdit()
        self._key_for = ""                            # the service whose page is shown
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText(tr("Paste your API key"))
        self.test_btn = QPushButton(tr("Test"), clicked=self.test)
        row.addWidget(self.key, 1)
        row.addWidget(self.test_btn)
        box.addLayout(row)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        box.addWidget(self.notice)
        self.accept = Check(tr("I understand"))
        self.accept.toggled.connect(self._accept_changed)
        box.addWidget(self.accept)
        self.result = QLabel()
        self.result.setWordWrap(True)
        box.addWidget(self.result)
        box.addStretch(1)
        return page

    def _ollama_steps(self):
        """The command to copy and "Check again", for the page of Ollama."""
        self.steps = QWidget()
        col = margins(QVBoxLayout(self.steps), 0, 0, 0, 0, 8)
        self.pull = QWidget()
        rows = margins(QVBoxLayout(self.pull), 0, 0, 0, 0, 8)
        self.pull_model = Combo()
        self.pull_model.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        wanted = self.settings["ollama_model"]
        own = [] if models.is_open(wanted) or not ollama.valid_model(wanted) else [wanted]
        for name in own + [m for m in ollama.SUGGESTED if m not in own]:
            self.pull_model.addItem(services.ollama_label(name), name)
        self.pull_model.currentIndexChanged.connect(self._pull_command)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Model:")))
        row.addWidget(self.pull_model)
        row.addStretch(1)
        rows.addLayout(row)
        self.command = QLineEdit()
        self.command.setReadOnly(True)
        self.copy_btn = QPushButton(tr("Copy"), clicked=self._copy_command)
        row = QHBoxLayout()
        row.addWidget(self.command, 1)
        row.addWidget(self.copy_btn)
        rows.addLayout(row)
        self._pull_command()
        col.addWidget(self.pull)
        self.again_btn = QPushButton(tr("Check again"), clicked=self._check_again)
        col.addWidget(self.again_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self.auto_btn = QPushButton(tr("Choose the model automatically"), clicked=self._automatic_model)
        col.addWidget(self.auto_btn, 0, Qt.AlignmentFlag.AlignLeft)
        return self.steps

    def _page_finish(self):
        page = QWidget()
        box = margins(QVBoxLayout(page), 22, 20, 22, 12, 12)
        box.addWidget(self._title(tr("3 of 3 · Almost done")))
        text = QLabel("%s<br><br><b>1.</b> %s<br><b>2.</b> %s<br><br>%s<br><br>%s" % (
            tr("Two steps are left, in the main window:"),
            tr("Open Dead by Daylight and go to a lobby where the chat is visible."),
            tr("Click “Mark chat area”, drag a box around the whole chat and click “Save”."),
            tr("Fog Translate then starts by itself – from now on every time you open it."),
            tr("Translations appear above the chat while it is visible. Ctrl+Alt+T hides and shows them.")))
        text.setTextFormat(Qt.TextFormat.RichText)
        text.setWordWrap(True)
        box.addWidget(text)
        box.addStretch(1)
        return page

    # ---------------------------------------------------------------- flow
    def service(self) -> str:
        return next(sid for sid, radio in self.radios.items() if radio.isChecked())

    def _show_page(self, index: int):
        self.pages.setCurrentIndex(index)
        if index == 1:
            self._fill_key_page()
        self._buttons()

    def _fill_key_page(self):
        service = self.service()
        cloud = services.is_cloud(service)
        name = services.SERVICES[service][0]
        name = tr(name)
        self.key_title.setText(self._big("%s · %s" % (tr("2 of 3"), tr("API key for %s") % name if cloud else name)))
        if cloud:
            url = services.KEY_URL[service]
            stored = self.settings.key_saved(service) is True
            pay = services.BILLING_URL.get(service)
            self.key_help.setText('%s <a href="%s">%s</a>%s<br>%s%s' % (
                tr("Get a key here:"), url, url,
                '<br>%s <a href="%s">%s</a>' % (tr("Turn on billing:"), pay, pay) if pay else "",
                tr("It is stored encrypted on this PC (Windows DPAPI) and only ever sent to this service."),
                "<br><b>%s</b>" % tr("A key is already saved – leave the field empty to keep it.") if stored else ""))
            self.notice.setText(tr(services.NOTICES[service]))
        else:
            self.notice.setText(tr("Nothing leaves your PC with Ollama."))
        if self._key_for != service:                  # a key typed for one service never goes to another
            self.key.clear()
        self._key_for = service
        self._key_placeholder(service)
        self.key.setVisible(cloud)
        self.accept.setText(tr(services.ACCEPT.get(service, "I understand")))
        self.accept.setVisible(cloud)
        self.accept.setChecked(self.settings.accepted(service) if cloud else True)
        self.result.setText("")
        self._looking = None
        if cloud:
            self.steps.hide()
            self.test_btn.show()
        else:
            self._look_at_ollama()

    # ---------------------------------------------------------------- Ollama: how far is it, what is next
    def _look_at_ollama(self):
        """Ask Ollama on this PC once, in a thread. Nothing is sent to it but the question for its models."""
        look = self._looking = object()
        port, wanted, put = int(self.settings["ollama_port"]), self.settings["ollama_model"], self._looks.put
        self.key_help.setText(tr("Looking for Ollama …"))
        self.pull.hide()
        self.test_btn.hide()                           # one next step at a time
        self.steps.show()
        self.auto_btn.hide()
        self.again_btn.show()
        self.again_btn.setEnabled(False)

        def work():
            try:
                put((look, ollama.look(port, wanted)))
            except Exception as e:                     # never "looking" for ever
                log.error("Ollama: %s", where(e))
                put((look, ollama.Look("server")))
        try:
            threading.Thread(target=work, name="ollama", daemon=True).start()
        except RuntimeError:                           # no more threads: "Check again" works
            put((look, ollama.Look("server")))
        self._timer.start()

    def _looked(self, look, found):
        if look is not self._looking:                  # another service, or asked again meanwhile
            return
        self._looking = None
        if found.kind == "ready":
            text = "<b>%s</b>" % (tr("Ready. Model: %s") % html.escape(found.model))
        elif found.kind == "text":
            text = "<b>%s</b>" % (tr("The model set in the program, %s, cannot read pictures.") % html.escape(found.model))
        elif found.kind == "model":
            text = "<b>%s</b><br>%s" % (
                tr("Ollama is running, but has no model yet that can read pictures."),
                tr("Next step: open a command prompt and run this command. When the download is done, click “Check again”."))
        else:
            text = "<b>%s</b><br>%s" % (
                tr("Ollama does not answer on this PC (port %d).") % int(self.settings["ollama_port"]),
                tr("Next step: install Ollama from %s and start it, then click “Check again”. No key is needed.")
                % '<a href="https://ollama.com">ollama.com</a>')
        self.key_help.setText(text)
        self.pull.setVisible(found.kind == "model")
        self.again_btn.setEnabled(True)
        self.again_btn.setVisible(found.kind != "text")
        self.auto_btn.setVisible(found.kind == "text")
        self.steps.setVisible(found.kind != "ready")
        self.test_btn.setVisible(found.kind == "ready")

    def _check_again(self):
        self.result.setText("")
        self._look_at_ollama()

    def _automatic_model(self):
        """Only on this click: a model the user has set stays otherwise."""
        old = self.pull_model.findData(self.settings["ollama_model"])
        if self.settings["ollama_model"] not in ollama.SUGGESTED and old >= 0:
            self.pull_model.removeItem(old)            # it is there, and no help
        self.settings["ollama_model"] = models.AUTO
        self.settings.save()
        self._check_again()

    def _pull_command(self, _index=None):
        self.command.setText("ollama pull " + self.pull_model.currentData())
        self.copy_btn.setText(tr("Copy"))

    def _copy_command(self):
        QApplication.clipboard().setText(self.command.text())
        self.copy_btn.setText(tr("Copied"))

    def _key_placeholder(self, service: str):
        kept = self.settings.key_saved(service)
        self.key.setPlaceholderText(tr("Paste your API key") if kept is None
                                    else tr("saved") if kept else tr("for this session only"))

    def _accept_changed(self, on: bool):
        """A click on the box holds at once, also for a test under way. (Filled from the settings it changes nothing.)"""
        if on != self.settings.accepted(self._key_for):
            self.settings.set_accepted(self._key_for, on)
            self.settings.save()
        self._buttons()

    def show_confirmed(self):
        """The main window beside this one has the same box: this one says what is stored."""
        if self._key_for:
            self.accept.setChecked(self.settings.accepted(self._key_for))

    def _buttons(self):
        index = self.pages.currentIndex()
        self.back_btn.setEnabled(index > 0)
        self.next_btn.setText(tr("Finish") if index == 2 else tr("Next"))
        ok = True
        if index == 1 and services.is_cloud(self.service()):
            ok = self.accept.isChecked()
        self.next_btn.setEnabled(ok)
        self.test_btn.setEnabled(ok)

    def _store(self) -> bool:
        """Take what the pages show into the settings (the box: ``_accept_changed``). True unless a cloud service still
        has no key."""
        s = self.settings
        service = self.service()
        s["service"] = service
        s["target"] = self.target.currentData()
        if services.is_cloud(service):
            text = clean_key(self.key.text())
            if text:
                s.set_api_key(service, text)
                self.key.clear()
                self._key_placeholder(service)
        s.save()
        return not services.is_cloud(service) or s.has_key(service)

    def next(self):
        index = self.pages.currentIndex()
        if index == 0:
            self.settings["service"] = self.service()
            self._show_page(1)
        elif index == 1:
            if not self._store():
                self.result.setText(tr("Please paste an API key first – or use “Skip setup” and add it later."))
                return
            self._show_page(2)
        else:
            self._end()

    def back(self):
        self._show_page(max(0, self.pages.currentIndex() - 1))

    def skip(self):
        self._end()

    def _end(self):
        if self._finished:
            return
        self._finished = True
        self._timer.stop()
        self._leave_tests()
        self.settings["setup_done"] = True
        self.settings.save()
        self.close()
        self._done()

    def _leave_tests(self):
        """Closed before the answer to the test came, or before it was looked at: it counts all the same, once."""
        if self._late is None:
            self.count_the_rest()
        else:
            self._late.update(dict.fromkeys(self._open, self._results))
            self._open.clear()

    def count_the_rest(self):
        """… and at the end of the program it does not wait for the answer."""
        while True:
            try:
                self._tested(*self._results.get_nowait())
            except queue.Empty:
                break
        while self._open:
            services.settle_test(self.settings, self._engine, self._open.popitem()[0])

    def closeEvent(self, event):
        if not self._finished:                         # closed with ×: like "Skip setup"
            self._finished = True
            self._timer.stop()
            self._leave_tests()
            self.settings["setup_done"] = True
            self.settings.save()
            self._done()
        super().closeEvent(event)

    # ---------------------------------------------------------------- test
    def test(self):
        if not self._store():
            self.result.setText(tr("Please paste an API key first."))
            return
        test = self._engine.take_place(self.service())
        if test is None:
            self.result.setText(tr(STATUS["cap"]))
            return
        self.test_btn.setEnabled(False)
        self._open[test] = self.service()
        self.result.setText(tr("Testing …"))
        settings, make, service, put = self.settings, self._make, self.service(), self._results.put
        try:
            threading.Thread(target=lambda: put((test, services.test_request(settings, make, service))),
                             name="setup-test", daemon=True).start()
        except Exception as e:                         # not sent, so not counted; the button works again
            put((test, translate.TranslateError("other", type(e).__name__)))
        self._timer.start()

    def _pump(self):
        try:
            self._looked(*self._looks.get_nowait())
        except queue.Empty:
            pass
        if not self._open and self._looking is None:
            self._timer.stop()
        try:
            self._tested(*self._results.get_nowait())
        except queue.Empty:
            return

    def _tested(self, test, outcome):
        of = self._open.pop(test, None)
        if of is not None:                             # else ``count_the_rest`` has counted it
            services.settle_test(self.settings, self._engine, test, outcome)
        if not self._open and self._looking is None:
            self._timer.stop()
        if of is not None and of != self.service():    # another service was chosen meanwhile: nothing to say about this one
            pass
        elif getattr(outcome, "kind", "") == "changed":
            self.result.setText("")
        elif isinstance(outcome, translate.TranslateError):
            self.result.setText("<b>%s</b>" % (tr("Test failed: %s")
                                               % tr(services.ERRORS.get(outcome.kind, outcome.kind))))
            if outcome.kind in ("server", "model") and self._key_for == "ollama" and not self._finished:
                self._look_at_ollama()                 # what the page says is no longer true: what is next now?
        else:
            self.result.setText("<b>%s</b> %s" % (tr("It works."), tr("%d of 3 sample messages read in %.1f s.")
                                                  % (min(3, len(outcome.lines)), outcome.seconds)))
        self._buttons()
