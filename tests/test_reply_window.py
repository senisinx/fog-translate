"""Suggested answers in the window and over the game (FTR-0032): seen, copied with a key or a click – and nothing more.
No key is registered and the clipboard of this PC is not touched."""
import logging
from dataclasses import replace
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QPoint, QRect, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QFontMetrics, QImage, QRegion  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import test_requests_limit  # noqa: E402
import test_switching  # noqa: E402
from fogtranslate import geometry, hotkey, i18n  # noqa: E402
from fogtranslate.config import Settings  # noqa: E402
from fogtranslate.lines import ChatLine, Reply  # noqa: E402
from fogtranslate.overlay import MAX_W, PAD, WRAP, TranslationOverlay, wrap  # noqa: E402
from fogtranslate.translate import Result  # noqa: E402
from fogtranslate.widgets import message_html  # noqa: E402

win, running = test_switching.win, test_requests_limit.running


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


RU = (Reply("Спасибо, тебе тоже!", "Danke, dir auch!"), Reply("Да, давай ещё одну!", "Ja, noch eins!"),
      Reply("В другой раз!", "Ein andermal!"))
ES = (Reply("¡Gracias!", "Danke!"), Reply("No pasa nada", "Macht nichts"), Reply("Jaja", "Haha"))
ASKED = ChatLine("Meg", "ещё одну сыграем?", "ru", "Noch eins?", True, replies=RU)
OLDER = ChatLine("Ana", "buena partida", "es", "Gutes Spiel", True, replies=ES)
CHAT = (300, 700, 400, 200)


@pytest.fixture
def keys(monkeypatch):
    """Which combinations are registered right now; ``taken``: those another program has."""
    k = SimpleNamespace(now=[], taken=set(), log=[])

    def start(self, _app):
        k.log.append(self.combo)
        if self.combo in k.taken or hotkey.parse(self.combo) is None:
            return False
        assert self.combo not in k.now
        k.now.append(self.combo)
        self.registered = True
        return True

    def stop(self, _app=None):
        if self.registered:
            k.now.remove(self.combo)
        self.registered = False
    monkeypatch.setattr(hotkey.Hotkey, "start", start)
    monkeypatch.setattr(hotkey.Hotkey, "stop", stop)
    return k


@pytest.fixture
def board(monkeypatch):
    """The clipboard: what was put in, and whether another program holds it. It cannot be read."""
    b = SimpleNamespace(texts=[], free=True)
    monkeypatch.setattr(QApplication, "clipboard", staticmethod(
        lambda: SimpleNamespace(setText=b.texts.append, ownsClipboard=lambda: b.free)))
    return b


@pytest.fixture
def chat(win, keys, board, monkeypatch):
    """The window while it translates, with suggestions on; ``says(*lines)``: an answer with these messages came."""
    win.suggest.setChecked(True)
    clock = [100.0]
    monkeypatch.setattr(win.engine, "clock", lambda: clock[0])
    monkeypatch.setattr(win.engine, "region_on_screen", lambda game: CHAT)
    monkeypatch.setattr(win.engine, "chat_shown", lambda: True)
    win.running = True

    def says(*lines):
        win.engine.answer(Result([replace(ln, replies=()) for ln in lines], 0.0))
        win.engine.replied(Result(list(lines), 0.0))               # the suggestions come with a request of their own
        win._refresh_overlay()
    yield SimpleNamespace(win=win, keys=keys, board=board, says=says, clock=clock, overlay=win.overlay)
    win.running = False


THREE = ["Ctrl+Shift+1", "Ctrl+Shift+2", "Ctrl+Shift+3"]


# ---------------------------------------------------------------- the keys
def test_the_keys_belong_to_the_program_only_while_answers_are_on_screen(chat):
    assert chat.keys.now == []
    chat.says(ChatLine("Bo", "gg", "en", "gg", False))
    assert chat.keys.now == []                                        # translations without answers
    chat.says(ASKED)
    assert chat.keys.now == THREE and chat.overlay.to_answer == ASKED and chat.overlay.isVisible()
    for _ in range(3):
        chat.win._refresh_overlay()
    assert chat.keys.log == THREE                                     # registered once, not five times a second
    chat.win.toggle_overlay()
    chat.win._refresh_overlay()
    assert chat.keys.now == []
    chat.win.toggle_overlay()
    chat.win._refresh_overlay()
    assert chat.keys.now == THREE
    chat.overlay.hide()                                               # by whatever hides it
    assert chat.keys.now == []
    chat.win._refresh_overlay()
    assert chat.keys.now == THREE
    chat.clock[0] += float(chat.win.settings["show_s"]) + 1
    chat.win._refresh_overlay()
    assert chat.keys.now == [] and not chat.overlay.isVisible()


