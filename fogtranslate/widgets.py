"""The building blocks of the windows that Qt does not have in this look: switches, rows to choose from, number
fields with − and +, the language badge and the message list. Colours and sizes come from ``theme``."""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QTextDocument
from PySide6.QtWidgets import (QBoxLayout, QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QRadioButton, QScrollArea, QSpinBox, QStyle, QStyleOptionButton, QTextBrowser,
                               QVBoxLayout, QWidget)

from . import theme
from .i18n import current, tr
from .theme import px


# ---------------------------------------------------------------- small helpers
def button(text: str, clicked=None, kind: str = "") -> QPushButton:
    """``kind``: "" or a kind of the style sheet ("nav", "step"). Focus comes by keyboard only, so a click leaves
    no ring behind."""
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    if clicked is not None:
        b.clicked.connect(lambda _on=False: clicked())
    return b


def label(text: str = "", kind: str = "", wrap: bool = False) -> QLabel:
    w = QLabel(text)
    if kind:
        w.setProperty("kind", kind)
    w.setWordWrap(wrap)
    return w


def box(name: str) -> QFrame:
    """A plain surface the style sheet knows by ``name``."""
    f = QFrame()
    f.setObjectName(name)
    return f


def rule() -> QFrame:
    f = box("rule")
    f.setFixedHeight(1)
    return f


def margins(layout, left, top, right, bottom, gap):
    layout.setContentsMargins(px(left), px(top), px(right), px(bottom))
    layout.setSpacing(px(gap))
    return layout


def column_page(whole: bool = False) -> tuple[QScrollArea, QVBoxLayout]:
    """A scrolling page with one centred column, as wide as a form should be. ``whole``: see ``WholePage``."""
    area = WholePage() if whole else QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)     # narrow window: nothing cut off
    page = QWidget()
    page.setObjectName("page")
    outer = margins(QHBoxLayout(page), 28, 26, 28, 26, 0)
    column = QWidget()
    column.setMaximumWidth(px(720))
    outer.addStretch(1)
    outer.addWidget(column, 1000)
    outer.addStretch(1)
    area.setWidget(page)
    return area, margins(QVBoxLayout(column), 0, 0, 0, 0, 10)


class WholePage(QScrollArea):
    """A page the window is never too narrow for: it is only scrolled up and down."""

    def event(self, event) -> bool:
        done = super().event(event)
        if event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Show) and self.widget() is not None:
            self.setMinimumWidth(self.widget().minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width())
        return done


class FieldRow(QWidget):
    """Fields side by side – one below the other where the window is too narrow for that."""

    def __init__(self, *fields):
        """``fields`` = (widget, its share of the width)"""
        super().__init__()
        self._row = margins(QBoxLayout(QBoxLayout.Direction.LeftToRight, self), 0, 0, 0, 0, 14)
        for field, share in fields:
            self._row.addWidget(field, share)

    def _widths(self) -> list:
        return [self._row.itemAt(n).minimumSize().width() for n in range(self._row.count())]

    def minimumSizeHint(self) -> QSize:
        return QSize(max(self._widths()), super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:
            self._arrange()                            # a field needs more or less room than before
        return super().event(event)

    def _arrange(self):
        widths = self._widths()
        beside = sum(widths) + self._row.spacing() * (len(widths) - 1) <= self.width()
        way = QBoxLayout.Direction.LeftToRight if beside else QBoxLayout.Direction.TopToBottom
        if self._row.direction() != way:
            self._row.setDirection(way)


class TextArea(QScrollArea):
    """A wrapped text, as high as it is, at most ``most`` – then it scrolls. A low window makes it lower still."""
    def __init__(self, text: QLabel, most: int):
        super().__init__()
        self._most = most
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidget(text)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, px(70))

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return min(self.widget().heightForWidth(width), self._most)


# ---------------------------------------------------------------- fields
class NoWheelSpinBox(QSpinBox):
    """The mouse wheel never changes the number while scrolling past it – only when the field has focus."""

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


def stepper(spin: QSpinBox) -> QWidget:
    """− number +"""
    w = QWidget()
    row = margins(QHBoxLayout(w), 0, 0, 0, 0, 4)
    less, more = button("−", spin.stepDown, "step"), button("+", spin.stepUp, "step")
    for b in (less, more):
        b.setAutoRepeat(True)
    for part in (less, spin, more):
        part.setFixedHeight(px(32))
    row.addWidget(less)
    row.addWidget(spin)
    row.addWidget(more)
    return w


class Combo(QComboBox):
    """A list to open, with its own arrow (a styled one has none) and deaf to the wheel without focus."""

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.colours()["muted"]), px(1.5), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        x, y, d = self.width() - px(15), self.height() / 2 - px(1), px(4)
        p.drawPolyline([QPointF(x - d, y - d / 2), QPointF(x, y + d / 2), QPointF(x + d, y - d / 2)])
        p.end()


