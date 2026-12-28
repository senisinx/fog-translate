"""FTR-0024, second part: while the assistant is open the window waits, and what was sent is counted wherever its answer
arrives. Every service here is a dummy."""
import time
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from fogtranslate import app, i18n, relupdate, services, single, window
from fogtranslate.translate import Result, TranslateError
import test_own_click
import test_requests_costs_window
import test_switching
from test_requests_costs_window import assistant, today
from test_window import _pick

tests, win = test_requests_costs_window.tests, test_switching.win


def asked(win, service="ollama"):
    """The assistant with a test under way."""
    win.open_setup()
    wiz = win.wizard
    wiz.radios[service].setChecked(True)
    wiz.next()
    wiz.test()
    return wiz


@pytest.fixture
def ready(win, monkeypatch):
    """A click on Start would work. The list says how often it did."""
    starts = []
    monkeypatch.setattr(win, "_start_looper", lambda: starts.append(1))
    monkeypatch.setattr(win, "next_step", lambda: "")
    yield starts
    win.running = False


# ------------------------------------------------------------- one after the other
def test_the_window_waits_for_the_assistant(win):
    win.show()
    win.open_setup()
    assert win.wizard.windowModality() == Qt.WindowModality.ApplicationModal
    wiz = win.wizard
    win.open_setup()
    assert win.wizard is wiz                         # there is one
    wiz.skip()
    assert win.wizard is None
    win.open_setup()
    assert win.wizard is not wiz
    win.wizard.skip()


def test_the_tray_starts_nothing_beside_the_assistant(win, ready):
    win.settings["auto_start"] = True
    win.open_setup()
    win.toggle()
    assert not win.can_auto_start() and not win.auto_start_now() and not ready and not win.running
    win.wizard.skip()
    win.toggle()
    assert ready == [1] and win.running


def test_a_minimised_assistant_comes_back_when_the_program_is_asked_for(win):
    win.open_setup()
    win.wizard.showMinimized()
    win.shown_again()
    assert not win.wizard.isMinimized() and win.wizard.isVisible()
    win.wizard.skip()


# ------------------------------------------------------------- a test whose place is gone
@pytest.mark.parametrize("way", ["skip", "close"])
def test_a_test_of_a_closed_assistant_is_counted_with_its_answer(win, tests, way):
    tests.outcome = Result([], 0.25)
    tests.outcome.sent_at = sent = time.monotonic()
    wiz = asked(win)
    getattr(wiz, way)()
    win._pump()
    assert today() == 0 and win.engine.open_requests() == 1             # under way: its place is still taken
    tests.ended()
    win._pump()
    win._pump()
    assert today() == 1 and win.engine.open_requests() == 0
    assert sum(win.settings["spent"].values()) == 0.25 and win.engine._sent_at == sent


def test_a_test_of_a_closed_assistant_that_cost_nothing_counts_nothing(win, tests):
    tests.outcome = TranslateError("net")
    asked(win).skip()
    tests.ended()
    win._pump()
    assert today() == 0 and win.engine.open_requests() == 0


@pytest.mark.parametrize("came", [False, True], ids=["still open", "came just before"])
def test_the_end_of_the_program_counts_the_test_of_a_closed_assistant(win, tests, came):
    tests.outcome = Result([], 0.25)
    asked(win).skip()
    if came:
        tests.ended()
    assert win._count_the_rest() and today() == 1 and win.engine.open_requests() == 0
    assert sum(win.settings["spent"].values()) == (0.25 if came else 0.0)
    tests.ended()
    win._pump()
    assert today() == 1                              # once


def test_an_assistant_of_its_own_counts_when_it_is_closed(win, tests):
    """Without a window behind it nobody would see the answer."""
    wiz = assistant(win.settings)
    wiz.radios["ollama"].setChecked(True)
    wiz.next()
    wiz.test()
    wiz.close()
    assert today() == 1
    tests.ended()


@pytest.mark.parametrize("where", ["window", "assistant"])
def test_a_place_is_given_back_whatever_happens_while_counting(win, tests, monkeypatch, where):
    _pick(win, "ollama")
    box = win
    if where == "assistant":
        box = asked(win)
    else:
        win.test_service()

    def broken(*a, **k):
        raise ZeroDivisionError
    tests.ended()
    with monkeypatch.context() as m:
        m.setattr(services, "count_test", broken)
        with pytest.raises(ZeroDivisionError):
            box._pump()
    assert win.engine.open_requests() == 0
    if where == "assistant":
        win.wizard.skip()


# ------------------------------------------------------------- what is said belongs to what is chosen
@pytest.mark.parametrize("outcome", [Result([], 0.25), TranslateError("notice"), TranslateError("quota")],
                         ids=["fine", "notice", "limit"])
