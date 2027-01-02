"""Control window and the Qt side of the loop."""
from __future__ import annotations

import html
import logging
import os
import queue
import sys
import time
from datetime import datetime

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import __version__, geometry, hotkey, i18n, icon, qtgeom, services, single, theme, translate, whatsnew, window
from .config import Settings, clean_key
from .engine import Engine
from .errlog import where
from .lines import ChatLine, Reply
from .i18n import N_, tr
from .looper import Looper
from .overlay import TranslationOverlay
from .picker import RegionPicker
from .statusview import HINTS, STATUS, View, view
from .theme import px
from .updateflow import MODES, WAIT_MS, UpdateFlow
from .widgets import (Check, Choices, Combo, FieldRow, MessageList, NoWheelSpinBox, Switch, SwitchRow, TextArea, box, button,
                      column_page, label, margins, message_html, name_and_note, nav_icon, rule, stepper)

log = logging.getLogger(__name__)

ERRORS, NOTICES = services.ERRORS, services.NOTICES


DOT = {"off": "muted", "on": "ok", "wait": "warn", "bad": "bad"}     # stopped, working, waiting, error → colour
THEME_LABELS = {"auto": N_("Automatic (Windows)"), "light": N_("Light"), "dark": N_("Dark")}
MIN_CAP, MAX_CAP = 10, 5000
COPIED_S = 2.0                   # "Copied" stands beside a suggested answer so long
SETTLE_S = 0.4                   # other answers stand there only since then: a key was still meant for the ones before
WARN_S = 20.0                    # a warning in place of the translations stays so long


class NoWorker:
    busy = False

    def submit(self, _img):
        return False