class Switch(QCheckBox):
    """An on/off switch. Its text is not drawn: ``SwitchRow`` shows it beside it."""

    def __init__(self, text: str):
        super().__init__()
        self.setAccessibleName(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(px(38) + 2, px(22) + 2)

    minimumSizeHint = sizeHint

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _event):
        c, on = theme.colours(), self.isChecked()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, knob = px(38), px(22), px(16)
        track = QRectF(1, (self.height() - h) / 2, w, h)
        p.setPen(QPen(QColor(c["text"] if self.hasFocus() else c["accent"] if on else c["muted"]), 1))
        p.setBrush(QColor(c["accent"] if on else c["subtle"]))
        p.drawRoundedRect(track, h / 2, h / 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["surface"] if on else c["muted"]))
        gap = (h - knob) / 2
        p.drawEllipse(QRectF(track.right() - gap - knob if on else track.left() + gap, track.top() + gap, knob, knob))
        p.end()


class Check(QCheckBox):
    """A check box whose empty box can be seen on every design (Fusion's is nearly the colour of the window)."""

    def paintEvent(self, event):
        super().paintEvent(event)
        c, on = theme.colours(), self.isChecked()
        option = QStyleOptionButton()
        self.initStyleOption(option)
        r = QRectF(self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(r, QColor(c["bg"]))
        r.adjust(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(c["text"] if self.hasFocus() else c["accent"] if on else c["muted"]), 1))
        p.setBrush(QColor(c["accent"] if on else c["surface"]))
        p.drawRoundedRect(r, r.width() * 0.22, r.width() * 0.22)
        if on:
            p.setPen(QPen(QColor(c["surface"]), max(1.6, r.width() * 0.13), Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline([QPointF(r.left() + r.width() * x, r.top() + r.height() * y)
                            for x, y in ((0.25, 0.53), (0.43, 0.70), (0.76, 0.32))])
        p.end()


class SwitchRow(QWidget):
    """A text (wrapped if it is long) with its switch at the right; a click anywhere switches."""

    def __init__(self, text: str, switch: Switch):
        super().__init__()
        self.switch = switch
        row = margins(QHBoxLayout(self), 0, 8, 0, 8, 20)
        row.addWidget(label(text, wrap=True), 1)
        row.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.switch.toggle()


class ChoiceRow(QFrame):
    """One of several to choose from: the radio button, what it means, and a word at the right."""

    def __init__(self, radio: QRadioButton, about: str, below: bool = False):
        super().__init__()
        self.setObjectName("choice")
        self.radio = radio
        radio.toggled.connect(self._mark)
        self.state = label("", "muted")
        text = label(about, "muted", wrap=True)
        if below:
            col = margins(QVBoxLayout(self), 14, 10, 14, 10, 2)
            col.addWidget(radio)
            text.setContentsMargins(px(22), 0, 0, 0)
            col.addWidget(text)
        else:
            row = margins(QHBoxLayout(self), 14, 10, 14, 10, 12)
            radio.setMinimumWidth(px(110))
            row.addWidget(radio)
            row.addWidget(text, 1)
            row.addWidget(self.state)
        self._mark()

    def _mark(self, _on=None):
        self.setProperty("sel", "true" if self.radio.isChecked() else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.radio.setChecked(True)


def name_and_note(text: str) -> tuple[str, str]:
    """"Claude (Anthropic)" → ("Claude", "Anthropic"); also with the wide brackets of Chinese and Japanese."""
    m = re.match(r"^(.*?)\s*[(（](.*)[)）]\s*$", text)
    return (m.group(1), m.group(2)) if m else (text, "")


class Choices(QFrame):
    """A list of ``ChoiceRow`` in one card, used like a QComboBox."""

    currentIndexChanged = Signal(int)

    def __init__(self, entries):
        """``entries`` = [(id, "Name (note)")]"""
        super().__init__()
        self.setObjectName("card")
        self._ids = [i for i, _ in entries]
        self.rows = []
        self._group = QButtonGroup(self)
        col = margins(QVBoxLayout(self), 1, 1, 1, 1, 0)
        for n, (_, text) in enumerate(entries):
            name, note = name_and_note(text)
            row = ChoiceRow(QRadioButton(name), note)
            self._group.addButton(row.radio, n)
            self.rows.append(row)
            if n:
                col.addWidget(rule())
            col.addWidget(row)
        self._group.idToggled.connect(lambda n, on: self.currentIndexChanged.emit(n) if on else None)

    def findData(self, value) -> int:
        return self._ids.index(value) if value in self._ids else -1

    def currentIndex(self) -> int:
        return self._group.checkedId()

    def currentData(self):
        n = self.currentIndex()
        return self._ids[n] if n >= 0 else None

    def setCurrentIndex(self, n: int):
        if 0 <= n < len(self.rows):
            self.rows[n].radio.setChecked(True)


# ---------------------------------------------------------------- pictures
def language_code(text: str) -> str:
    """What fits on a badge and is safe inside a picture's name: up to three letters."""
    return re.sub(r"[^A-Za-z]", "", text.split("-")[0])[:3].upper()


def paint_badge(p: QPainter, box_: QRectF, code: str, back: str, front: str, family: str = "Segoe UI"):
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(back))
    p.drawRoundedRect(box_, box_.height() * 0.25, box_.height() * 0.25)
    font = QFont(family)
    font.setPixelSize(max(6, round(box_.height() * (0.44 if len(code) < 3 else 0.34))))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor(front))
    p.drawText(box_, int(Qt.AlignmentFlag.AlignCenter), code)


def _canvas(size: int, ratio: float) -> QPixmap:
    pm = QPixmap(round(size * ratio), round(size * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.GlobalColor.transparent)
    return pm


def nav_icon(kind: str, ratio: float = 1.0) -> QIcon:
    """Small line drawings on a 24 px grid: "messages", "key", "options"."""
    icon = QIcon()
    size = px(16)
    for colour, state in ((theme.colours()["muted"], QIcon.State.Off), (theme.colours()["text"], QIcon.State.On)):
        pm = _canvas(size, ratio)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 24, size / 24)
        p.setPen(QPen(QColor(colour), 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if kind == "messages":
            p.drawPolygon([QPointF(*q) for q in ((4, 5), (20, 5), (20, 16), (10, 16), (6, 20), (6, 16), (4, 16))])
        elif kind == "key":
            p.drawEllipse(QPointF(8, 12), 4, 4)
            p.drawPolyline([QPointF(12, 12), QPointF(21, 12), QPointF(21, 16)])
            p.drawLine(QPointF(17, 12), QPointF(17, 15))
        else:
            for a, b, y in ((4, 13, 7), (17, 20, 7), (4, 7, 17), (11, 20, 17)):
                p.drawLine(QPointF(a, y), QPointF(b, y))
            p.drawEllipse(QPointF(15, 7), 2, 2)
            p.drawEllipse(QPointF(9, 17), 2, 2)
        p.end()
        icon.addPixmap(pm, QIcon.Mode.Normal, state)
    return icon


class MessageList(QTextBrowser):
    """The translated messages. Its only pictures are the language badges (``lang:RU``), drawn here; nothing is
    ever loaded from a file or the network."""

    def __init__(self):
        super().__init__()
        self.setOpenLinks(False)
        self.document().setDocumentMargin(0)

    def loadResource(self, kind, url: QUrl):
        if kind == QTextDocument.ResourceType.ImageResource.value and url.scheme() == "lang":
            code, size = language_code(url.path()), px(24)
            pm = _canvas(size, self.devicePixelRatioF())
            p = QPainter(pm)
            paint_badge(p, QRectF(0, 0, size, size), code, theme.badge_colour(code), theme.colours()["on_badge"])
            p.end()
            return pm
        return None


def _font_style(language: str) -> str:
    """For a text whose language needs other fonts than the window's."""
    fonts = theme.fonts(language)
    return "" if fonts == theme.fonts(current()) else "; font-family:" + ",".join("'%s'" % f for f in fonts)


def message_html(lines, target: str = "", replies: bool = False, first: int = 0) -> str:
    """The message list as HTML – every text from the service escaped, so it can only ever be plain text. ``target`` is
    the language of the translations. ``replies``: with the suggested answers, each with a link that copies it – the link
    holds only its number, counted from ``first`` over all ``lines``."""
    from html import escape
    c = theme.colours()
    out, number = [], first
    for ln in lines:
        code = language_code(ln.language) if ln.translate else ""
        badge = '<img src="lang:%s" width="%d" height="%d">' % (code, px(24), px(24)) if code else ""
        own = _font_style(ln.language)
        text = ('<span style="font-size:%dpx; font-weight:600%s">%s</span><br><span style="font-size:%dpx%s">%s</span>'
                % (px(14), own if ln.sender else "", escape(ln.sender) if ln.sender else tr("System"), px(15),
                   _font_style(target) if ln.translate else own, escape(ln.translation if ln.translate else ln.text)))
        if ln.translate and ln.translation != ln.text:
            text += '<br><span style="color:%s; font-size:%dpx%s">%s</span>' % (c["muted"], px(12.5), own, escape(ln.text))
        for reply in ln.replies if replies else ():
            text += ('<br><span style="font-size:%dpx%s">%s</span><span style="color:%s; font-size:%dpx%s"> – %s</span>&nbsp; '
                     '<a href="copy:%d" style="color:%s; font-size:%dpx">%s</a>'
                     % (px(13.5), own, escape(reply.text), c["muted"], px(12.5), _font_style(target), escape(reply.meaning),
                        number, c["text"], px(12.5), tr("Copy")))
            number += 1
        out.append('<table width="100%%" cellspacing="0" cellpadding="0" style="margin-bottom:%dpx"><tr>'
                   '<td width="%d">%s</td><td>%s</td><td width="%d" align="right" style="color:%s; font-size:%dpx">%s'
                   '</td></tr></table>' % (px(16), px(36), badge, text, px(48), c["muted"], px(12.5), escape(ln.at)))
    return "".join(out)
