"""The look of the windows: laid out like Saru's program Duet (quiet surfaces, hairlines, one accent for state), in the
colours of the Fog tools.
The translation overlay keeps its own dark design.

``apply`` chooses the design for the whole program: Qt's Fusion style, a palette and the matching title bar.
"auto" is light or dark like Windows. ``sheet`` is the style sheet of our windows, made from the same colours.
Sizes in the code and in the sheet are for 100 % scaling; ``px`` turns them into this screen's.
"""
from __future__ import annotations

import re

from . import i18n

# mist, slate and ember: the colours of the Fog tools (Fog Launch, the Fog Forge site, the shared icons)
COLOURS = {
    "light": {"bg": "#f7f9f9", "side": "#eef2f2", "surface": "#ffffff", "subtle": "#e9eeee", "hover": "#e0e7e7",
              "line": "#dde5e5", "line2": "#c3cfd0", "text": "#17222a", "muted": "#526367", "accent": "#96561f",
              "soft": "#fbeede", "ok": "#2b7045", "warn": "#80590a", "warn_soft": "#fdf3e6", "warn_line": "#ecd2b2",
              "bad": "#b5322a", "strong": "#e39a55", "strong2": "#edac6d", "on_strong": "#1a1006",
              "on_badge": "#ffffff",       # the language badges: their text, then the colours
              "badges": ("#2a7365", "#a3561c", "#6a58b0", "#a83f66", "#2f6690", "#75600f")},
    "dark": {"bg": "#11171a", "side": "#0c1113", "surface": "#182125", "subtle": "#1e292e", "hover": "#243136",
             "line": "#222e33", "line2": "#34444a", "text": "#dfe8e8", "muted": "#93a5a8", "accent": "#eaa25d",
             "soft": "#33281d", "ok": "#86c79a", "warn": "#e5c15a", "warn_soft": "#261f18", "warn_line": "#5a4128",
             "bad": "#ef7d70", "strong": "#eaa25d", "strong2": "#f0b377", "on_strong": "#1a1006",
             "on_badge": "#11171a",
             "badges": ("#6fbfae", "#eaa25d", "#a99be0", "#df8aa6", "#7fb2d9", "#d6c05c")},
}
THEMES = ("auto",) + tuple(COLOURS)
_design = "dark"         # the design now in use, a key of COLOURS
_scale = 1.0             # this screen's dots per inch / 96 (1 when Qt scales the windows itself)

# the fonts Windows has for Japanese, Chinese and Korean are named too: its own choice has jagged small letters
FONTS = ("Segoe UI", "Yu Gothic UI", "Microsoft YaHei UI", "Malgun Gothic")
# In front, not after Segoe UI: Qt keeps one list of further fonts per first font and size, so two lists that both begin
# with Segoe UI (window and translations) would get the order of whichever was used first.
CHINESE_FONTS = ("Microsoft YaHei UI", "Segoe UI", "Yu Gothic UI", "Malgun Gothic")
SHEET = """
* { font-family: $fonts; font-size: 14px; }
QWidget { color: $text; }
QWidget#window, QWidget#page { background: $bg; }
QWidget#side { background: $side; border-right: 1px solid $line; }
QWidget#head, QWidget#cells { background: $bg; border-bottom: 1px solid $line; }
QWidget#cell { border-right: 1px solid $line; }
QWidget#card { background: $surface; border: 1px solid $line; border-radius: 8px; }
QWidget#drawer { background: $surface; border-left: 1px solid $line; }
QWidget#call { background: $warn_soft; border: 1px solid $warn_line; border-radius: 8px; }
QFrame#rule { background: $line; border: 0; }
QScrollArea { background: transparent; border: 0; }
QLabel { background: transparent; }
QLabel[kind="name"], QRadioButton { font-weight: 600; }
QLabel[kind="brand"] { font-size: 15px; font-weight: 600; }
QLabel[kind="muted"] { color: $muted; font-size: 12.5px; }
QWidget#choice { border-radius: 7px; }
QWidget#choice:hover { background: $subtle; }
QWidget#choice[sel="true"] { background: $soft; }
QRadioButton { spacing: 8px; }
QRadioButton::indicator { width: 12px; height: 12px; border: 1px solid $muted; border-radius: 7px; background: $surface; }
QRadioButton::indicator:focus { border-color: $text; }
QRadioButton::indicator:checked { width: 6px; height: 6px; border: 4px solid $accent; background: $surface; }
QPushButton { background: $surface; border: 1px solid $line2; border-radius: 6px; padding: 5px 12px;
  font-size: 13px; font-weight: 500; }
QPushButton:hover { background: $subtle; }
QPushButton:pressed { background: $hover; }
QPushButton:focus { border-color: $accent; }
QPushButton:disabled { color: $muted; background: $subtle; border-color: $line; }
QPushButton[kind="nav"] { background: transparent; border: 1px solid transparent; color: $muted; text-align: left;
  padding: 5px 8px; font-size: 13.5px; font-weight: 400; }
QPushButton[kind="nav"]:hover { background: $hover; color: $text; }
QPushButton[kind="nav"]:checked { background: $hover; color: $text; font-weight: 500; }
QPushButton[kind="nav"]:focus { border-color: $accent; }
QPushButton[kind="step"] { padding: 5px 0; min-width: 28px; max-width: 28px; }
QLineEdit, QSpinBox, QComboBox { background: $surface; border: 1px solid $line2; border-radius: 6px;
  padding: 4px 9px; font-size: 13.5px; selection-background-color: $accent; selection-color: $bg; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: $accent; }
QComboBox { padding-right: 26px; }
QComboBox::drop-down { border: 0; width: 24px; }
QComboBox::down-arrow { image: none; }
QComboBox QLineEdit { border: 0; padding: 0; background: transparent; }
QComboBox QAbstractItemView { background: $surface; border: 1px solid $line2; outline: 0; padding: 3px;
  selection-background-color: $hover; selection-color: $text; }
QTextBrowser { background: transparent; border: 0; }
QProgressBar { background: $line2; border: 0; border-radius: 2px; min-height: 4px; max-height: 4px; }
QProgressBar::chunk { background: $accent; border-radius: 2px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: $line2; border-radius: 3px; margin: 2px; min-height: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QToolTip { background: $surface; color: $text; border: 1px solid $line2; }
"""
# set on a single button, over the sheet
BUTTONS = {
    "primary": "QPushButton { background: $strong; border-color: $strong; color: $on_strong; } "
               "QPushButton:hover, QPushButton:pressed { background: $strong2; border-color: $strong2; } "
               "QPushButton:focus { border-color: $accent; } "
               "QPushButton:disabled { background: $subtle; border-color: $line; color: $muted; }",
    "danger": "QPushButton { background: transparent; border-color: transparent; color: $bad; } "
              "QPushButton:hover { background: $subtle; } QPushButton:focus { border-color: $accent; }",
}


