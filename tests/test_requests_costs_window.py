"""FTR-0020, the window's part: tests of the service, closing. Nothing is sent, the services are dummies."""
import threading
from datetime import datetime
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6.QtWidgets")

from fogtranslate import services, wizard  # noqa: E402
from fogtranslate.config import Settings  # noqa: E402
from fogtranslate.translate import Result, TranslateError, Worker  # noqa: E402
from test_switching import LIMIT, Service, finish, message, win  # noqa: E402,F401
from test_window import _pick  # noqa: E402


def today(settings=None):
    """Counted today – by the settings file without ``settings``."""
    return (settings or Settings()).requests_today(datetime.now().strftime("%Y-%m-%d"))


def spent():
    return sum(Settings()["spent"].values())


def sends(win, service):  # noqa: F811
    win.engine.worker = Worker(service, lambda o: win.results.put(("answer", o)))
    win.engine._open += 1
    assert win.engine.worker.submit(None) and service.asked.wait(LIMIT)
    return win.engine.worker


@pytest.fixture
def tests(monkeypatch):
    """Every test of the service waits in here until ``go``."""
    t = SimpleNamespace(asked=[], go=threading.Event(), outcome=Result([], 0.25))

    def request(settings, make=None):
        t.asked.append(settings["service"])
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
def test_an_answer_that_is_there_when_the_window_closes_is_counted(win):  # noqa: F811
    service = Service()
    finish(service, sends(win, service), message())
    win.close()
    assert today() == 1 and spent() == pytest.approx(0.01)


def test_a_request_still_open_when_the_window_closes_counts_once_without_a_cost(win):  # noqa: F811
    service = Service()
    worker = sends(win, service)
    win.close()
    assert today() == 1 and spent() == 0
    finish(service, worker, message())
    win._pump()
    win.close()
    assert today() == 1


def test_a_request_that_failed_before_the_window_closes_does_not_count(win):  # noqa: F811
    service = Service()
    finish(service, sends(win, service), TranslateError("net"))
    win.close()
    assert today() == 0


def test_hiding_to_the_tray_counts_nothing(win):  # noqa: F811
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
def test_a_test_counts_when_the_window_closes_before_it_was_shown(win, tests, there):  # noqa: F811
    _pick(win, "ollama")
    win.test_service()
    if there:
        tests.ended()
    win.close()
    assert today() == 1 and spent() == (0.25 if there else 0)
    tests.ended()
    win._pump()
    assert today() == 1


def test_a_restart_after_an_update_counts_before_the_new_copy_starts(win, monkeypatch):  # noqa: F811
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
def test_a_test_in_the_assistant_counts_once_however_it_ends(win, tests, how, there):  # noqa: F811
    wiz = assistant(win.settings)
    win.wizard = wiz
    wiz.test()
    if there:
        tests.ended()
    {"skip": wiz.skip, "close": wiz.close, "main window": win.close}[how]()
    assert today() == 1 and spent() == (0.25 if there else 0)
    tests.ended()
    wiz._pump() if wiz._open else None
    wiz.close()
    win.close()
    assert today() == 1


# ------------------------------------------------------------- the daily limit
def test_no_test_at_the_daily_limit(win, tests):  # noqa: F811
    _pick(win, "ollama")
    win.settings["daily_cap"] = 2
    win.engine._open = 1
    win.test_service()                               # one under way, this is the second
    assert tests.asked == ["ollama"]
    tests.ended()
    win._pump()
    assert today() == 1
    win.test_service()
    assert tests.asked == ["ollama"] and win.test_btn.isEnabled()
    assert "limit" in win.status.text()


def test_no_test_in_the_assistant_at_the_daily_limit(win, tests):  # noqa: F811
    s = win.settings
    s["daily_cap"] = 1
    wiz = assistant(s, under_way=lambda: 1)
    wiz.test()
    assert tests.asked == [] and "limit" in wiz.result.text() and wiz.test_btn.isEnabled()
    wiz._under_way = lambda: 0
    wiz.test()
    tests.ended()
    wiz._pump()
    assert tests.asked == ["ollama"] and today() == 1
    wiz.test()
    assert tests.asked == ["ollama"] and "limit" in wiz.result.text()
    wiz.close()


# ------------------------------------------------------------- another service
def test_an_answer_after_the_change_to_an_unconfirmed_service_is_only_counted(win):  # noqa: F811
    _pick(win, "ollama")
    service = Service()
    old = sends(win, service)
    win.running = True
    _pick(win, "claude")
    assert win.engine.status == "unconfirmed"
    finish(service, old, message())
    win._pump()
    assert win.engine.status == "unconfirmed" and win.engine.messages() == [] and today() == 1


def test_a_test_dropped_because_of_another_service_says_nothing(win, tests):  # noqa: F811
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