def test_the_keys_go_with_the_program(chat):
    chat.says(ASKED)
    assert chat.keys.now == THREE
    chat.win.close()
    assert chat.keys.now == []


def test_a_newer_message_without_answers_takes_the_old_ones_away(chat):
    chat.says(ASKED)
    chat.says(ChatLine("Ana", "buena partida", "es", "Gutes Spiel", True))
    assert chat.overlay.to_answer is None and chat.keys.now == []
    chat.says(ChatLine("Bo", "trop fort ce match", "fr", "Starkes Spiel", True, replies=ES))
    assert chat.overlay.to_answer.sender == "Bo" and chat.keys.now == THREE


def test_switched_off_there_are_no_answers_and_no_keys(chat):
    chat.win.settings["suggest_replies"] = False
    chat.says(ASKED)
    assert chat.overlay.isVisible() and chat.overlay.to_answer is None and chat.keys.now == []


def test_all_three_keys_or_none_and_the_line_names_only_keys_that_work(chat):
    chat.keys.taken = {"Ctrl+Shift+2"}
    chat.says(ASKED)
    assert chat.keys.now == [] and chat.overlay.to_answer == ASKED and chat.overlay._heading() == "Answers · click to copy"
    chat.overlay.hide()
    chat.keys.taken = set()
    chat.win._refresh_overlay()                                       # the other program is gone
    assert chat.keys.now == THREE and chat.overlay._heading() == "Answers · click or Ctrl+Shift+1 / 2 / 3 to copy"


def test_other_keys_are_taken_at_once_and_kept(chat):
    chat.says(ASKED)
    box = chat.win.reply_held
    assert [box.itemData(i) for i in range(box.count())] == ["Ctrl+Shift", "Ctrl+Alt", ""]
    for held, now in (("Ctrl+Alt", ["Ctrl+Alt+1", "Ctrl+Alt+2", "Ctrl+Alt+3"]), ("", [])):
        box.setCurrentIndex(box.findData(held))
        box.activated.emit(box.currentIndex())
        chat.win._refresh_overlay()
        assert chat.keys.now == now and Settings()["reply_keys"] == held
    assert chat.overlay._heading() == "Answers · click to copy"


@pytest.mark.parametrize("held", ["Shift", "Banana", "x+y"])
def test_keys_that_cannot_be_used_register_nothing(held):
    keys = hotkey.ReplyKeys(held, lambda n: None)
    assert [hotkey.parse(k.combo) for k in keys.keys] == [None] * 3 and not keys.start(None) and not keys.registered


def test_each_key_has_its_own_number():
    pressed = []
    keys = hotkey.ReplyKeys("Ctrl+Alt", pressed.append).keys
    assert len({k.number for k in keys} | {hotkey.HOTKEY_ID}) == 4
    for key in keys:
        key.pressed()
    assert pressed == [0, 1, 2]


# ---------------------------------------------------------------- copying
def test_a_key_copies_that_answer_and_says_so_for_a_moment(chat, app, monkeypatch):
    now = [50.0]
    monkeypatch.setattr("fogtranslate.app.time.monotonic", lambda: now[0])
    chat.says(OLDER, ASKED)
    chat.win.reply_keys.keys[1].pressed()
    app.processEvents()
    assert chat.board.texts == ["Да, давай ещё одну!"] and chat.overlay.copied == 1
    assert "paste the answer" in chat.win._test_text
    now[0] += 1.0
    chat.win._refresh_overlay()
    assert chat.overlay.copied == 1
    now[0] += 1.5
    chat.win._refresh_overlay()
    assert chat.overlay.copied is None and chat.overlay.to_answer == ASKED and chat.keys.now == THREE