def colours() -> dict:
    """The colours of the design now in use."""
    return COLOURS[_design]


def px(n: float) -> int:
    """A size given for 100 % scaling, on this screen."""
    return max(1, round(n * _scale)) if n > 0 else 0


def fill(template: str) -> str:
    """``$name`` → colour, ``12px`` → this screen's size."""
    c = colours()
    text = re.sub(r"\$(\w+)", lambda m: c[m.group(1)], template)
    return re.sub(r"(\d+(?:\.\d+)?)px", lambda m: "%dpx" % px(float(m.group(1))), text)


def fonts(language: str) -> tuple:
    """The fonts for a text in ``language``, the first that has a sign draws it. The Japanese font has only some of the
    Chinese signs: before the Chinese one it would mix two fonts within a word."""
    return CHINESE_FONTS if language.lower().split("-")[0] == "zh" else FONTS


def sheet() -> str:
    return fill(SHEET.replace("$fonts", ", ".join('"%s"' % f for f in fonts(i18n.current()))))


def button(kind: str) -> str:
    return fill(BUTTONS[kind]) if kind else ""


def badge_colour(code: str, design: str = "") -> str:
    """The same language always has the same colour; the frequent ones differ from each other."""
    known = ("ru", "ko", "ja", "zh", "en", "es")
    code = code.lower()
    badges = COLOURS[design or _design]["badges"]
    return badges[known.index(code) if code in known else sum(map(ord, code)) % len(badges)]


def palette(name: str):
    """What the sheet does not name (check boxes, radio buttons, links, placeholders) comes from here."""
    from PySide6.QtGui import QColor, QPalette
    c = COLOURS[name]
    p = QPalette()
    for role, key in {"Window": "bg", "WindowText": "text", "Base": "surface", "AlternateBase": "subtle",
                      "Text": "text", "Button": "surface", "ButtonText": "text", "BrightText": "text",
                      "Highlight": "accent", "HighlightedText": "bg", "Accent": "accent", "ToolTipBase": "surface",
                      "ToolTipText": "text", "PlaceholderText": "muted", "Link": "accent", "LinkVisited": "accent",
                      "Light": "line2", "Midlight": "line", "Mid": "line2", "Dark": "muted"}.items():
        p.setColor(getattr(QPalette.ColorRole, role), QColor(c[key]))
    for role in ("WindowText", "Text", "ButtonText"):
        p.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), QColor(c["muted"]))
    return p


def apply(app, name: str) -> str:
    """Set the design; returns the name used ("auto" for anything unknown)."""
    global _design, _scale
    from PySide6.QtCore import Qt
    name = name if name in THEMES else "auto"
    hints = app.styleHints()
    if name == "auto":
        hints.setColorScheme(Qt.ColorScheme.Unknown)                 # back to what Windows says
        _design = "dark" if hints.colorScheme() == Qt.ColorScheme.Dark else "light"
    else:
        _design = name
        hints.setColorScheme(Qt.ColorScheme.Dark if name == "dark" else Qt.ColorScheme.Light)      # the title bar
    if app.style().objectName().lower() != "fusion":
        app.setStyle("Fusion")
    app.setPalette(palette(_design))
    screen = app.primaryScreen()
    _scale = max(1.0, screen.logicalDotsPerInch() / 96.0) if screen is not None else 1.0
    return name


def is_dark(app) -> bool:
    from PySide6.QtGui import QPalette
    return app.palette().color(QPalette.ColorRole.Window).lightness() < 128