class MainWindow(UpdateFlow, QWidget):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.setWindowTitle("Fog Translate " + __version__)
        self.results: queue.Queue = queue.Queue()      # thread → window, emptied by a QTimer (no Qt signal)
        self.engine = Engine(settings, NoWorker())
        self._tests_open: set = set()                  # "Test service": sent, not counted yet
        self._late_tests: dict = {}                    # … by an assistant closed since → the queue its answer comes to
        self._test_of = ""                             # the service that is tested
        self._told_gone = ""
        self._listed: dict[str, list] = {}             # service → (id, name) it offered when last asked
        self.running = False
        self.looper: Looper | None = None
        self._asked = None                             # what the running translator was made of (``_asks``)
        self.game = None
        self.overlay = TranslationOverlay(settings["font_px"])
        self.overlay.hide_in_captures = bool(settings["hide_in_captures"])
        self.picker = None
        self.wizard = None
        self._init_update_state()
        self._news_since = ""        # after an update: the version used before, until its news are closed
        self._news_timer = QTimer(self, singleShot=True, interval=WAIT_MS, timeout=self._news_due)
        self.overlay_hidden = False  # hotkey / tray: translations hidden until toggled again
        self.tray = None
        self.hotkey = None
        self._copied = None          # (message, number of the answer, until when "Copied" stands beside it)
        self._answers, self._answers_from = None, 0.0        # (message, its answers) on screen, until when a key does nothing
        self._listed_replies, self._first_link = [], 0
        self.reply_keys = hotkey.ReplyKeys(settings["reply_keys"], self.copy_reply)
        self.overlay.hidden = lambda: self._follow_replies(None)
        self.overlay.chosen = self.copy_reply
        self._quitting = False
        self._preview_lines = None   # what it shows instead of the made-up one (a warning)
        self._preview_until = 0.0    # a made-up translation is on screen until then ("Preview")
        self._preview_box = None
        self._preview_place = None   # the place the user chose, on screen, when the preview began
        self._start_after_pick = False   # Start was clicked without a chat area: start once it is marked
        self._build()
        self.resize(px(1100), px(720))
        self.pump_timer = QTimer(self, interval=200, timeout=self._pump)
        self.pump_timer.start()
        s = self.settings
        if s["service"] in services.CONFIRMED_AS and s.has_key(s["service"]) and not s.accepted(s["service"]):
            self.engine.status = "unconfirmed"       # set up before, but its notice says something new
        self._refresh()

    # ---------------------------------------------------------------- UI
    def _build(self):
        """The window's contents, all made from the settings (built again on a language or design change): the
        sidebar, and beside it the head with the status, the page and the hint for the next step."""
        self.setObjectName("window")
        self.setStyleSheet(theme.sheet())
        self._looks = {}             # widget → style last set (set only when it changes)
        self._hint_step = ""
        root = margins(QHBoxLayout(self), 0, 0, 0, 0, 0)
        self.tabs = QStackedWidget()
        self.tabs.addWidget(self._translations_tab())
        self.service_tab = self._service_tab()
        self.tabs.addWidget(self.service_tab)
        self.tabs.addWidget(self._options_tab())
        root.addWidget(self._sidebar())
        main = margins(QVBoxLayout(), 0, 0, 0, 0, 0)
        root.addLayout(main, 1)
        main.addWidget(self._head())
        main.addWidget(self._news_card())
        main.addWidget(self.tabs, 1)
        main.addLayout(self._callout())
        self.tabs.currentChanged.connect(self._tab_changed)
        self._tab_changed(0)
        self._update_button()
        self._service_ui()

    def _tab_changed(self, index: int):
        self.nav[index].setChecked(True)
        self.title.setText(self.nav[index].text())

    def _sidebar(self):
        """The pages at the top; costs, assistant and updates at the bottom."""
        side = box("side")
        side.setFixedWidth(px(228))
        col = margins(QVBoxLayout(side), 10, 12, 10, 12, 2)
        brand = margins(QHBoxLayout(), 8, 2, 8, 12, 9)
        logo = QLabel()
        logo.setPixmap(icon.pixmap(px(22)))
        brand.addWidget(logo)
        brand.addWidget(label("Fog Translate", "brand"), 1)
        col.addLayout(brand)
        self.nav = []
        for n, (text, kind) in enumerate(((tr("Translations"), "messages"), (tr("Service"), "key"),
                                          (tr("Options"), "options"))):
            b = button(text, lambda n=n: self.tabs.setCurrentIndex(n), "nav")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setIcon(nav_icon(kind, self.devicePixelRatioF()))
            b.setIconSize(QSize(px(16), px(16)))
            col.addWidget(b)
            self.nav.append(b)
        col.addStretch(1)
        costs = margins(QVBoxLayout(), 9, 0, 9, 10, 6)
        self.costs = label("", "muted", wrap=True)
        self.today = QProgressBar()
        self.today.setTextVisible(False)
        costs.addWidget(self.costs)
        costs.addWidget(self.today)
        col.addLayout(costs)
        self.setup_btn = button(tr("Setup assistant"), self.open_setup, "nav")
        col.addWidget(self.setup_btn)
        self.update_btn = button("", self.update_clicked, "nav")
        self.update_btn.setToolTip("Fog Translate " + __version__)
        col.addWidget(self.update_btn)
        return side

    def _head(self):
        """The page's name, the status, "Mark chat area" and Start."""
        head = box("head")
        head.setMinimumHeight(px(54))
        self.head_row = row = margins(QHBoxLayout(head), 28, 8, 20, 8, 10)
        self.title = label("", "name")
        row.addWidget(self.title)
        self.pill = box("pill")
        self.pill.setMinimumHeight(px(22))
        inner = margins(QHBoxLayout(self.pill), 9, 2, 10, 2, 7)
        self.dot = QLabel()
        self.dot.setFixedSize(px(8), px(8))
        inner.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        self.status = QLabel()
        inner.addWidget(self.status, 1)
        row.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        self.pick_btn = button(tr("Mark chat area"), self.pick_region)
        self.run_btn = button(tr("Start"), self.toggle)
        row.addWidget(self.pick_btn)
        row.addWidget(self.run_btn)
        return head

    # ---- what is new, after an update until it is closed
    def _news_card(self):
        """Above the pages, inside the window: it covers nothing else on the screen. Hidden until ``_refresh`` – shown
        before it is in the window, it would be a window of its own."""
        self.news = QWidget()
        self.news.hide()
        outer = margins(QVBoxLayout(self.news), 28, 14, 20, 0, 0)
        card = box("card")
        col = margins(QVBoxLayout(card), 14, 10, 10, 12, 8)
        row = margins(QHBoxLayout(), 0, 0, 0, 0, 12)
        self.news_title = label("", "name", wrap=True)
        row.addWidget(self.news_title, 1)
        self.news_btn = button(tr("Close"), self._close_news)
        row.addWidget(self.news_btn)
        col.addLayout(row)
        self.news_text = label("", wrap=True)
        self.news_text.setTextFormat(Qt.TextFormat.RichText)
        col.addWidget(TextArea(self.news_text, px(150)))
        outer.addWidget(card)
        self._fill_news()
        return self.news

    def _fill_news(self):
        """→ the rows, as ``whatsnew.load`` gives them."""
        found = whatsnew.load(i18n.current(), self._news_since, __version__)
        rows = found or []
        if not rows:
            self._news_since = ""
        self.news_title.setText(tr("New since %s") % self._news_since)
        self.news_text.setText("".join('<p style="margin: 0 0 %dpx 0"><b>%s</b> %s<br>%s</p>' % (
            0 if row is rows[-1] else px(8), html.escape(row[1]), row[0], html.escape(row[2])) for row in rows))
        return found

    def _news_shown(self):
        self.news.setVisible(bool(self._news_since) and self.picker is None and self.wizard is None)

    def _close_news(self):
        """Only now they are seen: until then they come again at every start."""
        self._news_since = ""
        self._news_shown()
        self._news_seen()

    def _news_seen(self):
        self.settings["seen_version"] = __version__
        self.settings.save()

    def news_after_start(self):
        """Another version than the one used before: show what is new. Locked settings hold the defaults – nothing then."""
        if self.settings["seen_version"] != __version__:
            self._news_due()

    def _news_due(self):
        """In a quiet moment (no DBD, no marking, no assistant) with the window open – else looked at again. Nothing to
        show: the version is taken over at once; not when the file could not be read, then the next start tries again."""
        if not self.isVisible() or self.isMinimized() or not self._quiet_moment():
            self._news_timer.start()
            return
        self._news_since = self.settings["seen_version"]
        if self._fill_news() == []:
            self._news_seen()
        self._news_shown()

    def _callout(self):
        """The one thing to do next, with "Show me"; hidden while everything runs."""
        self.call_row = outer = margins(QVBoxLayout(), 28, 6, 20, 20, 0)
        self.call = box("call")
        row = margins(QHBoxLayout(self.call), 14, 10, 14, 10, 12)
        self.hint = label("", "name", wrap=True)
        row.addWidget(self.hint, 1)
        self.hint_btn = button(tr("Show me"), self._hint_clicked)
        row.addWidget(self.hint_btn)
        outer.addWidget(self.call)
        return outer

    def _translations_tab(self):
        """Page 1: what was translated, and beside it the picture last sent."""
        page = box("page")
        col = margins(QVBoxLayout(page), 0, 0, 0, 0, 0)
        cells = box("cells")
        row = margins(QHBoxLayout(cells), 0, 0, 0, 0, 0)
        self.cell_game, self.cell_service, self.cell_target, self.cell_last = (
            label("–", "name") for _ in range(4))
        for text, value in (("Dead by Daylight", self.cell_game), (tr("Service"), self.cell_service),
                            (tr("Translate to:").rstrip(" :："), self.cell_target),
                            (tr("Last answer"), self.cell_last)):
            cell = box("cell")
            inner = margins(QVBoxLayout(cell), 28 if value is self.cell_game else 20, 11, 12, 12, 1)
            inner.addWidget(label(text, "muted"))
            inner.addWidget(value)
            row.addWidget(cell, 1)
        col.addWidget(cells)
        body = margins(QHBoxLayout(), 0, 0, 0, 0, 0)
        left = margins(QVBoxLayout(), 28, 20, 20, 16, 10)
        self.history = MessageList()
        self.history.setPlaceholderText(tr("Translated messages appear here."))
        self.history.anchorClicked.connect(self._copy_clicked)
        left.addWidget(self.history, 1)
        self.shot_btn = button(tr("Show last capture"), self.show_last_picture)
        left.addWidget(self.shot_btn, 0, Qt.AlignmentFlag.AlignRight)
        body.addLayout(left, 1)
        body.addWidget(self._drawer())
        col.addLayout(body, 1)
        return page

    def _drawer(self):
        """The picture last sent to the service; closed until asked for."""
        self.drawer = box("drawer")
        self.drawer.setFixedWidth(px(340))
        col = margins(QVBoxLayout(self.drawer), 20, 14, 20, 16, 12)
        top = QHBoxLayout()
        self.shot_title = label("", "name", wrap=True)
        top.addWidget(self.shot_title, 1)
        top.addWidget(button(tr("Close"), self._close_drawer))
        col.addLayout(top)
        self._picture_view = QLabel()
        self._picture_view.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        col.addWidget(self._picture_view)
        col.addWidget(label(tr("Exactly this picture was sent. It is only kept in memory, never saved as a file."),
                            "muted", wrap=True))
        col.addStretch(1)
        self.drawer.hide()
        return self.drawer

    def _close_drawer(self):
        self.drawer.hide()
        self.shot_btn.show()

    def _field(self, text: str, *widgets):
        """A name over its field."""
        w = QWidget()
        col = margins(QVBoxLayout(w), 0, 0, 0, 0, 6)
        col.addWidget(label(text.rstrip(" :："), "name"))
        row = margins(QHBoxLayout(), 0, 0, 0, 0, 8)
        for n, part in enumerate(widgets):
            row.addWidget(part, 1 if n == 0 else 0)
        col.addLayout(row)
        return w

    def _service_tab(self):
        """Page 2: the service and what it needs."""
        s = self.settings
        page, col = column_page(whole=True)
        col.addWidget(label(tr("Service"), "name"))
        self.service = Choices([(sid, tr(text)) for sid, (text, _cloud) in services.SERVICES.items()])
        self.service.setCurrentIndex(self.service.findData(s["service"]))
        self.service.currentIndexChanged.connect(self._service_changed)
        col.addWidget(self.service)
        col.addSpacing(px(8))
        self.model = Combo()
        self.model.setSizeAdjustPolicy(Combo.SizeAdjustPolicy.AdjustToContents)
        self.model.activated.connect(self._settings_changed)
        self._edit_hooked = None
        self.models_btn = button(tr("Load models"), self._load_models)
        self.target = Combo()
        for code in translate.LANGUAGES:
            self.target.addItem("%s (%s)" % (tr(translate.LANGUAGES[code]), code.upper()), code)
        self.target.setCurrentIndex(list(translate.LANGUAGES).index(s["target"]))
        self.target.currentIndexChanged.connect(self._settings_changed)
        col.addWidget(FieldRow((self._field(tr("Model:"), self.model, self.models_btn), 3),
                               (self._field(tr("Translate to:"), self.target), 2)))
        col.addSpacing(px(8))
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.returnPressed.connect(self._save_key)
        self.key_btn = button(tr("Save"), self._save_key)
        self.key_delete = button(tr("Delete"), self._ask_delete_key)
        self._delete_box = None
        self.key_label = self._field(tr("API key:"), self.key, self.key_btn, self.key_delete)
        col.addWidget(self.key_label)
        self.key_link = label("", "muted", wrap=True)
        self.key_link.setOpenExternalLinks(True)
        self.key_link.setTextFormat(Qt.TextFormat.RichText)
        col.addWidget(self.key_link)
        col.addSpacing(px(4))
        col.addWidget(rule())
        self.notice = label("", "muted", wrap=True)
        col.addWidget(self.notice)
        self.accept = Check(tr("I understand"))
        self.accept.toggled.connect(self._accept_changed)
        col.addWidget(self.accept)
        col.addWidget(rule())
        self.daily_cap = NoWheelSpinBox()
        self.daily_cap.setRange(MIN_CAP, MAX_CAP)
        self.daily_cap.setSingleStep(50)
        self.daily_cap.setSuffix(tr(" requests per day"))
        self.daily_cap.setValue(int(s["daily_cap"]))
        self.daily_cap.valueChanged.connect(self._cap_changed)
        row = QHBoxLayout()
        row.addWidget(label(tr("Daily limit:").rstrip(" :："), "name"), 1)
        row.addWidget(stepper(self.daily_cap))
        col.addLayout(row)
        col.addWidget(rule())
        self.test_btn = button(tr("Test service"), self.test_service)
        col.addWidget(self.test_btn, 0, Qt.AlignmentFlag.AlignRight)
        col.addStretch(1)
        return page

    def _switch(self, col, text: str, on: bool, changed) -> Switch:
        switch = Switch(text)
        switch.setChecked(on)
        switch.toggled.connect(changed)
        col.addWidget(SwitchRow(text, switch))
        col.addWidget(rule())
        return switch

    def _options_tab(self):
        """Page 3: everything that is set once."""
        s = self.settings
        page, col = column_page()
        col.setSpacing(0)
        col.addWidget(label(tr("Translation window"), "name"))
        self.font_px = NoWheelSpinBox()
        self.font_px.setRange(10, 48)
        self.font_px.setPrefix(tr("text size "))
        self.font_px.setSuffix(tr(" px"))
        self.font_px.setValue(int(s["font_px"]))
        self.font_px.valueChanged.connect(self._look_changed)
        self.show_s = NoWheelSpinBox()
        self.show_s.setRange(3, 600)
        self.show_s.setSingleStep(5)
        self.show_s.setPrefix(tr("show for "))
        self.show_s.setSuffix(tr(" s"))
        self.show_s.setValue(int(float(s["show_s"])))
        self.show_s.valueChanged.connect(self._look_changed)
        self.preview_btn = button(tr("Preview"), self.preview_overlay)
        self.place_btn = button(tr("Choose position"), self.pick_spot)
        self.unplace_btn = button(tr("Reset position"), self.reset_spot)
        self.unplace_btn.setEnabled(s["overlay_spot"] is not None)
        for parts in ((stepper(self.font_px), stepper(self.show_s)),
                      (self.preview_btn, self.place_btn, self.unplace_btn)):
            row = margins(QHBoxLayout(), 0, 10, 0, 0, 10)
            for part in parts:
                row.addWidget(part)
            row.addStretch(1)
            col.addLayout(row)
        col.addSpacing(px(12))
        col.addWidget(rule())
        self.only_chat = self._switch(col, tr("Show translations only while the chat is visible"),
                                      bool(s["hide_without_chat"]), self._auto_changed)
        self.show_all = self._switch(col, tr("Also show messages already in my language"),
                                     bool(s["show_all"]), self._settings_changed)
        self.hide_caps = self._switch(col, tr("Hide the translation in screenshots and recordings"),
                                      bool(s["hide_in_captures"]), self._settings_changed)
        self.suggest = self._switch(col, tr("Suggest answers"), bool(s["suggest_replies"]), self._settings_changed)
        col.addSpacing(px(8))
        col.addWidget(label(tr("Three short answers in their language to the newest messages, each with its meaning. They come "
                               "shortly after the translation, with a second request to the same service: it gets the text of "
                               "up to three messages once more, without the senders' names. It counts toward the daily limit; "
                               "with Claude, Gemini or ChatGPT a new message then costs about 1.5 to 2.5 times as much "
                               "(estimated). The program only copies an answer, you paste and send it yourself."),
                            "muted", wrap=True))
        self.reply_held = Combo()
        for held in dict.fromkeys((*hotkey.REPLY_KEYS[:-1], s["reply_keys"], "")):
            self.reply_held.addItem(self._reply_keys_text(held) or tr("None (copy with a click)"), held)
        self.reply_held.setCurrentIndex(self.reply_held.findData(s["reply_keys"]))
        self.reply_held.activated.connect(self._reply_keys_changed)
        row = margins(QHBoxLayout(), 0, 12, 0, 0, 14)
        row.addWidget(self._field(tr("Keys that copy an answer:"), self.reply_held), 1)
        row.addStretch(1)
        col.addLayout(row)
        if s["hide_hotkey"]:
            col.addSpacing(px(10))
            col.addWidget(label(tr("%s hides and shows the translations.") % i18n.keys(s["hide_hotkey"]), "muted", wrap=True))
        col.addSpacing(px(26))
        col.addWidget(label(tr("Program"), "name"))
        col.addSpacing(px(4))
        self.auto_start = self._switch(col, tr("Start automatically when Fog Translate opens"),
                                       bool(s["auto_start"]), self._auto_changed)
        self.background = self._switch(
            col, tr("Also read while DBD is in the background (only while no window covers the chat)"),
            bool(s["read_background"]), self._settings_changed)
        self.to_tray = self._switch(col, tr("Keep running in the tray when I close the window"),
                                    bool(s["close_to_tray"]), self._settings_changed)
        self.language = Combo()
        self.language.addItem(tr("Automatic (Windows)"), "auto")
        for code, name in i18n.LANGS.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(s["ui_language"])))
        self.language.activated.connect(self._language_changed)
        self.theme = Combo()
        for name, text in THEME_LABELS.items():
            self.theme.addItem(tr(text), name)
        self.theme.setCurrentIndex(max(0, self.theme.findData(s["theme"])))
        self.theme.activated.connect(self._theme_changed)
        fields = margins(QHBoxLayout(), 0, 14, 0, 0, 14)
        fields.addWidget(self._field(tr("Language:"), self.language), 1)
        fields.addWidget(self._field(tr("Appearance:"), self.theme), 1)
        self.update_mode = Combo()
        for name, text in MODES.items():
            self.update_mode.addItem(tr(text), name)
        self.update_mode.setCurrentIndex(self.update_mode.findData(s["update_mode"]))
        self.update_mode.activated.connect(self._mode_changed)
        self.update_field = self._field(tr("When there is an update:"), self.update_mode)
        self.update_field.setVisible(self._self_updating())           # git and ZIP: only the button
        fields.addWidget(self.update_field, 1)
        col.addLayout(fields)
        col.addStretch(1)
        return page

    @staticmethod
    def _reply_keys_text(held: str) -> str:
        return i18n.keys(held) + "+1 / 2 / 3" if held else ""

    def _reply_keys_changed(self, _index=None):
        self.settings["reply_keys"] = self.reply_held.currentData()
        self.settings.save()
        self.reply_keys.stop(QApplication.instance())
        self.reply_keys = hotkey.ReplyKeys(self.settings["reply_keys"], self.copy_reply)

    def _language_changed(self, _index=None):
        """Another language: build the window's contents again (they are all made from the settings)."""
        code = self.language.currentData()
        if code == self.settings["ui_language"]:
            return
        self.settings["ui_language"] = code
        self.settings.save()
        i18n.set_language(code)
        self.rebuild()

    def rebuild(self):
        tab = self.tabs.currentIndex()
        # the old layout and its widgets go with this parent – later: one of them may be what was just clicked
        self._old = QWidget()
        self._old.setLayout(self.layout())
        self._old.deleteLater()
        self._build()
        self.tabs.setCurrentIndex(tab)                 # the language is chosen on a tab: stay there
        self.setWindowTitle("Fog Translate " + __version__)
        if self.tray is not None:
            self._act_window.setText(tr("Show window"))
            self._act_quit.setText(tr("Quit"))
        self._render_history()
        self._refresh()

    def _theme_changed(self, _index=None):
        self.settings["theme"] = self.theme.currentData()
        self.settings.save()
        theme.apply(QApplication.instance(), self.settings["theme"])
        # texts with a link keep the link colour they were made with (a pale link on white after dark → light,
        # Saru 11.11.2026): build the contents again, as for another language; the list's colours follow too
        self.rebuild()

    def windows_look_changed(self):
        """Windows went light or dark while the program runs: "auto" follows."""
        if self.settings["theme"] == "auto":
            before = theme.colours()
            theme.apply(QApplication.instance(), "auto")
            if theme.colours() is not before:
                self.rebuild()

    def _auto_changed(self, _on=None):
        """Neither box changes what is sent, so the look thread keeps running."""
        self.settings["auto_start"] = self.auto_start.isChecked()
        self.settings["hide_without_chat"] = self.only_chat.isChecked()
        self.settings.save()
        if self.running:
            self._refresh_overlay()

    def can_auto_start(self) -> bool:
        """Start by itself only when a click on Start would work: area marked, notice confirmed, key there."""
        return bool(self.settings["auto_start"] and not self.running and self.wizard is None and not self.next_step())

    def next_step(self) -> str:
        """What Start still needs: "notice" (not confirmed), "key" (none there), "region" (not marked) or ""."""
        s = self.settings
        service = s["service"]
        if not s.accepted(service):
            return "notice"
        if services.is_cloud(service) and not s.has_key(service):
            return "key"
        if s["region"] is None:
            return "region"
        return ""

    def _go(self, step: str):
        """Bring the place where ``step`` is done to the front."""
        if step == "region":
            self.pick_region()
            return
        self.tabs.setCurrentWidget(self.service_tab)
        {"notice": self.accept, "key": self.key, "cap": self.daily_cap, "model": self.model,
         "service": self.service}[step].setFocus()

    def _guide(self, step: str):
        """Start or the test cannot work yet: show where the missing step is done, and say what it is."""
        self._go(step)
        if step == "notice":
            self._say(tr("Please confirm the notice for this service first."))
        elif step == "key":
            self._say(tr("Please paste an API key first."))

    def _hint_clicked(self):
        if self._hint_step:
            self._go(self._hint_step)

    def _take_typed_key(self):
        """A key typed but not saved yet is saved before it is needed (Start, test)."""
        if clean_key(self.key.text()):
            self._save_key()

    def auto_start_now(self) -> bool:
        if not self.can_auto_start():
            return False
        log.info("Automatic start")
        self.toggle()
        return self.running

    def _look_changed(self, _value=None):
        self.settings["font_px"] = int(self.font_px.value())
        self.settings["show_s"] = float(self.show_s.value())
        self.settings.save()
        changed = self.overlay.font_main.pixelSize() != self.settings["font_px"]
        self.overlay.set_font_px(self.settings["font_px"])
        if changed and self.isVisible():
            self.preview_overlay(3.0)                  # the new size is seen at once, with or without the game
        elif self.running:
            self._refresh_overlay()

    def _stop_and_warn(self, kind: str):
        """Only dearer models are left (Saru, 26.12.2026) or Google takes no "do not store": stop until the user decides, and
        say so where it is seen – in the window, as a note of the tray icon and, over the game, in place of a translation."""
        log.warning("Stopped: %s", {"dearer": "no cheap model left"}.get(kind, "Google refuses store: false"))
        self.running = False
        self._stop_looper()
        text = tr(ERRORS[kind])
        if self.tray is not None:
            self.tray.showMessage("Fog Translate", text)
        game = window.find_game()
        if game is not None and not game.minimized and not self.overlay_hidden:
            self.preview_overlay(WARN_S, [ChatLine("Fog Translate", text, "", text, True)])

    def preview_overlay(self, seconds: float = 6.0, lines=None):
        """Show a made-up translation where the real ones appear – in the middle of the screen without the game or
        a marked area. Nothing is read or sent for it."""
        game = window.find_game()
        box = self.engine.region_on_screen(game) if game is not None and not game.minimized else None
        if box is None:
            g = QApplication.primaryScreen().geometry()
            x, y, w, h = qtgeom.from_qt((g.x(), g.y(), g.width(), g.height()), qtgeom.ratio())
            box = (x + w // 3, y + h // 2, w // 3, 1)
        self._preview_box = box
        self._preview_lines = lines
        self._preview_place = self._spot_on_screen(game) if game is not None and not game.minimized else None
        self._preview_until = time.monotonic() + seconds
        self._refresh_overlay()

    # ---------------------------------------------------------------- test, tray, hotkey
    def test_service(self):
        """One request with a made-up chat picture: shows whether key, model and service work, and how fast."""
        self._take_typed_key()
        service = self.settings["service"]
        step = self.next_step()
        if step in ("notice", "key"):                  # the test needs no chat area
            self._guide(step)
            return
        test = self.engine.take_place(service)
        if test is None:
            self._say(tr(STATUS["cap"]))
            return
        self.test_btn.setEnabled(False)
        self._tests_open.add(test)
        self._test_of = service
        self._say(tr("Testing %s …") % tr(services.SERVICES[service][0]), 120)
        settings, put = self.settings, self.results.put
        import threading
        try:
            threading.Thread(target=lambda: put(("test", (test, services.test_request(settings, None, service)))),
                             name="test", daemon=True).start()
        except Exception as e:                         # not sent, so not counted; the button works again
            put(("test", (test, translate.TranslateError("other", type(e).__name__))))

    def _tested(self, test, outcome):
        self.test_btn.setEnabled(True)
        if test in self._tests_open:                   # else ``_count_the_rest`` has counted it
            self._tests_open.remove(test)
            services.settle_test(self.settings, self.engine, test, outcome)
        if getattr(outcome, "kind", "") == "changed" or self._test_of != self.settings["service"]:
            self._test_until = 0                       # another service was chosen meanwhile: nothing to say about this one
            return
        if isinstance(outcome, translate.TranslateError):
            self._test_text = tr("Test failed: %s") % tr(ERRORS.get(outcome.kind, outcome.kind))
        else:
            self._test_text = (tr("Test OK – %d of 3 messages read in %.1f s.")
                               % (min(3, len(outcome.lines)), outcome.seconds))
        log.info("Test: %s (%s)", self._test_text, getattr(outcome, "detail", "") or "-")
        self._test_until = datetime.now().timestamp() + 15

    def toggle_overlay(self):
        self.overlay_hidden = not self.overlay_hidden
        self._refresh_overlay()
        self._tray_texts()

    def setup_tray(self, app):
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QMenu, QSystemTrayIcon
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return False
        self.tray = QSystemTrayIcon(icon.icon(), self)
        self.tray.setToolTip("Fog Translate")
        menu = QMenu()
        self._act_window = QAction(tr("Show window"), menu, triggered=self.shown_again)
        self._act_run = QAction(tr("Start"), menu, triggered=self.toggle)
        self._act_overlay = QAction(tr("Hide translations"), menu, triggered=self.toggle_overlay)
        self._act_quit = QAction(tr("Quit"), menu, triggered=self.quit)
        for a in (self._act_window, self._act_run, self._act_overlay):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(self._act_quit)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.shown_again()
                                    if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()
        self._tray_texts()
        return True

    def _tray_texts(self):
        if self.tray is None:
            return
        self._act_run.setText(tr("Stop") if self.running else tr("Start"))
        self._act_overlay.setText(tr("Show translations") if self.overlay_hidden else tr("Hide translations"))

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit(self):
        self._quitting = True
        self.close()

    def setup_hotkey(self, app):
        from .hotkey import Hotkey
        self.hotkey = Hotkey(self.settings["hide_hotkey"], self.toggle_overlay)
        return self.hotkey.start(app)

    def open_setup(self):
        """The setup assistant (also shown by itself at the very first start). The window waits for it: one place at a time
        decides about service, key and confirmation."""
        from .wizard import SetupWizard
        if self.wizard is not None:
            self.shown_again()
            return
        if self.running:
            self.toggle()
        self.wizard = SetupWizard(self.settings, self._setup_done, relang=self.rebuild, engine=self.engine,
                                  late=self._late_tests)
        self.wizard.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.wizard.show()
        self.wizard.raise_()
        self.wizard.activateWindow()

    def _setup_done(self):
        """Take over what the assistant stored."""
        self.wizard = None
        s = self.settings
        self._filling = True
        self.service.setCurrentIndex(self.service.findData(s["service"]))
        self.target.setCurrentIndex(self.target.findData(s["target"]))
        self._filling = False
        self._service_ui()
        if self.running and (self.engine.asks_another_service() or self._key_replaced()):
            self._start_worker()              # built again meanwhile (another language), so choosing it above changed nothing
        self.tabs.setCurrentIndex(0)
        self._refresh()
        self.show_window()

    def _cap_changed(self, value: int):
        self.settings["daily_cap"] = int(value)
        self.settings.save()
        if self.settings.requests_today(datetime.now().strftime("%Y-%m-%d")) < value:
            self.engine.cap_raised()
        self._refresh()

    def _service_ui(self):
        """Model list, key row and notice for the service marked here (the assistant may have chosen another one)."""
        s = self.settings
        service = self.service.currentData()
        self._shown_service = service                      # what the page says belongs to this one, whatever is chosen later
        self._filling = True
        self.model.clear()
        pulled = dict(self._listed.get(service, [])) if service == "ollama" else {}
        for mid, text in services.model_choices(service):
            self.model.addItem(pulled.get(mid) or tr(text), mid)      # already there: no size of a download
        self.model.ensurePolished()                        # its own choices are always readable (+ the margins of the edit)
        self.model.setMinimumWidth(max(px(180), self.model.sizeHint().width() + 4))
        for mid, text in self._listed.get(service, []):
            if self.model.findData(mid) < 0:
                self.model.addItem(text, mid)
        current = s[services.MODEL_SETTING[service]]
        i = self.model.findData(current)
        if i < 0:
            self.model.addItem(current, current)
            i = self.model.count() - 1
        self.model.setCurrentIndex(i)
        self.model.setEditable(service != "claude")
        edit = self.model.lineEdit()
        if edit is not None and edit is not self._edit_hooked:
            edit.editingFinished.connect(self._settings_changed)
            self._edit_hooked = edit
        if edit is not None and i18n.current() == "zh":
            edit.setFont(self.model.font())                # the sheet does not reach it: Windows would mix its fonts
        if edit is not None:
            edit.setCursorPosition(0)                      # a long name shows its beginning
        cloud = services.is_cloud(service)
        for w in (self.key_label, self.key, self.key_btn, self.key_link):
            w.setVisible(cloud)
        self._key_states()
        self.key.clear()
        self.key.setPlaceholderText(self._key_word(service) or tr("Paste API key"))
        if cloud:
            url = services.KEY_URL[service]
            text = '%s <a href="%s">%s</a>' % (tr("Get a key:"), url, url)
            url = services.BILLING_URL.get(service)
            if url:
                text += '<br>%s <a href="%s">%s</a>' % (tr("Turn on billing:"), url, url)
            text += '<br>%s <a href="%s">PRIVACY.md</a>' % (tr("Privacy:"), services.PRIVACY_URL)
            self.key_link.setText(text)
        self.notice.setText(tr(NOTICES[service]))
        self.accept.setText(tr(services.ACCEPT.get(service, "I understand")))
        self.accept.setVisible(cloud)
        self.accept.setChecked(s.accepted(service))
        self._filling = False

    def _key_word(self, service: str) -> str:
        saved = self.settings.key_saved(service)
        return "" if saved is None else tr("saved") if saved else tr("for this session only")

    def _key_states(self):
        """"saved" beside each service that has its key."""
        for row, sid in zip(self.service.rows, services.SERVICES):
            row.state.setText(self._key_word(sid))
        self.key_delete.setVisible(self.settings.has_stored_key(self.settings["service"]))

    def _model_text(self) -> str:
        i = self.model.currentIndex()
        text = self.model.currentText().strip()
        if i >= 0 and self.model.itemText(i) == text and self.model.itemData(i):
            return str(self.model.itemData(i))
        return name_and_note(text)[0]                      # edited beside the size of the download

    def _service_changed(self):
        self.settings["service"] = self.service.currentData()
        self.settings.save()
        self._service_ui()
        self._confirmed_now()
        if self.running:
            self._start_worker()
        self._refresh()

    def _confirmed_now(self):
        """The notice is confirmed, or another service is chosen: "please confirm" is no longer true."""
        if self.engine.status == "unconfirmed" and self.settings.accepted(self.settings["service"]):
            self.engine.status = "idle"

    def _settings_changed(self):
        if getattr(self, "_filling", False):
            return
        s = self.settings
        service = self._shown_service                      # the assistant may have chosen another one meanwhile
        s["target"] = self.target.currentData()
        model = self._model_text()
        if services.valid_model(service, model):
            s[services.MODEL_SETTING[service]] = model
        if s["show_all"] != self.show_all.isChecked():
            s["show_all"] = self.show_all.isChecked()
            self._render_history()
        if s["suggest_replies"] != self.suggest.isChecked():
            s["suggest_replies"] = self.suggest.isChecked()
            self._render_history()
        s["read_background"] = self.background.isChecked()
        s["hide_in_captures"] = self.hide_caps.isChecked()
        s["close_to_tray"] = self.to_tray.isChecked()
        self.overlay.hide_in_captures = s["hide_in_captures"]
        s.save()
        self._confirmed_now()
        if self.running and self._asks() != self._asked:   # what only the window shows is read at every look
            self._start_worker()
        self._refresh()

    def _asks(self) -> tuple:
        """What a translator is made of. Another one starts anew: what waits is dropped, what is being asked is asked again."""
        s, service = self.settings, self.settings["service"]
        return service, s[services.MODEL_SETTING[service]], s["target"], s["suggest_replies"], s.accepted(service), s.key_changes.get(service, 0)

    def _key_replaced(self) -> bool:
        """Another key was saved for the service that is translating (also by the assistant beside the window)."""
        service = self.settings["service"]
        return (self._asked is not None and self._asked[0] == service
                and self._asked[-1] != self.settings.key_changes.get(service, 0))

    def _accept_changed(self, on: bool):
        """Only a click on the box confirms or takes back. The assistant beside the window has the same box."""
        if not self._filling:
            self.settings.set_accepted(self._shown_service, on)
            if self.wizard is not None:
                self.wizard.show_confirmed()
            self._settings_changed()

    def _show_confirmed(self):
        """The box says what is stored, also when the assistant has just changed it."""
        self._filling = True
        self.accept.setChecked(self.settings.accepted(self._shown_service))
        self._filling = False

    def _load_models(self):
        """Ask the chosen service for its models – in a thread (up to 10 s without an answer)."""
        self._take_typed_key()
        settings, service, put = self.settings, self.settings["service"], self.results.put
        self.models_btn.setEnabled(False)
        import threading
        threading.Thread(target=lambda: put(("models", (service, services.list_models(settings, service)))),
                         name="models", daemon=True).start()

    def _models_loaded(self, service, found):
        self.models_btn.setEnabled(True)
        if isinstance(found, translate.TranslateError):
            self._say(tr(ERRORS.get(found.kind, found.kind)))
            return
        if not found:
            self._say(tr(ERRORS["model"]))
            return
        self._listed[service] = found
        if self._shown_service == service:
            self._service_ui()
        self._say(tr("%d models found.") % len(found) if getattr(found, "pictures", True) else tr(ERRORS["model"]))

    def _model_in_use(self) -> str:
        """The model the running translator found ("" = not known yet); says so once if the user's is gone."""
        chooser = getattr(self.engine.worker, "translator", None) if self.running else None
        gone = getattr(chooser, "replaced", "")
        if gone and gone != self._told_gone:
            self._say(tr("%s is no longer available – using %s instead.") % (gone, chooser.model), 30)
        self._told_gone = gone or self._told_gone
        return getattr(chooser, "model", "")

    def _save_key(self):
        text = clean_key(self.key.text())
        service = self._shown_service                      # the one it was typed for
        if not text or not services.is_cloud(service):
            return
        self.settings.set_api_key(service, text)
        self.key.clear()
        self.key.setPlaceholderText(self._key_word(service))
        self._key_states()
        if self.running and self._asks() != self._asked:
            self._start_worker()
        self._refresh()

    def _ask_delete_key(self):
        """Ask first, naming the service; Cancel is the default."""
        service = self.settings["service"]
        if self._delete_box is not None or not self.settings.has_stored_key(service):
            return
        box = self._delete_box = QMessageBox(self)
        box.setWindowTitle(tr("Delete API key"))
        box.setText(tr("Delete the stored API key for %s?") % tr(services.SERVICES[service][0]) + "\n\n"
                    + tr("It stays valid at the provider until you revoke it there."))
        yes = box.addButton(tr("Delete"), QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton(tr("Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.finished.connect(lambda _r: self._delete_answered(box.clickedButton() is yes, service))
        box.open()

    def _delete_answered(self, yes: bool, service: str):
        box, self._delete_box = self._delete_box, None
        if box is not None:
            box.deleteLater()
        if yes:
            self._delete_key(service)

    def _delete_key(self, service: str):
        if self.running and self.settings["service"] == service:
            self.toggle()                                  # stop first
        deleted = self.settings.delete_api_key(service)
        log.info("Access to %s %s", service, "deleted" if deleted else "not deleted: the settings cannot be written")
        self._service_ui()
        variable = self.settings.ENV_KEYS[service]
        if not deleted:
            self._say(tr("The API key could not be deleted: the settings file cannot be written. Please try again."), 30)
        elif os.environ.get(variable):
            self._say(tr("API key deleted. The one in the environment variable %s still applies – remove it there.")
                      % variable, 30)
        else:
            self._say(tr("API key deleted."))
        self._refresh()

    def show_last_picture(self):
        """The picture last sent to the service, exactly as cut out (only in memory, never a file)."""
        img = self.engine.last_sent
        if img is None:
            self._say(tr("Nothing sent yet – start first and wait for chat messages."))
            return
        from PySide6.QtGui import QImage, QPixmap
        import numpy as np
        rgb = np.ascontiguousarray(np.asarray(img)[..., 2::-1])
        h, w = rgb.shape[:2]
        pic = QPixmap.fromImage(QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy())
        self.shot_title.setText(tr("Sent capture – %d × %d px") % (w, h))
        room = int((self.drawer.width() - px(42)) * self.devicePixelRatioF())
        if w > room:
            pic = pic.scaledToWidth(room, Qt.TransformationMode.SmoothTransformation)
        pic.setDevicePixelRatio(self.devicePixelRatioF())
        self._picture_view.setPixmap(pic)
        self.drawer.show()
        self.shot_btn.hide()

    def _render_history(self):
        bar = self.history.verticalScrollBar()
        before = bar.value()
        at_end = before >= bar.maximum() - 4
        lines, replies = self.engine.messages()[-100:], bool(self.settings["suggest_replies"])
        listed = [r.text for ln in lines for r in ln.replies] if replies else []
        if listed != self._listed_replies:                   # new numbers: a click that began on the old list copies nothing
            self._first_link += len(self._listed_replies)
            self._listed_replies = listed
        self.history.setHtml(message_html(lines, self.settings["target"], replies, self._first_link))
        bar.setValue(bar.maximum() if at_end else before)       # reading older messages: stay there

    # ---------------------------------------------------------------- suggested answers
    def copy_reply(self, number: int):
        """A key was pressed, or the answer clicked: put that answer of the message on screen into the clipboard. Nothing else – the user pastes and
        sends it."""
        line = self.overlay.to_answer
        if line is None or not self.overlay.isVisible() or time.monotonic() < self._answers_from:
            return
        if not self._copy(line.replies[number].text):
            return
        self._copied = (line, number, time.monotonic() + COPIED_S)
        QTimer.singleShot(0, self._refresh_overlay)          # not within the key's message: this may give the keys back

    def _copy_clicked(self, url):
        number = url.path()
        if url.scheme() == "copy" and number.isdecimal() and 0 <= int(number) - self._first_link < len(self._listed_replies):
            self._copy(self._listed_replies[int(number) - self._first_link])

    def _copy(self, text: str) -> bool:
        board = QApplication.clipboard()
        board.setText(text)
        done = board.ownsClipboard()                         # another program may hold it; what is in it is never read
        if done:
            self.engine.copied(text)
        self._say(tr("Copied – paste the answer into the chat yourself.") if done else
                  tr("Not copied: another program is using the clipboard. Please try again."), 4.0)
        return done

    def _follow_replies(self, line):
        """The keys are registered only while the answers to ``line`` are on screen."""
        app = QApplication.instance()
        if line is None:
            self.reply_keys.stop(app)
        answers = None if line is None else (line.key(), line.replies)
        if answers != self._answers:
            self._answers_from = time.monotonic() + SETTLE_S if answers and self._answers else 0.0
            self._answers = answers
        works = line is not None and self.reply_keys.start(app)
        self.overlay.reply_keys = self._reply_keys_text(self.reply_keys.held) if works else ""
        held = self._copied
        shown = held is not None and line is not None and (held[0].key(), held[0].replies) == (line.key(), line.replies)
        self._copied = held if shown and time.monotonic() < held[2] else None
        self.overlay.copied = self._copied[1] if self._copied else None

    def _say(self, text: str, seconds: float = 15.0):
        """A message in the status line that stays readable for a moment (the line is rewritten 5× a second)."""
        self._test_text = text
        self._test_until = datetime.now().timestamp() + seconds
        self._show_status(text, "off")

    # ---------------------------------------------------------------- region
    def pick_region(self):
        """Take a still picture of the game (with our own windows out of the way) and mark the chat on it."""
        game = window.find_game()
        if game is None or game.minimized:
            self._start_after_pick = False
            self._say(tr("Open Dead by Daylight first (not minimised), then mark the chat area."))
            return
        self.overlay.hide()
        self.hide()                                    # our window must not be in the picture
        QTimer.singleShot(350, lambda: self._open_picker(game))

    def pick_spot(self):
        """Choose where the translations appear – on a still picture like the chat area: the translation window
        lets every click through but those on suggested answers, so it cannot be dragged."""
        game = window.find_game()
        if game is None or game.minimized:
            self._say(tr("Open Dead by Daylight first (not minimised), then choose the position."))
            return
        self._preview_until = 0.0
        self.overlay.hide()
        self.hide()
        QTimer.singleShot(350, lambda: self._open_picker(game, spot=True))

    def _spot_picked(self, rel):
        self.picker = None
        region = self.settings["region"]
        if rel is not None and region is not None and geometry.touches(rel, region):
            # the program never reads its own window: chat lines under it would be lost
            self._say(tr("That place covers the chat area – choose one next to it."))
        elif rel is not None:
            self.settings["overlay_spot"] = list(rel)
            self.settings.save()
            self.unplace_btn.setEnabled(True)
            self.preview_overlay()                     # show where they will be
        self._refresh()

    def reset_spot(self):
        """Back to the place right above the chat."""
        self.settings["overlay_spot"] = None
        self.settings.save()
        self.unplace_btn.setEnabled(False)
        self.preview_overlay()

    def _spot_on_screen(self, game):
        """The chosen place as a screen box, or None (none chosen, no game)."""
        rel = self.settings["overlay_spot"]
        if rel is None or game is None:
            return None
        cx, cy, cw, ch = game.client
        x, y, w, h = geometry.from_relative(rel, geometry.window_space(cw, ch))
        return cx + x, cy + y, w, h

    def _open_picker(self, game, spot=False):
        picture = None
        try:
            from .grab import Grabber
            grabber = Grabber()
            try:
                if window.still_there(game):
                    picture = grabber.grab(game.client)
                if picture is None or not window.still_there(game):      # hidden or moved: it shows what is behind it
                    picture = None
                    log.warning("Screenshot for marking: the game window is not there any more")
            finally:
                grabber.close()
        except Exception as e:
            log.error("Screenshot for marking failed: %s", where(e))
        self.show()
        if picture is None:
            self._start_after_pick = False
            self._say(tr("Could not take a picture of the game (see log)."))
            return
        log.info("Marking on a picture of %d x %d", picture.shape[1], picture.shape[0])
        if spot:
            self.picker = RegionPicker(
                picture, self._spot_picked, self.settings["overlay_spot"], tr("Position of the translations"),
                tr("Drag a box where the translations should appear – they start at its top left corner. "
                   "Not on the chat itself. Then click Save."))
        else:
            self.picker = RegionPicker(picture, self._picked, self.settings["region"])
        screen = QApplication.primaryScreen().availableGeometry()
        self.picker.start((screen.width(), screen.height()))

    def _picked(self, rel):
        self.picker = None
        asked, self._start_after_pick = self._start_after_pick, False
        if rel is not None:
            self.engine.new_area(rel)
            self.settings.save()
            if asked and not self.running:
                self.toggle()                 # Start was what the user clicked
            else:
                self.auto_start_now()
        self._refresh()

    # ---------------------------------------------------------------- loop
    def _start_looper(self):
        """(Re)start the look thread; it builds the translator itself, so the window never waits."""
        self._stop_looper()                      # first: a look thread still starting may set its worker until it is stopped
        self.engine.starting(NoWorker())         # … and this takes back what it set before
        settings, service = self.settings, self.settings["service"]
        self._asked = self._asks()
        game = window.find_game()
        log.info("Start: service %s, scale %.2f, game window %s, chat area %s", service, qtgeom.ratio(),
                 game.client if game else None, self.engine.region_on_screen(game))
        overlay = self.overlay
        self.looper = Looper(self.engine, lambda: services.make(settings, service), self.results.put, settings["look_s"],
                             own_rects=lambda: [r for r in (overlay.rect_on_screen,) if r])
        self.looper.start()

    def _stop_looper(self, wait: float = 0.0):
        if self.looper is not None:
            self.looper.stop()
            if wait:
                self.looper.join(wait)           # closing: let it end before the program does
            self.looper = None

    def _start_worker(self):            # settings changed while running
        if not self.settings.accepted(self.settings["service"]):
            # another cloud service, or the notice unticked: nothing goes out until it is confirmed
            self.running = False
            self._stop_looper()
            self.engine.starting(NoWorker())  # an answer still on its way is only counted, the notice stays
            self.engine.status = "unconfirmed"
            self.overlay.hide()
            return
        self._start_looper()

    def toggle(self):
        if self.wizard is not None:               # the tray icon works also now: first the assistant
            self.shown_again()
            return
        if self.running:
            self.running = False
            self._stop_looper()
            self.engine.status = "idle"
            self.overlay.hide()
        else:
            self._take_typed_key()
            step = self.next_step()
            if step:                              # not ready: lead to the missing step instead of a start that fails
                self._start_after_pick = step == "region"
                self._guide(step)
                return
            self._test_until = 0                  # an earlier message makes way for the status
            self.running = True
            self._start_looper()
        self._refresh()

    def shown_again(self):
        """The program was started a second time: bring what is open to the front."""
        front = self.picker or self.wizard
        if front is None:
            self.show_window()
        else:
            if front.isMinimized():
                front.showNormal()
            front.raise_()
            front.activateWindow()

    def _pump(self):
        if single.asked():
            self.shown_again()
        if self.running and self._key_replaced():
            self._start_worker()
        self._count_late_tests()
        while True:
            try:
                kind, value = self.results.get_nowait()
            except queue.Empty:
                break
            if kind == "update":
                self._update_checked(value)
            elif kind == "release":
                self._release_checked(value)
            elif kind == "offer":
                self._offer_found(value)
            elif kind == "progress":
                self._release_progress(value)
            elif kind == "downloaded":
                self._release_downloaded(value)
            elif kind == "test":
                self._tested(*value)
            elif kind == "models":
                self._models_loaded(*value)
            elif kind == "tick":
                self.game = value
            elif kind == "started":
                if value is self.looper:
                    self.engine.started()
            elif kind == "start_failed" and value.looper is self.looper:
                self.running = False
                self._stop_looper()
                self.engine.failed(value)
            elif kind == "answer":
                if self.engine.answer(value):
                    self._render_history()
                if not self.drawer.isHidden():
                    self.show_last_picture()               # open: always the latest
                if self.engine.last_counts:
                    log.info("Answer in %(seconds).2f s: %(read)d messages read, %(foreign)d foreign, %(new)d new, "
                             "%(replaced)d replaced", self.engine.last_counts)
                elif hasattr(value, "kind"):
                    # the detail is an HTTP status or the name of an error – never text of the chat or the key
                    log.info("Answer: error %s (%s)", value.kind, value.detail or "-")
                    if value.kind in ("dearer", "store") and self.running and self.engine.current(value):
                        self._stop_and_warn(value.kind)
                self.settings.save()
            elif kind == "replies":
                if self.engine.replied(value):
                    self._render_history()
                if hasattr(value, "kind"):                 # as above: never text of the chat or the key
                    log.info("Suggested answers: error %s (%s)", value.kind, value.detail or "-")
                    if value.kind == "store" and self.running and self.engine.current(value):
                        self._stop_and_warn(value.kind)
                else:
                    log.info("Suggested answers in %.2f s: for %d of %d messages", value.seconds,
                             sum(bool(ln.replies) for ln in value.lines), len(value.lines))
                self.settings.save()
        if self._update_note[0] and self._update_note[1] <= time.monotonic():
            self._update_note = ("", 0.0)
            self._update_button()                      # back to "Check for updates"
        preview_over = bool(self._preview_until) and self._preview_until <= time.monotonic()
        if preview_over:
            self._preview_until = 0.0
        if self.running or self._preview_until or preview_over:
            self._refresh_overlay()
        self._refresh()

    def _refresh_overlay(self):
        box = self.engine.region_on_screen(self.game)
        lines = (self.engine.visible() if self.running and box is not None and not self.overlay_hidden
                 and self.engine.chat_shown() else [])
        place = self._spot_on_screen(self.game)
        self.overlay.language = self.settings["target"]
        line = self.engine.to_answer(lines)
        if not lines and self._preview_until > time.monotonic():      # real translations come first
            lines, box, place = self._preview_lines or preview_lines(), self._preview_box, self._preview_place
            self.overlay.language = i18n.current()
            line = self.engine.to_answer(lines)
        if not lines or self.picker is not None:
            self.overlay.hide()
            return
        screen = QApplication.screenAt(self.overlay.geometry().center()) or QApplication.primaryScreen()
        g = screen.geometry()
        area = qtgeom.from_qt((g.x(), g.y(), g.width(), g.height()), qtgeom.ratio())
        if place is not None:
            self.overlay.show_lines(lines, lambda size: geometry.placed_spot(place, size, area), line,
                                    lambda rect: geometry.touches(rect, box), self._follow_replies)
        else:
            self.overlay.show_lines(lines, lambda size: geometry.overlay_spot(box, size, area), line,
                                    lambda rect: geometry.touches(rect, box), self._follow_replies)

    def _refresh(self):
        self._show_confirmed()
        e = self.engine
        from .change import MIN_TEXT_PX
        no_text = (e.gate.stats.get("text_px", MIN_TEXT_PX) < MIN_TEXT_PX or not e.gate.stats.get("chat", True))
        v: View = view(e.status, e.error, self.running, "" if self.running else self.next_step(), no_text)
        text = tr(ERRORS.get(e.error, e.error)) if v.error else tr(STATUS.get(v.status, v.status))
        now = datetime.now()
        if getattr(self, "_test_until", 0) > now.timestamp():
            text = self._test_text                       # the test's result stays readable for a moment
        self._show_status(text, v.look)
        self.run_btn.setText(tr("Stop") if self.running else tr("Start"))
        step, look, goal = v.step, v.look, v.goal
        hint = tr(HINTS[v.hint]) if v.hint else ""
        if look == "on" and self.settings["hide_hotkey"]:
            hint += " " + tr("%s hides and shows the translations.") % i18n.keys(self.settings["hide_hotkey"])
        self.hint.setText(hint)
        self._hint_step = goal
        self.hint_btn.setVisible(bool(goal))
        shown = bool(hint) and look != "on"
        self.call.setVisible(shown)
        self.call_row.setContentsMargins(px(28), px(6) if shown else 0, px(20), px(20) if shown else 0)
        self._news_shown()
        self._look(self.pick_btn, theme.button("primary") if step == "region" else "")
        self._look(self.run_btn, theme.button("danger") if self.running else theme.button("" if step else "primary"))
        self._tray_texts()
        self._show_cells()
        spent = float(self.settings["spent"].get(now.strftime("%Y-%m"), 0.0))
        today, cap = self.settings.requests_today(now.strftime("%Y-%m-%d")), int(self.settings["daily_cap"])
        self.today.setRange(0, cap)
        self.today.setValue(min(today, cap))
        self.costs.setText((tr("Today %d / %d requests · this month about $%.2f (estimated)")
                            % (today, cap, spent)).replace(" · ", "\n", 1))

    def _show_status(self, text: str, look: str):
        """A short status is a pill beside the page's name; a long message gets the whole width and wraps."""
        colour = theme.colours()[DOT[look]]
        long = self.status.fontMetrics().horizontalAdvance(text) > px(300)
        self.status.setWordWrap(long)
        self.status.setText(text)
        row = self.head_row
        row.setStretch(row.indexOf(self.pill), 1 if long else 0)
        row.setStretch(row.indexOf(self.pill) + 1, 0 if long else 1)           # the free space after it
        self._look(self.dot, "background: %s; border-radius: %dpx;" % (colour, px(8) // 2))
        self._look(self.pill, theme.fill(
            "QFrame#pill { background: %s; border-radius: 10px; } QLabel { color: %s; font-size: 12.5px; "
            "font-weight: 500; }" % ("transparent" if long else "$subtle", "$text" if long else colour)))

    def _show_cells(self):
        """The strip over the messages: game, service, language, speed."""
        s, e = self.settings, self.engine
        self.cell_game.setText("–" if not self.running else tr("Found") if self.game is not None else tr("Not found"))
        model = self._model_in_use() or s[services.MODEL_SETTING[s["service"]]]
        names = {**dict(services.model_choices(s["service"])), **dict(self._listed.get(s["service"], []))}
        self.cell_service.setText(name_and_note(tr(names.get(model, model)))[0])
        self.cell_target.setText(tr(translate.LANGUAGES[s["target"]]))
        self.cell_last.setText("%.1f%s" % (e.last_seconds, tr(" s")) if e.last_seconds > 0 else "–")

    def _look(self, widget, style: str):
        if self._looks.get(widget) != style:
            self._looks[widget] = style
            widget.setStyleSheet(style)

    def _count_late_tests(self, end: bool = False):
        """Tests of an assistant that is closed: each once its answer is there – or now, at the ``end`` of the program."""
        for answers in set(self._late_tests.values()):
            while not answers.empty():
                test, outcome = answers.get_nowait()
                if self._late_tests.pop(test, None) is not None:
                    services.settle_test(self.settings, self.engine, test, outcome)
        while end and self._late_tests:
            services.settle_test(self.settings, self.engine, self._late_tests.popitem()[0])

    def _count_the_rest(self) -> bool:
        """The program ends: count what came but was not handled yet, and what is still open. False: not saved."""
        self._count_late_tests(end=True)
        others = []
        while True:
            try:
                kind, value = self.results.get_nowait()
            except queue.Empty:
                break
            if kind == "answer":
                self.engine.answer(value)
            elif kind == "replies":
                self.engine.replied(value)
            elif kind == "test":
                self._tested(*value)
            else:
                others.append((kind, value))
        for item in others:                              # the program may stay (no restart, no setup): that waits for it
            self.results.put(item)
        self.engine.count_open()
        while self._tests_open:
            services.settle_test(self.settings, self.engine, self._tests_open.pop())
        if self.wizard is not None:
            self.wizard.count_the_rest()
        return self.settings.save()

    def closeEvent(self, event):
        if self.settings["close_to_tray"] and self.tray is not None and not self._quitting:
            event.ignore()                               # keep translating; the tray icon brings it back
            self.hide()
            return
        self._stop_looper(wait=2.0)
        self._count_the_rest()
        self.overlay.close()
        if self.hotkey is not None:
            self.hotkey.stop(QApplication.instance())
        self.reply_keys.stop(QApplication.instance())
        if self.tray is not None:
            self.tray.hide()
        super().closeEvent(event)
        QApplication.instance().quit()


def preview_lines() -> list:
    """What "Preview" shows: one made-up message, laid out like a real one – with answers to it when they are switched on."""
    return [ChatLine("Fog Translate", "Так выглядит перевод.", "ru", tr("This is how a translation looks."), True, replies=(
        Reply("Спасибо!", tr("Thank you!")), Reply("Хорошая игра!", tr("Good game!")), Reply("Ещё одну?", tr("One more?"))))]


def run(argv=None) -> int:
    import os
    # Qt coordinates = physical pixels, like the Win32 window rectangles and mss
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")
    if not single.claim():
        log.info("Already running")
        if not single.shown:                             # in another Windows session: its window cannot come up here
            app = QApplication.instance() or QApplication(argv or sys.argv)
            app.setWindowIcon(icon.icon())
            i18n.set_language(Settings()["ui_language"])
            QMessageBox.information(None, "Fog Translate", tr(
                "Fog Translate is already running elsewhere and uses these settings. Quit it there first, then start it "
                "again."))
        return 0
    icon.set_app_id()
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setWindowIcon(icon.icon())
    settings = Settings()
    i18n.set_language(settings["ui_language"])
    theme.apply(app, settings["theme"])
    from . import relupdate, update
    relupdate.claim_mutex()                              # the setup waits for it when it updates the program
    if update.frozen():
        from .config import data_dir
        relupdate.clean_update_folder(data_dir())        # a setup still there was installed or not wanted
    app.setQuitOnLastWindowClosed(False)                 # the window may hide to the tray; closeEvent quits
    win = MainWindow(settings)
    win.setup_tray(app)
    if win.setup_hotkey(app):
        log.info("Hotkey %s hides/shows the translations", settings["hide_hotkey"])
    app.styleHints().colorSchemeChanged.connect(lambda _s: QTimer.singleShot(0, win.windows_look_changed))
    win.show()
    from . import wizard
    if wizard.wanted(settings):
        win.open_setup()
    else:
        win.auto_start_now()
    win.news_after_start()
    if settings.locked:
        win._say(tr("The settings could not be read – another program may be using the file. Nothing is saved until "
                    "Fog Translate is started again."), 60)
    win.look_after_start()
    code = app.exec()
    single.release()                                     # last, after everything was saved: the next copy reads that
    return code