def test_the_mark_stays_with_its_message(chat, app):
    chat.says(ASKED)
    chat.win.copy_reply(0)
    chat.says(replace(OLDER, replies=ES))
    assert chat.overlay.to_answer.sender == "Ana" and chat.overlay.copied is None


def test_when_the_clipboard_is_taken_nothing_is_called_copied(chat, app):
    chat.board.free = False
    chat.says(ASKED)
    chat.win.copy_reply(0)
    app.processEvents()
    assert chat.overlay.copied is None and "Not copied" in chat.win._test_text and chat.win.engine._copied == []


def test_without_answers_on_screen_a_key_does_nothing(chat):
    chat.win.copy_reply(0)
    chat.says(ASKED)
    chat.overlay.hide()
    chat.win.copy_reply(0)
    assert chat.board.texts == []


def test_nothing_of_it_is_in_the_log(chat, caplog, app):
    with caplog.at_level(logging.DEBUG):
        chat.says(OLDER, ASKED)
        chat.win.copy_reply(2)
        app.processEvents()
    for word in ("другой", "andermal", "Gracias", "Meg"):
        assert word not in caplog.text, word


def test_a_key_just_after_other_answers_came_copies_nothing(chat, app, monkeypatch):
    """It was meant for the answers that stood there before."""
    now = [50.0]
    monkeypatch.setattr("fogtranslate.app.time.monotonic", lambda: now[0])
    chat.says(ASKED)
    chat.says(ChatLine("Bo", "trop fort ce match", "fr", "Starkes Spiel", True, replies=ES))
    chat.win.copy_reply(0)
    assert chat.board.texts == []
    now[0] += 0.5
    chat.win._refresh_overlay()
    chat.win.copy_reply(0)
    assert chat.board.texts == [ES[0].text]


# ---------------------------------------------------------------- the user's own message
def test_an_answer_the_user_pasted_gets_no_answers(chat, app):
    chat.says(ASKED)
    chat.win.copy_reply(1)
    app.processEvents()
    chat.says(ChatLine("Ich", "да давай еще одну", "ru", "Ja, noch eins", True, replies=ES))         # read a little differently
    assert chat.win.engine.transcript.entries[-1].replies == ()
    assert chat.overlay.to_answer is None and chat.keys.now == []
    chat.says(ChatLine("Meg", "отлично, жду в лобби", "ru", "Super, warte in der Lobby", True, replies=RU))
    assert chat.overlay.to_answer.sender == "Meg"


@pytest.mark.parametrize("text", ["Спасибо, тебе тоже!", "да, давай ещё одну! только без кемпа у крюка, пожалуйста"])
def test_only_what_was_copied_counts_as_the_users_own(chat, app, text):
    chat.says(ASKED)
    chat.win.copy_reply(1)                                            # the second one, as it stands
    chat.says(ChatLine("Bo", text, "ru", "x", True, replies=ES))
    assert chat.win.engine.transcript.entries[-1].replies == ES


# ---------------------------------------------------------------- the list in the window
def test_the_list_has_a_link_for_every_answer(chat):
    chat.says(OLDER, ASKED)
    chat.win._render_history()
    html = message_html([OLDER, ASKED], "de", True)
    assert [('href="copy:%d"' % n) in html for n in range(7)] == [True] * 6 + [False]
    assert "Danke, dir auch!" in chat.win.history.toPlainText()
    chat.win.history.anchorClicked.emit(QUrl("copy:4"))
    assert chat.board.texts == [RU[1].text] and chat.win.engine._copied == [RU[1].text]
    for odd in ("copy:6", "copy:-1", "copy:", "copy:x", "copy:²", "https://example.com/1", "file:///1"):
        chat.win.history.anchorClicked.emit(QUrl(odd))
    assert len(chat.board.texts) == 1
    assert "href" not in message_html([OLDER, ASKED], "de")
    chat.win.suggest.setChecked(False)
    assert "Danke, dir auch!" not in chat.win.history.toPlainText()


