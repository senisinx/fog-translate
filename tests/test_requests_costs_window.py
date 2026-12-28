"""FTR-0020, the window's part: tests of the service, closing. Nothing is sent, the services are dummies."""
import queue
import threading
from datetime import datetime
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6.QtWidgets")

from fogtranslate import services, wizard  # noqa: E402
from fogtranslate.config import Settings  # noqa: E402
from fogtranslate.translate import Result, TranslateError, Worker  # noqa: E402
import test_switching  # noqa: E402
from test_switching import LIMIT, Service, finish, message  # noqa: E402
from test_window import _pick  # noqa: E402

win = test_switching.win                         # the window of these tests


def today(settings=None):
    """Counted today – by the settings file without ``settings``."""
    return (settings or Settings()).requests_today(datetime.now().strftime("%Y-%m-%d"))


def spent():
    return sum(Settings()["spent"].values())


def sends(win, service):
    win.engine.worker = Worker(service, lambda o: win.results.put(("answer", o)))
    win.engine._open += 1
    assert win.engine.worker.submit(None) and service.asked.wait(LIMIT)
    return win.engine.worker


@pytest.fixture
def tests(monkeypatch):
    """Every test of the service waits in here until ``go``."""
    t = SimpleNamespace(asked=[], began=threading.Event(), go=threading.Event(), outcome=Result([], 0.25))

    def request(settings, make=None, service=None):
        t.asked.append(settings["service"])
        t.began.set()
        assert t.go.wait(LIMIT)
        return t.outcome
    monkeypatch.setattr(services, "test_request", request)

    def ended():
        t.go.set()
        for thread in threading.enumerate():
            if thread.name in ("test", "setup-test"):
                thread.join(LIMIT)
    t.ended = ended
    yield t
    ended()


def assistant(s, **kw):
    s["service"] = "ollama"
    wiz = wizard.SetupWizard(s, **kw)
    wiz.radios["ollama"].setChecked(True)
    wiz.next()
    return wiz


# ------------------------------------------------------------- closing
def test_an_answer_that_is_there_when_the_window_closes_is_counted(win):
    service = Service()
    finish(service, sends(win, service), message())
    win.close()
    assert today() == 1 and spent() == pytest.approx(0.01)


def test_a_request_still_open_when_the_window_closes_counts_once_without_a_cost(win):
    service = Service()
    worker = sends(win, service)
    win.close()
    assert today() == 1 and spent() == 0
    finish(service, worker, message())
    win._pump()
    win.close()
    assert today() == 1


def test_a_request_that_failed_before_the_window_closes_does_not_count(win):
    service = Service()
    finish(service, sends(win, service), TranslateError("net"))
    win.close()
    assert today() == 0


def test_hiding_to_the_tray_counts_nothing(win):
    service = Service()
    worker = sends(win, service)
    win.settings["close_to_tray"], win.tray = True, SimpleNamespace(hide=lambda: None)
    win.close()
    win.tray = None
    assert today(win.settings) == 0 and win.engine.open_requests() == 1
    finish(service, worker, message())
    win._pump()
    assert today() == 1 and spent() == pytest.approx(0.01)


@pytest.mark.parametrize("there", [True, False], ids=["answered", "open"])
def test_a_test_counts_when_the_window_closes_before_it_was_shown(win, tests, there):
    _pick(win, "ollama")
    win.test_service()
    if there:
        tests.ended()
    win.close()
    assert today() == 1 and spent() == (0.25 if there else 0)
    tests.ended()
    win._pump()
    assert today() == 1


def test_a_restart_after_an_update_counts_before_the_new_copy_starts(win, monkeypatch):
    from fogtranslate import single, update
    service, seen = Service(), []
    sends(win, service)
    monkeypatch.setattr(update, "apply", lambda *a: SimpleNamespace(state="done"))
    monkeypatch.setattr(single, "release", lambda: None)
    monkeypatch.setattr(update, "restart", lambda: seen.append(today()) or True)
    win._update = SimpleNamespace(commit="x")
    win._update_apply()
    assert seen == [1]
    service.go.set()


