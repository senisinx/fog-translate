"""The translation window: frameless, always on top, click-through, never takes focus. Only its suggested answers can be
clicked (``AnswerButtons``): a click copies one, the game keeps the focus and every other click.

It shows up in screenshots and recordings (Saru's wish). The program never reads it back: the look thread blacks
out its rectangle (``grab.blank``). Optionally (``hide_in_captures``) it is excluded from capture on Windows
(``WDA_EXCLUDEFROMCAPTURE``, own window only).
"""
from __future__ import annotations

import sys

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import qtgeom, theme, window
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
COPIED = QColor(FOG["ok"])
WRAP = int(Qt.TextFlag.TextWordWrap)
WRAP_WIDE = WRAP | int(Qt.TextFlag.TextWrapAnywhere)     # breaks any word, so only where one alone is too wide
BLOCK_GAP = 11                           # above and below the line over the suggested answers
COLUMN_GAP = 22                          # between an answer and its meaning beside it


def wrap(text: str, font, width: int) -> int:
    """How ``text`` is broken into lines of ``width``: between words, or within them when a word does not fit."""
    fits = QFontMetrics(font).boundingRect(QRect(0, 0, width, 100000), WRAP, text).width() <= width
    return WRAP if fits else WRAP_WIDE


def exclude_from_capture(widget, on: bool) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    user32.SetWindowDisplayAffinity.restype = ctypes.c_int
    # 0x11 = WDA_EXCLUDEFROMCAPTURE, 0 = WDA_NONE
    return bool(user32.SetWindowDisplayAffinity(ctypes.c_void_p(int(widget.winId())), 0x11 if on else 0))