def test_the_window_says_nothing_about_the_service_before(win, tests, outcome):
    _pick(win, "ollama")
    tests.outcome = outcome
    win.test_service()
    _pick(win, "claude")
    tests.ended()
    win._pump()
    assert not win._test_until and win.test_btn.isEnabled() and today() == (1 if isinstance(outcome, Result) else 0)
    _pick(win, "ollama")
    win.test_service()
    tests.ended()
    win._pump()
    assert win._test_until                           # the chosen one: it is said


@pytest.mark.parametrize("outcome", [Result([], 0.25), TranslateError("quota")], ids=["fine", "limit"])
def test_the_assistant_says_nothing_about_the_service_before(win, tests, outcome):
    tests.outcome = outcome
    test_own_click.ready(win.settings, "claude")
    wiz = asked(win)
    wiz.back()
    wiz.radios["claude"].setChecked(True)
    wiz.next()
    before = wiz.result.text()
    tests.ended()
    wiz._pump()
    assert wiz.result.text() == before and wiz.test_btn.isEnabled() and today() == (1 if isinstance(outcome, Result) else 0)
    wiz.skip()


# ------------------------------------------------------------- the update
@pytest.mark.parametrize("saved", [True, False])
def test_everything_is_counted_before_the_setup_starts(win, tests, monkeypatch, saved):
    _pick(win, "ollama")
    win.test_service()
    at, ends = [], []
    monkeypatch.setattr(relupdate, "start_setup", lambda *a: at.append(today()) or True)
    monkeypatch.setattr(win, "quit", lambda: ends.append(1))
    if not saved:
        monkeypatch.setattr(type(win.settings), "_write", lambda self: (_ for _ in ()).throw(OSError(28, "x")))
    win._setup_file = ("x", "y")
    win._release_install()
    assert (at, ends) == (([1], [1]) if saved else ([], []))
    assert win._setup_file == ("x", "y")             # not saved: a click may try once more


def test_what_arrives_while_the_program_would_end_is_not_lost(win):
    """It stays when the setup does not start: a button may be waiting for that."""
    win.models_btn.setEnabled(False)
    for item in (("models", ("ollama", [])), ("tick", None)):
        win.results.put(item)
    win._count_the_rest()
    assert [win.results.get_nowait()[0] for _ in range(win.results.qsize())] == ["models", "tick"]


# ------------------------------------------------------------- the picture to mark the area on
@pytest.mark.parametrize("there,grabs", [([False], 0), ([True, False], 1)], ids=["before", "meanwhile"])
def test_the_picture_to_mark_on_shows_the_game_or_there_is_none(win, monkeypatch, there, grabs):
    from fogtranslate import grab
    grabbed = []
    monkeypatch.setattr(grab, "Grabber", lambda: SimpleNamespace(
        grab=lambda box: grabbed.append(box) or np.zeros((50, 80, 3), np.uint8), close=lambda: None))
    monkeypatch.setattr(window, "still_there", lambda game: there.pop(0))
    win._open_picker(SimpleNamespace(client=(0, 0, 80, 50), minimized=False, hwnd=1))
    assert win.picker is None and len(grabbed) == grabs and win._test_until and win.isVisible()


# ------------------------------------------------------------- a copy that cannot show itself here
@pytest.mark.parametrize("here", [True, False], ids=["this Windows session", "another one"])
def test_a_second_start_says_so_when_the_first_cannot_come_up(monkeypatch, here):
    said = []
    monkeypatch.setattr(single, "claim", lambda *a, **k: False)
    monkeypatch.setattr(single, "shown", here)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    monkeypatch.setattr(app, "MainWindow", None)
    assert app.run([]) == 0 and len(said) == (0 if here else 1)
    assert here or i18n.tr("Fog Translate is already running elsewhere and uses these settings. Quit it there first, "
                           "then start it again.") == said[0]


@pytest.mark.skipif(not window.IS_WIN, reason="Windows only")
def test_it_is_known_whether_the_first_copy_was_asked(monkeypatch):
    """Its name is of this Windows session, the lock on the settings holds for all."""
    monkeypatch.setattr(single, "LOCK_WAIT_S", 0.0)
    k32 = single._k32()
    other = k32.CreateEventW(None, False, False, "Local\\FogTranslate.Test.Shown")
    try:
        assert not single.claim("Local\\FogTranslate.Test.Shown") and single.shown
    finally:
        k32.CloseHandle(other)
    monkeypatch.setattr(single, "_lock_settings", lambda: False)
    assert not single.claim("Local\\FogTranslate.Test.Shown") and not single.shown