@pytest.mark.parametrize("there", [True, False], ids=["answered", "open"])
@pytest.mark.parametrize("how", ["skip", "close", "main window"])
def test_a_test_in_the_assistant_counts_once_however_it_ends(win, tests, how, there):
    wiz = assistant(win.settings)
    win.wizard = wiz
    wiz.test()
    if there:
        tests.ended()
    {"skip": wiz.skip, "close": wiz.close, "main window": win.close}[how]()
    assert today() == 1 and spent() == (0.25 if there else 0)
    tests.ended()
    wiz._pump()
    wiz.close()
    win.close()
    assert today() == 1


@pytest.fixture
def each(monkeypatch):
    """Tests of the service that end one by one: ``each.start(click)`` → its end, called with the outcome."""
    asked = queue.Queue()

    def request(settings, make=None, service=None):
        mine = queue.Queue()
        asked.put((threading.current_thread(), mine))
        return mine.get(timeout=LIMIT)
    monkeypatch.setattr(services, "test_request", request)

    def start(click):
        click()
        thread, mine = asked.get(timeout=LIMIT)

        def ended(outcome):
            mine.put(outcome)
            thread.join(LIMIT)
        return ended
    return SimpleNamespace(start=start)


@pytest.mark.parametrize("late", [TranslateError("net"), Result([], 9.0)], ids=["failed", "answered"])
@pytest.mark.parametrize("first", ["old", "new"])
@pytest.mark.parametrize("where", ["window", "assistant"])
def test_a_test_counted_before_a_restart_that_did_not_come_counts_once(win, each, where, first, late):
    """The program goes on, and the next test may be answered before the one that was counted."""
    if where == "window":
        _pick(win, "ollama")
        click, pump, button = win.test_service, win._pump, lambda: win.test_btn
    else:
        wiz = win.wizard = assistant(win.settings)
        click, pump, button = wiz.test, wiz._pump, lambda: wiz.test_btn
    old = each.start(click)
    assert win._count_the_rest() and today() == 1
    win.wizard = None
    new = each.start(click)
    for end in (old, new) if first == "old" else (new, old):
        end(late if end is old else Result([], 0.25))
        pump()
        assert today() == (1 if first == "old" and end is old else 2) and button().isEnabled()
    assert spent() == 0.25
    if where == "assistant":
        assert not wiz._open
        wiz.close()
    win.close()
    assert today() == 2 and spent() == 0.25


@pytest.mark.parametrize("where", ["window", "assistant"])
def test_a_test_whose_thread_does_not_start_is_not_counted(win, monkeypatch, where):
    if where == "window":
        _pick(win, "ollama")
        click, pump, button, says = win.test_service, win._pump, win.test_btn, win.status
    else:
        wiz = win.wizard = assistant(win.settings)
        click, pump, button, says = wiz.test, wiz._pump, wiz.test_btn, wiz.result
    start = threading.Thread.start

    def full(thread):
        if thread.name in ("test", "setup-test"):
            raise RuntimeError("can't start new thread")
        start(thread)
    monkeypatch.setattr(threading.Thread, "start", full)
    click()
    pump()
    assert button.isEnabled() and "failed" in says.text() and win.engine.open_requests() == 0
    win.close()
    assert today() == 0


@pytest.mark.parametrize("why", ["in use", "locked since the start"])
def test_no_restart_after_an_update_while_the_settings_cannot_be_saved(win, monkeypatch, why):
    """The new copy would begin with the numbers of before."""
    from fogtranslate import single, update
    service, done, write = Service(), [], win.settings._write
    worker = sends(win, service)
    monkeypatch.setattr(update, "apply", lambda *a: SimpleNamespace(state="done"))
    monkeypatch.setattr(single, "release", lambda: done.append("release"))
    monkeypatch.setattr(update, "restart", lambda: done.append("restart") or True)

    def in_use():
        raise PermissionError(13, "in use")
    if why == "in use":
        monkeypatch.setattr(win.settings, "_write", in_use)
    else:
        win.settings.locked = True
    win._update = SimpleNamespace(commit="x")
    win._update_apply()
    assert done == [] and "please restart" in win.status.text()
    finish(service, worker, message())
    monkeypatch.setattr(win.settings, "_write", write)
    win.settings.locked = False
    win._pump()                                      # the program goes on: counted once, saved as soon as that works
    assert today() == today(win.settings) == 1