def test_a_click_that_began_on_the_old_list_copies_nothing(chat):
    chat.says(ASKED)
    chat.win._render_history()
    chat.says(ChatLine("Bo", "trop fort ce match", "fr", "Starkes Spiel", True, replies=ES))
    chat.win._render_history()
    chat.win.history.anchorClicked.emit(QUrl("copy:0"))
    assert chat.board.texts == []
    assert 'href="copy:3"' in message_html([ASKED], "de", True, 3)
    chat.win.history.anchorClicked.emit(QUrl("copy:%d" % (chat.win._first_link + 3)))
    assert chat.board.texts == [ES[0].text]


def test_an_answer_is_plain_text_in_the_list():
    bad = replace(ASKED, replies=(Reply('<a href="copy:0">x</a>', "<b>ja</b>"), *RU[1:]))
    html = message_html([bad], "de", True)
    assert html.count("<a ") == 3 and "<b>ja" not in html and "&lt;b&gt;ja" in html


# ---------------------------------------------------------------- over the game
def _overlay(to_answer, lines, spot=lambda size: (100, 100), covers=lambda rect: False, px=18):
    o = TranslationOverlay(px)
    o.language, o.reply_keys = "de", "Ctrl+Alt+1 / 2 / 3"
    o.show_lines(lines, spot, to_answer, covers)
    return o


def _messages(n):
    return [ChatLine("P%d" % i, "сообщение %d" % (i * 7919), "ru", "Nachricht %d" % i, True) for i in range(n)] + [ASKED]


@pytest.mark.parametrize("px", [18, 27])
@pytest.mark.parametrize("top", [60, 300, 420, 700])
def test_the_chat_stays_free_and_the_newest_message_keeps_its_answers(app, px, top):
    chat, screen = (100, top, 400, 1060 - top), (0, 0, 1920, 1080)
    lines = _messages(5)

    def spot(size):
        return geometry.overlay_spot(chat, size, screen)

    def covers(rect):
        return geometry.touches(rect, chat)
    o = _overlay(ASKED, lines, spot, covers, px)
    alone = _overlay(ASKED, [ASKED], spot, covers, px)
    bare = _overlay(None, [ASKED], spot, covers, px)
    assert o.lines == lines[-len(o.lines):] and o.lines[-1] is ASKED
    if covers(bare.rect_on_screen):                                   # no room even for the one: it stays all the same
        assert o.lines == [ASKED]
    else:
        assert not covers(o.rect_on_screen)
    assert (o.to_answer is ASKED) == (alone.to_answer is ASKED)       # the older messages go before the answers
    if top == 700 and px == 18:
        assert o.lines == lines                                       # room enough: nothing is left out
    o.close()
    alone.close()
    bare.close()


def test_without_room_the_answers_go_and_their_keys_too(chat, monkeypatch):
    """One message has its place beside the chat, with the block it would stand on it."""
    chat.says(ASKED)
    high = chat.overlay.height() - 20
    monkeypatch.setattr("fogtranslate.app.geometry.touches", lambda rect, box: rect[3] > high)
    for _ in range(3):
        chat.win._refresh_overlay()
        assert chat.overlay.isVisible() and chat.overlay.to_answer is None and chat.keys.now == []
    assert chat.keys.log == THREE                                     # not registered again with every look
    monkeypatch.setattr("fogtranslate.app.geometry.touches", lambda rect, box: True)
    chat.win._refresh_overlay()                                       # on the chat either way: the user put it there
    assert chat.overlay.to_answer == ASKED and chat.keys.now == THREE