class AnswerButtons(QWidget):
    """What can be clicked over the game: one field on each suggested answer, a window of its own on the overlay. It takes no
    focus, so the chat's input line keeps it and the user can paste at once. Windows gives a click to such a window only where
    it is not wholly transparent: the fields have an alpha of 1, unseen, and between them every click goes to the game."""

    UNSEEN, UNDER_MOUSE = QColor(0, 0, 0, 1), QColor(255, 255, 255, 26)

    def __init__(self, overlay, chosen):
        super().__init__(overlay, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self._chosen = chosen                # (number) – that answer was clicked
        self.fields: list[QRect] = []
        self._answers = None                 # whose answers the fields are
        self._pressed = None                 # (number, answers) where the button went down
        self._over: int | None = None

    def place(self, corner, fields, answers):
        """``fields`` in the overlay's pixels, ``corner`` its top left one on the screen."""
        box = QRect()
        for f in fields:
            box = box.united(f)
        self.fields, self._answers = [f.translated(-box.topLeft()) for f in fields], answers
        self.setGeometry(box.translated(corner))
        if sys.platform == "win32":
            window.SEEN_THROUGH.add(int(self.winId()))      # before it is there: it must not count as lying over the chat
        self.show()
        self.update()

    def _at(self, event) -> int | None:
        at = event.position().toPoint()
        return next((n for n, f in enumerate(self.fields) if f.contains(at)), None)

    def _hover(self, number):
        if number != self._over:
            self._over = number
            self.update()

    def mouseMoveEvent(self, event):
        self._hover(self._at(event))

    def leaveEvent(self, event):
        self._hover(None)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        number = self._at(event)
        left = event.button() == Qt.MouseButton.LeftButton and number is not None
        self._pressed = (number, self._answers) if left else None

    def mouseReleaseEvent(self, event):
        pressed, self._pressed = self._pressed, None
        if event.button() == Qt.MouseButton.LeftButton and pressed is not None and pressed == (self._at(event), self._answers):
            self._chosen(pressed[0])                        # other answers came under the mouse meanwhile: nothing

    def hideEvent(self, event):
        self._pressed = self._over = None
        super().hideEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        for n, f in enumerate(self.fields):
            p.fillRect(f, self.UNDER_MOUSE if n == self._over else self.UNSEEN)
        p.end()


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
        self.to_answer: ChatLine | None = None      # the message whose suggested answers stand below
        self.reply_keys = ""                 # the keys that copy one, as the line over them names them ("" = none work)
        self.copied: int | None = None       # the answer just copied
        self.hidden = lambda: None           # called when the window goes away, whoever hides it
        self.chosen = lambda number: None    # called when an answer was clicked
        self.buttons = AnswerButtons(self, lambda number: self.chosen(number))
        self.set_font_px(font_px)
        self.hide_in_captures = False
        self._affinity = None
        self.rect_on_screen = None           # (x, y, w, h) while shown – read by the look thread
        self._shown = None                   # what is on screen: (content, geometry) – see show_lines
        self._sizes: dict = {}               # content → size, measured since the messages last changed

    def set_font_px(self, px: int):
        self.font_main = QFont()
        self.font_main.setFamilies(list(theme.FONTS) if sys.platform == "win32" else ["Sans"])
        self.font_main.setPixelSize(max(10, int(px)))
        self.font_small = QFont(self.font_main)
        self.font_small.setPixelSize(max(9, int(px * 0.75)))
        self.font_answer = QFont(self.font_main)
        self.font_answer.setPixelSize(max(10, round(int(px) * 0.89)))
        self._shown, self._sizes = None, {}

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
        return fm.boundingRect(QRect(0, 0, width, 100000), wrap(text, font, width), text).height()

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
        w, h = w + 2 * PAD + indent, h + PAD - ROW_GAP
        if self.to_answer is not None:
            _rows, height, width = self._answers()
            w, h = max(w, min(MAX_W, width + 2 * PAD)), h + 2 * BLOCK_GAP + height
        return w, h

    # ---------------------------------------------------------------- suggested answers
    def _answers(self):
        """([(y, height, answer, x of its meaning or None = below it, height of the answer)], height, width) of the block."""
        line, inner = self.to_answer, MAX_W - 2 * PAD
        answer, meaning, head = self._answer_fonts()
        words, small = QFontMetrics(answer), QFontMetrics(meaning)
        text_x = self._number() + 9
        left = max(words.horizontalAdvance(r.text) for r in line.replies)
        right = max(small.horizontalAdvance(r.meaning) for r in line.replies)
        right = max(right, small.horizontalAdvance(self._copied_text()))
        beside = text_x + left + COLUMN_GAP + right + 4 <= inner
        y = self._height(self._heading(), head, inner) + 7
        rows = []
        for r in line.replies:
            high = self._height(r.text, answer, inner - text_x)
            whole = (max(high, self._number()) if beside
                     else max(high + self._height(r.meaning, meaning, inner - text_x), self._number()))
            rows.append((y, whole, r, text_x + left + COLUMN_GAP if beside else None, high))
            y += whole + 6
        width = text_x + (left + COLUMN_GAP + right if beside else max(left, right)) + 4
        return rows, y - 6, max(width, QFontMetrics(head).horizontalAdvance(self._heading()) + 4)

    def _answer_fonts(self):
        return (self._font(self.font_answer, self.to_answer.language), self._font(self.font_small, self.language),
                self._font(self.font_small, current()))

    def _number(self) -> int:
        return round(self.font_main.pixelSize() * 1.15)

    def _heading(self) -> str:
        return tr("Answers · click or %s to copy") % self.reply_keys if self.reply_keys else tr("Answers · click to copy")

    @staticmethod
    def _copied_text() -> str:
        return "✓ " + tr("Copied")

    def _fields(self) -> list[QRect]:
        """Where a click takes each answer: its number, its text and its meaning, in pixels of this window."""
        rows, height, _width = self._answers()
        top = self.height() - PAD - height
        return [QRect(PAD - 4, top + y - 3, self.width() - 2 * PAD + 8, whole + 6) for y, whole, _r, _x, _high in rows]

    def _paint_answers(self, p: QPainter):
        rows, height, _width = self._answers()
        answer, meaning, head = self._answer_fonts()
        top, width, side = self.height() - PAD - height, self.width() - 2 * PAD, self._number()
        p.setPen(QPen(LINE, 1))
        p.drawLine(QPointF(1, top - BLOCK_GAP + 0.5), QPointF(self.width() - 1, top - BLOCK_GAP + 0.5))
        p.setFont(head)
        p.setPen(SENDER)
        p.drawText(QRect(PAD, top, width, rows[0][0]), WRAP, self._heading())
        number = QFont("Segoe UI")
        number.setPixelSize(round(side * 0.62))
        number.setBold(True)
        for n, (y, whole, reply, meaning_x, high) in enumerate(rows):
            y, done, text_x = y + top, self.copied == n, PAD + side + 9
            box = QRectF(PAD + 0.5, y + max(0, (min(whole, high) - side) / 2) + 0.5, side, side)
            p.setPen(QPen(COPIED if done else SENDER, 1.2))
            p.setBrush(QColor(FOG["subtle"]))
            p.drawRoundedRect(box, 4, 4)
            p.setFont(number)
            p.setPen(COPIED if done else TEXT)
            p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), str(n + 1))
            p.setFont(answer)
            p.setPen(TEXT)
            p.drawText(QRect(text_x, y, width - side - 9, high), wrap(reply.text, answer, width - side - 9), reply.text)
            small = head if done else meaning
            p.setFont(small)
            p.setPen(COPIED if done else ORIGINAL)
            text = self._copied_text() if done else reply.meaning
            if meaning_x is None:
                p.drawText(QRect(text_x, y + high, width - side - 9, whole - high), wrap(text, small, width - side - 9), text)
            else:
                p.drawText(QRect(PAD + meaning_x, y, width - meaning_x, whole), int(Qt.AlignmentFlag.AlignVCenter), text)

    def _content(self):
        return (tuple((x.sender, x.text, x.language, x.translation, x.translate) for x in self.lines),
                self.font_main.pixelSize(), self.show_original, self.language,
                None if self.to_answer is None else (self.to_answer.replies, self.to_answer.language, self.reply_keys))

    def _place(self, r: float, spot_for_size) -> tuple:
        """(content, place and size in Qt pixels, the same in physical ones) of ``self.lines``."""
        content = self._content() + (r,)
        if content not in self._sizes:
            if len(self._sizes) > 12:
                self._sizes.clear()
            self._sizes[content] = self.layout_size(self.lines)
        w, h = self._sizes[content]                             # Qt pixels
        pw, ph = qtgeom.from_qt((w, h), r)
        x, y = spot_for_size((pw, ph))
        qx, qy = qtgeom.to_qt((x, y), r)
        return content, (qx, qy, w, h), (x, y, pw, ph)

    def show_lines(self, lines, spot_for_size, to_answer: ChatLine | None = None, covers=lambda rect: False,
                   answering=lambda line: None):
        """``spot_for_size((w, h)) → (x, y)`` in physical screen pixels; hidden when there is nothing to show.
        The window asks five times a second; unchanged lines in the same place are neither measured nor painted
        again (0.12 – a translucent window over the game). ``to_answer``: one of the lines, its suggested answers are
        shown too. They take room: as long as ``covers((x, y, w, h))`` says that the window would stand on the chat, the
        oldest other messages are left out, and then the answers, if that helps. ``answering(line)`` is told before the
        painting whose answers stand there now (None = no one's)."""
        self.lines = list(lines)
        self.to_answer = to_answer if self.lines else None
        if not self.lines:
            self.rect_on_screen = None
            self._shown = None
            self.hide()
            return
        r = qtgeom.ratio()
        content, inside, outside = self._place(r, spot_for_size)
        while to_answer is not None and len(self.lines) > 1 and covers(outside):
            del self.lines[1 if self.lines[0] is to_answer else 0]
            content, inside, outside = self._place(r, spot_for_size)
        if to_answer is not None and covers(outside):
            self.to_answer = None
            without = self._place(r, spot_for_size)
            if covers(without[2]):                              # somebody put the window on the chat: leave it as it is
                self.to_answer = to_answer
        answering(self.to_answer)                               # may change the line over the answers
        content, inside, outside = self._place(r, spot_for_size)
        state = (content, inside, self.hide_in_captures, self.copied)
        if self._shown == state and self.isVisible():
            return
        self.setGeometry(*inside)
        self.rect_on_screen = outside                           # physical, for blacking it out
        if not self.isVisible():
            self.show()
        if self.to_answer is None:
            self.buttons.hide()
        else:
            self.buttons.place(self.pos(), self._fields(), (self.to_answer.key(), self.to_answer.replies))
        if self._affinity is not self.hide_in_captures:
            exclude_from_capture(self, self.hide_in_captures)
            exclude_from_capture(self.buttons, self.hide_in_captures)
            self._affinity = self.hide_in_captures
        self._shown = state
        self.update()

    def hideEvent(self, event):
        self.rect_on_screen = None
        self._shown = None
        self.buttons.hide()
        self.hidden()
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
                p.drawText(QRect(left, y, width, height), wrap(text, font, width), text)
                y += height + ROW_GAP
            y += MSG_GAP
        if self.to_answer is not None:
            self._paint_answers(p)
        p.end()