@pytest.mark.parametrize("beside", ["nothing", "assistant"])
def test_the_next_copy_starts_only_after_everything_was_saved(monkeypatch, beside):
    """``run`` with the real event loop: what is still open is counted, then the name of the running copy is free."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from fogtranslate import app as program, hotkey, relupdate, single
    app = QApplication.instance() or QApplication([])
    s, order = Settings(), []
    s.values.update(setup_done=True, service="ollama", auto_start=False)
    s.save()
    save = Settings.save
    monkeypatch.setattr(Settings, "save", lambda self: (order.append("save"), save(self))[1])
    monkeypatch.setattr(single, "claim", lambda: True)
    monkeypatch.setattr(single, "release", lambda: order.append("release"))
    monkeypatch.setattr(relupdate, "claim_mutex", lambda: None)
    monkeypatch.setattr(hotkey.Hotkey, "start", lambda _self, _app: False)
    monkeypatch.setattr(program.MainWindow, "setup_tray", lambda _self, _app: False)

    def begun(window):
        if beside == "assistant":
            window.open_setup()
        window.engine._open = 1
        del order[:]
        QTimer.singleShot(0, window.quit)
    monkeypatch.setattr(program.MainWindow, "look_after_start", begun)
    stuck = QTimer(singleShot=True, interval=1000 * LIMIT, timeout=lambda: app.exit(5))
    stuck.start()
    assert program.run([]) == 0
    stuck.stop()
    assert order.count("release") == 1 and order[-1] == "release" and "save" in order and today() == 1


# ------------------------------------------------------------- the daily limit
def test_no_test_at_the_daily_limit(win, tests):
    _pick(win, "ollama")
    win.settings["daily_cap"] = 2
    win.engine._open = 1
    win.test_service()                               # one under way, this is the second
    assert tests.began.wait(LIMIT)
    assert tests.asked == ["ollama"]
    tests.ended()
    win._pump()
    assert today() == 1
    win.test_service()
    assert tests.asked == ["ollama"] and win.test_btn.isEnabled()
    assert "limit" in win.status.text()


def test_no_test_in_the_assistant_at_the_daily_limit(win, tests):
    s = win.settings
    s["daily_cap"] = 1
    win.engine._open = 1
    wiz = assistant(s, engine=win.engine)
    wiz.test()
    assert tests.asked == [] and "limit" in wiz.result.text() and wiz.test_btn.isEnabled()
    win.engine._open = 0
    wiz.test()
    tests.ended()
    wiz._pump()
    assert tests.asked == ["ollama"] and today() == 1
    wiz.test()
    assert tests.asked == ["ollama"] and "limit" in wiz.result.text()
    wiz.close()


# ------------------------------------------------------------- another service
def test_an_answer_after_the_change_to_an_unconfirmed_service_is_only_counted(win):
    _pick(win, "ollama")
    service = Service()
    old = sends(win, service)
    win.running = True
    _pick(win, "claude")
    assert win.engine.status == "unconfirmed"
    finish(service, old, message())
    win._pump()
    assert win.engine.status == "unconfirmed" and win.engine.messages() == [] and today() == 1


def test_a_test_dropped_because_of_another_service_says_nothing(win, tests):
    tests.outcome = TranslateError("changed")
    _pick(win, "ollama")
    win.test_service()
    _pick(win, "gemini")
    tests.ended()
    win._pump()
    assert "failed" not in win.status.text() and "Testing" not in win.status.text() and win.test_btn.isEnabled()
    wiz = assistant(win.settings)
    wiz.test()
    tests.ended()
    wiz._pump()
    assert wiz.result.text() == "" and today() == 0
    wiz.close()