@pytest.mark.parametrize("px", [18, 48])
def test_a_word_wider_than_the_window_is_seen_to_its_end(app, px):
    o = _overlay(None, [ASKED], px=px)
    wide, word = MAX_W - 2 * PAD, "W" * 80
    lines = -(-QFontMetrics(o.font_answer).horizontalAdvance(word) // wide)
    assert o._height(word, o.font_answer, wide) >= lines * QFontMetrics(o.font_answer).height()
    seen = QFontMetrics(o.font_answer).boundingRect(QRect(0, 0, wide, 100000), wrap(word, o.font_answer, wide), word)
    assert seen.width() <= wide
    assert wrap("Warum lasst ihr den Generator liegen? " * 4, o.font_answer, wide) == WRAP      # no word is torn apart
    o.close()


def test_without_answers_nothing_is_left_out(app):
    lines = _messages(5)
    o = _overlay(None, lines, covers=lambda rect: True)
    assert o.lines == lines
    o.close()


def test_the_answers_are_not_measured_again_while_nothing_changes(app, monkeypatch):
    o = TranslationOverlay(18)
    measured, painted, real = [], [], o.layout_size
    monkeypatch.setattr(o, "layout_size", lambda lines: (measured.append(1), real(lines))[1])
    monkeypatch.setattr(o, "update", lambda: painted.append(1))
    for _ in range(4):
        o.show_lines(_messages(5), lambda size: (100, 100), ASKED, lambda rect: rect[3] > 450)
    once = len(measured)
    assert 1 < once <= 6 and len(painted) == 1 and len(o.lines) < 6
    o.copied = 1
    o.show_lines(_messages(5), lambda size: (100, 100), ASKED, lambda rect: rect[3] > 450)
    assert (len(measured), len(painted)) == (once, 2)                 # "Copied" is painted, not measured
    o.close()


LONG = replace(ASKED, replies=(Reply("Ы" * 30 + " " + "ы" * 49, "Bedeutung " * 12), *RU[1:]))


@pytest.mark.parametrize("line", [ASKED, LONG], ids=["beside", "below"])
@pytest.mark.parametrize("px", [10, 18, 27, 48])
@pytest.mark.parametrize("code", list(i18n.LANGS))
def test_every_part_of_the_block_has_its_room(app, code, px, line):
    i18n.set_language(code)
    try:
        o = TranslationOverlay(px)
        o.language, o.to_answer, o.lines = code, line, [line]
        o.reply_keys = i18n.keys("Ctrl+Shift") + "+1 / 2 / 3"
        plain = TranslationOverlay(px)
        rows, height, width = o._answers()
        w, h = o.layout_size([line])
        assert h == plain.layout_size([line])[1] + 22 + height and w <= MAX_W
        answer, meaning, head = o._answer_fonts()
        inner, end = w - 2 * PAD, rows[0][0]
        assert end >= o._height(o._heading(), head, inner)
        for y, whole, reply, meaning_x, high in rows:
            assert y >= end
            text_x = o._number() + 9
            assert o._height(reply.text, answer, inner - text_x) <= high <= whole
            if meaning_x is None:
                assert high + o._height(reply.meaning, meaning, inner - text_x) <= whole
            else:
                for text, font in ((reply.meaning, meaning), (o._copied_text(), head)):
                    assert meaning_x + QFontMetrics(font).horizontalAdvance(text) <= inner
            end = y + whole
        assert end <= height
    finally:
        i18n.set_language("en")


def test_the_block_is_painted_below_the_messages(app):
    o = _overlay(ASKED, [ASKED])
    o.copied = 1
    picture = QImage(o.size(), QImage.Format.Format_ARGB32)
    picture.fill(0)
    o.render(picture)
    rows, height, _ = o._answers()
    top = o.height() - PAD - height
    for n, (y, whole, *_rest) in enumerate(rows):
        row = picture.copy(QRect(PAD, top + y, o.width() - 2 * PAD, whole))
        colours = {row.pixelColor(x, yy).name() for x in range(row.width()) for yy in range(row.height())}
        assert len(colours) > 5
        assert ("#86c79a" in colours) == (n == 1)                     # the copied one is marked, no other
    o.close()


def test_the_preview_shows_answers_when_they_are_switched_on(win, keys, board, monkeypatch):
    monkeypatch.setattr("fogtranslate.app.window.find_game", lambda: None)
    win.preview_overlay()
    assert win.overlay.to_answer is None and keys.now == []
    win.settings["suggest_replies"] = True
    win.preview_overlay()
    assert [r.meaning for r in win.overlay.to_answer.replies] == ["Thank you!", "Good game!", "One more?"] and keys.now == THREE
    win.overlay.hide()


# ---------------------------------------------------------------- the switch
def test_the_switch_is_kept_and_asks_anew(running):
    assert not running.win.suggest.isChecked()
    running.win.suggest.setChecked(True)
    assert running.starts == ["ollama"] and Settings()["suggest_replies"] is True
    running.win.suggest.setChecked(False)
    assert running.starts == ["ollama"] * 2 and Settings()["suggest_replies"] is False


def test_the_keys_at_first_leave_altgr_alone():
    """Windows takes AltGr for Ctrl+Alt: with these keys at first, nobody could write @ or # on a Swiss keyboard while answers
    are on screen."""
    from fogtranslate.config import DEFAULTS
    mods = [hotkey.parse("%s+%d" % (DEFAULTS["reply_keys"], n))[0] for n in (1, 2, 3)]
    assert mods == [hotkey.MODS["ctrl"] | hotkey.MODS["shift"]] * 3 and DEFAULTS["reply_keys"] == hotkey.REPLY_KEYS[0]


# ---------------------------------------------------------------- a click on an answer over the game
def _mouse(app, buttons, number, then=None, button="LeftButton"):
    """Down on answer ``number``, up on ``then`` (the same)."""
    button = getattr(Qt.MouseButton, button)
    QTest.mousePress(buttons, button, Qt.KeyboardModifier.NoModifier, buttons.fields[number].center())
    QTest.mouseRelease(buttons, button, Qt.KeyboardModifier.NoModifier, buttons.fields[number if then is None else then].center())
    app.processEvents()


def test_a_click_on_an_answer_copies_it(chat, app):
    chat.says(OLDER, ASKED)
    buttons = chat.overlay.buttons
    assert buttons.isVisible() and len(buttons.fields) == 3
    _mouse(app, buttons, 2)
    assert chat.board.texts == ["В другой раз!"] and chat.overlay.copied == 2
    _mouse(app, buttons, 0, then=1)                                   # drawn away: taken back
    _mouse(app, buttons, 0, button="RightButton")
    assert chat.board.texts == ["В другой раз!"]


def test_only_the_answers_can_be_clicked_and_never_take_the_focus(chat):
    chat.says(ChatLine("Bo", "gg", "en", "gg", False))
    assert not chat.overlay.buttons.isVisible()
    chat.says(ASKED)
    o, b = chat.overlay, chat.overlay.buttons
    through, no_focus = Qt.WindowType.WindowTransparentForInput, Qt.WindowType.WindowDoesNotAcceptFocus
    assert o.windowFlags() & through and o.windowFlags() & no_focus
    assert not b.windowFlags() & through and b.windowFlags() & no_focus and b.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert QRect(o.pos(), o.size()).contains(QRect(b.pos(), b.size()))      # within what the look thread blacks out
    top = o.height() - PAD - o._answers()[1]
    assert b.y() >= o.y() + top                                       # the messages and the line over the answers are not in it
    o.hide()
    assert not b.isVisible()


def test_the_fields_are_where_the_answers_are_painted(app):
    for px in (12, 18, 30):
        o = _overlay(ASKED, [OLDER, ASKED], px=px)
        rows, height, _w = o._answers()
        top = o.height() - PAD - height
        assert len(o._fields()) == len(rows)
        for (y, whole, *_), f in zip(rows, o._fields()):
            assert f.top() <= top + y and f.bottom() >= top + y + whole - 1 and o.rect().contains(f)
        for a, b in zip(o._fields(), o._fields()[1:]):
            assert not a.intersects(b)
        o.hide()


def test_a_click_that_began_on_other_answers_copies_nothing(chat, app):
    chat.says(ASKED)
    b = chat.overlay.buttons
    QTest.mousePress(b, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b.fields[0].center())
    chat.win._answers_from = 0.0
    chat.says(ChatLine("Bo", "trop fort ce match", "fr", "Starkes Spiel", True, replies=ES))
    chat.win._answers_from = 0.0
    QTest.mouseRelease(b, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b.fields[0].center())
    app.processEvents()
    assert chat.board.texts == []


def test_the_fields_are_unseen_but_not_wholly_transparent(app):
    """Windows passes a click on a wholly transparent pixel of such a window on to the game."""
    o = _overlay(ASKED, [ASKED])
    img = QImage(o.buttons.size(), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    o.buttons.render(img, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    at = o.buttons.fields[1].center()
    assert 1 <= img.pixelColor(at).alpha() <= 3
    o.buttons._hover(1)
    img.fill(0)
    o.buttons.render(img, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    assert img.pixelColor(at).alpha() > 10 and img.pixelColor(o.buttons.fields[0].center()).alpha() <= 3
    o.hide()
