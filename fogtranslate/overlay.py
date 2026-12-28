"""The translation window: frameless, always on top, click-through, never takes focus.

It shows up in screenshots and recordings (Saru's wish). The program never reads it back: the look thread blacks
out its rectangle (``grab.blank``). Optionally (``hide_in_captures``) it is excluded from capture on Windows
(``WDA_EXCLUDEFROMCAPTURE``, own window only).
"""
from __future__ import annotations

import sys

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import qtgeom, theme
from .i18n import current, tr
from .lines import ChatLine
from .widgets import language_code, paint_badge

PAD = 12
ROW_GAP = 1
MSG_GAP = 10
MAX_W = 720
FOG = theme.COLOURS["dark"]              # always the dark design, whatever the windows use
BG = QColor(FOG["bg"])
BG.setAlpha(232)
LINE = QColor(FOG["line2"])
SENDER = QColor(FOG["muted"])
TEXT = QColor("#eef3f3")
ORIGINAL = QColor(FOG["muted"])


def exclude_from_capture(widget, on: bool) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    user32.SetWindowDisplayAffinity.restype = ctypes.c_int
    # 0x11 = WDA_EXCLUDEFROMCAPTURE, 0 = WDA_NONE
    return bool(user32.SetWindowDisplayAffinity(ctypes.c_void_p(int(widget.winId())), 0x11 if on else 0))


class TranslationOverlay(QWidget):
    def __init__(self, font_px: int = 18, show_original: bool = True):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.show_original = show_original
        self.language = ""                   # of the translations: their font follows it
        self.lines: list[ChatLine] = []
        self.set_font_px(font_px)
        self.hide_in_captures = False
        self._affinity = None
        self.rect_on_screen = None           # (x, y, w, h) while shown – read by the look thread
        self._shown = None                   # what is on screen: (content, geometry) – see show_lines
        self._size = None                    # (content, size): the last measurement

    def set_font_px(self, px: int):
        self.font_main = QFont()
        self.font_main.setFamilies(list(theme.FONTS) if sys.platform == "win32" else ["Sans"])
        self.font_main.setPixelSize(max(10, int(px)))
        self.font_small = QFont(self.font_main)
        self.font_small.setPixelSize(max(9, int(px * 0.75)))
        self._shown = self._size = None

    def badge(self) -> tuple[int, int]:
        """(side of the language badge, width of its column)"""
        side = round(self.font_main.pixelSize() * 1.35)
        return side, side + max(6, round(self.font_main.pixelSize() * 0.55))

    @staticmethod
    def _font(font: QFont, language: str) -> QFont:
        if sys.platform == "win32":
            font = QFont(font)
            font.setFamilies(list(theme.fonts(language)))
        return font

    def rows(self, line: ChatLine):
        """[(text, colour, font)]: the name, the translation, the original (small). The badge stands beside them."""
        out = [(line.sender or tr("System"), SENDER,
                self._font(self.font_small, line.language if line.sender else current())),
               (line.translation if line.translate else line.text, TEXT,
                self._font(self.font_main, self.language if line.translate else line.language))]
        if self.show_original and line.translate and line.translation != line.text:
            out.append((line.text, ORIGINAL, self._font(self.font_small, line.language)))
        return out

    def _height(self, text: str, font, width: int) -> int:
        fm = QFontMetrics(font)
        return fm.boundingRect(QRect(0, 0, width, 100000), int(Qt.TextFlag.TextWordWrap), text).height()

    def layout_size(self, lines) -> tuple[int, int]:
        indent = self.badge()[1]
        inner = MAX_W - 2 * PAD - indent
        w = 0
        h = PAD
        for n, line in enumerate(lines):
            for text, _colour, font in self.rows(line):
                fm = QFontMetrics(font)
                w = max(w, min(inner, fm.horizontalAdvance(text) + 2))
                h += self._height(text, font, inner) + ROW_GAP
            h += MSG_GAP if n < len(lines) - 1 else 0
        return w + 2 * PAD + indent, h + PAD - ROW_GAP

    def _content(self):
        return (tuple((x.sender, x.text, x.language, x.translation, x.translate) for x in self.lines),
                self.font_main.pixelSize(), self.show_original, self.language)

    def show_lines(self, lines, spot_for_size):
        """``spot_for_size((w, h)) → (x, y)`` in physical screen pixels; hidden when there is nothing to show.
        The window asks five times a second; unchanged lines in the same place are neither measured nor painted
        again (0.12 – a translucent window over the game)."""
        self.lines = list(lines)
        if not self.lines:
            self.rect_on_screen = None
            self._shown = None
            self.hide()
            return
        r = qtgeom.ratio()
        content = self._content() + (r,)
        if self._size is None or self._size[0] != content:
            self._size = (content, self.layout_size(self.lines))
        w, h = self._size[1]                                    # Qt pixels
        pw, ph = qtgeom.from_qt((w, h), r)
        x, y = spot_for_size((pw, ph))
        qx, qy = qtgeom.to_qt((x, y), r)
        state = (content, (qx, qy, w, h), self.hide_in_captures)
        if self._shown == state and self.isVisible():
            return
        self.setGeometry(qx, qy, w, h)
        self.rect_on_screen = (x, y, pw, ph)                    # physical, for blacking it out
        if not self.isVisible():
            self.show()
        if self._affinity is not self.hide_in_captures:
            exclude_from_capture(self, self.hide_in_captures)
            self._affinity = self.hide_in_captures
        self._shown = state
        self.update()

    def hideEvent(self, event):
        self.rect_on_screen = None
        self._shown = None
        super().hideEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(LINE, 1))
        p.setBrush(BG)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)
        side, indent = self.badge()
        left, width = PAD + indent, self.width() - 2 * PAD - indent
        y = PAD
        for line in self.lines:
            code = language_code(line.language) if line.translate else ""
            if code:
                paint_badge(p, QRectF(PAD, y + 2, side, side), code, theme.badge_colour(code, "dark"),
                            FOG["on_badge"])
            for text, colour, font in self.rows(line):
                p.setFont(font)
                p.setPen(colour)
                height = self._height(text, font, width)
                p.drawText(QRect(left, y, width, height), int(Qt.TextFlag.TextWordWrap), text)
                y += height + ROW_GAP
            y += MSG_GAP
        p.end()
