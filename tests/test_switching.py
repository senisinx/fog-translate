"""Service and area changes take effect at once; one request at a time. Threads are stopped at fixed points
(events), never by waiting. All pictures here are made up."""
import queue
import sys
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from fogtranslate import geometry, looper, translate, window
from fogtranslate.lines import ChatLine
from fogtranslate.looper import Looper
from fogtranslate.translate import Result, TranslateError, Worker
from test_field import FREE, GAME, Play, chat, scene
from test_waiting import no_line

DAY = "2026-12-26"
LIMIT = 10                                          # seconds: only so that a failing test ends
FIND_GAME = window.find_game                        # conftest puts one in its place that never finds the game


class Idle:
    busy = False

    def submit(self, img):
        return False


class Service:
    """A translator whose requests end when the test says so."""

    def __init__(self):
        self.sent, self.asked, self.go, self.outcome = [], threading.Event(), threading.Event(), Result([], 0.01)

    def request(self, img):
        self.sent.append(img)
        self.asked.set()
        assert self.go.wait(LIMIT)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


class Quick:
    """A translator that answers at once and notes what it was sent."""

    def __init__(self, notes):
        self.notes = notes

    def request(self, img):
        self.notes.submit(img)
        return Result([], 0.0)


def running(service, e):
    """The engine with a real worker; its answers wait in the queue like in the window."""
    box = queue.Queue()
    e.worker = Worker(service, box.put)
    return box


def finish(service, worker, outcome=None):
    """The request ends and its thread is through: the answer is in the queue, the worker free again."""
    if outcome is not None:
        service.outcome = outcome
    service.go.set()
    assert worker._busy.acquire(timeout=LIMIT)
    worker._busy.release()
    service.go.clear()
    service.asked.clear()


def see(p, img, times=3, step=10.0):
    for _ in range(times):
        p.e.look(p.game, True, lambda box: img, FREE)
        p.t += step


def message(text="hola"):
    return Result([ChatLine("Meg", text, "es", "hallo", True)], 0.01)


# ------------------------------------------------------------- 1: another service
def test_a_look_thread_stopped_while_it_starts_never_sets_its_worker(monkeypatch):
    p, made, go = Play(), threading.Event(), threading.Event()
    old, new = object(), object()

    def held(translator, done):
        worker = Worker(translator, done)
        if translator is old:
            made.set()
            assert go.wait(LIMIT)
        return worker
    monkeypatch.setattr(looper, "Worker", held)
    said, grabber = queue.Queue(), lambda: SimpleNamespace(grab=lambda box: None, close=lambda: None)
    first = Looper(p.e, lambda: old, queue.Queue().put, 0.2, grabber_factory=grabber, find_game=lambda: None)
    second = Looper(p.e, lambda: new, said.put, 0.2, grabber_factory=grabber, find_game=lambda: None)
    first.start()
    assert made.wait(LIMIT)
    first.stop()                                     # as the window does it: stop, "starting", the next one
    p.e.starting(Idle())
    second.start()
    assert said.get(timeout=LIMIT)[0] == "started"
    go.set()
    first.join(LIMIT)
    try:
        assert p.e.worker.translator is new
    finally:
        second.stop()
        second.join(LIMIT)


def test_nothing_is_sent_once_the_look_thread_was_stopped():
    """Stop, or the notice unticked, while the picture is being taken."""
    p, held, go = Play(), threading.Event(), threading.Event()
    p.e._not_before = 100.0
    see(p, chat(2), step=0.5)
    p.t = 200.0

    def grab(box):
        held.set()
        assert go.wait(LIMIT)
        return chat(2)
    loop = Looper(p.e, lambda: Quick(p.worker), queue.Queue().put, 0.2, find_game=lambda: GAME, in_front=lambda g: True, region_free=FREE,
                  grabber_factory=lambda: SimpleNamespace(grab=grab, close=lambda: None))
    loop.start()
    assert held.wait(LIMIT)
    loop.stop()
    go.set()
    loop.join(LIMIT)
    assert not loop.is_alive() and p.worker.sent == []


def test_what_waits_does_not_go_to_the_next_service():
    p, one, other = Play(), Service(), Service()
    p.e._not_before = 100.0
    see(p, chat(2), step=0.5)
    assert p.e._pending is not None
    p.e.starting(Idle())
    p.e.worker = Worker(other, queue.Queue().put)
    p.t = 200.0
    see(p, scene().astype(np.uint8), 2)              # no chat to see: only what waited could go
    other.go.set()
    assert other.sent == [] and one.sent == []


def test_what_waited_is_read_again_by_the_next_service():
    p = Play()
    p.e._not_before = 100.0
    see(p, chat(2), step=0.5)
    p.e.starting(Idle())
    p.e.worker = p.worker
    p.t = 200.0
    see(p, chat(2))
    assert len(p.worker.sent) == 1


def test_what_the_service_before_was_asked_is_asked_again():
    """Its answer comes too late to be shown, so the next service reads the same text."""
    p, one = Play(), Service()
    running(one, p.e)
    see(p, chat(2))
    assert one.asked.wait(LIMIT)
    p.e.starting(Idle())
    p.e.worker = p.worker
    see(p, chat(2))
    assert len(p.worker.sent) == 1
    one.go.set()


def test_changing_settings_with_nothing_open_costs_no_request():
    p = Play()
    assert p.look(chat(2), 3, reads=True) == 1
    p.e.starting(Idle())
    p.e.worker = p.worker
    p.t += 100
    assert p.look(chat(2), 6) == 0


@pytest.mark.parametrize("outcome", [message(), Result([], 0.01), TranslateError("quota"), TranslateError("refused")],
                         ids=["message", "empty", "quota", "refused"])
def test_an_answer_of_the_service_before_is_only_counted(outcome):
    p, service = Play(), Service()
    box = running(service, p.e)
    old = p.e.worker
    see(p, chat(2))
    assert service.asked.wait(LIMIT)
    p.e.starting(Idle())
    before = p.e.status, p.e.error, p.e._not_before, p.e._empty
    finish(service, old, outcome)
    assert p.e.answer(box.get(timeout=LIMIT)) is False
    assert (p.e.status, p.e.error, p.e._not_before, p.e._empty) == before and p.e.messages() == []
    assert p.s.requests_today(DAY) == (0 if getattr(outcome, "kind", "") == "quota" else 1) and p.e._open == 0
    assert p.s["spent"].get("2026-12", 0.0) == getattr(outcome, "cost_usd", 0.0)
    p.e.worker = p.worker                            # but a reached limit is one of the service, also for the worker of now
    assert p.e._can_send(p.t + 20) is (getattr(outcome, "kind", "") != "quota")


# ------------------------------------------------------------- 2: another area
def test_the_area_changes_in_one_step(monkeypatch):
    """The look thread gets its chance right after the new area is written: it must have to wait."""
    p = Play()
    p.e._not_before = 100.0
    see(p, no_line(2), step=0.5)
    assert p.e._pending is not None
    p.t, p.e._not_before = 200.0, -1e9
    nothing, write = scene().astype(np.uint8), type(p.s).__setitem__

    def look():
        if p.e.lock.acquire(blocking=False):
            try:
                p.e.look(p.game, True, lambda box: nothing, FREE)
            finally:
                p.e.lock.release()

    def written(self, key, value):
        write(self, key, value)
        if key == "region":
            t = threading.Thread(target=look)
            t.start()
            t.join(LIMIT)
    monkeypatch.setattr(type(p.s), "__setitem__", written)
    area = [0.1] + list(p.s["region"][1:])
    switch(p, area)
    assert p.s["region"] == area
    see(p, nothing)
    assert p.worker.sent == []


def switch(p, area):
    """The window's own steps (app._picked) without a window."""
    from fogtranslate.app import MainWindow
    win = SimpleNamespace(_start_after_pick=False, settings=p.s, engine=p.e, running=True, picker=None,
                          auto_start_now=lambda: None, _refresh=lambda: None)
    MainWindow._picked(win, area)


@pytest.mark.parametrize("outcome", [message(), Result([], 0.01)], ids=["message", "empty"])
def test_an_answer_from_the_area_before_fills_nothing(outcome):
    p, service = Play(), Service()
    box = running(service, p.e)
    see(p, chat(2))
    assert service.asked.wait(LIMIT)
    p.e.new_area()
    finish(service, p.e.worker, outcome)
    assert p.e.answer(box.get(timeout=LIMIT)) is False
    assert p.e.messages() == [] and p.e.visible() == [] and p.s["chat_field"] is None
    assert p.e._not_before <= p.t and p.e._empty == 0 and p.e._unread is None
    assert p.s.requests_today(DAY) == 1
    see(p, chat(3), 4)
    assert service.asked.wait(LIMIT) and len(service.sent) == 2           # goes on in the new area
    service.go.set()


def test_the_first_answer_from_a_new_area_counts_when_nothing_was_open():
    p = Play()
    assert p.look(chat(2), 3, reads=True) == 1
    p.e.new_area()
    p.t += 100
    assert p.look(chat(3), 3, reads=True) == 1
    assert len(p.e.messages()) == 1


@pytest.mark.parametrize("kind", ["quota", "net"])
def test_an_error_from_the_area_before_still_makes_the_program_wait(kind):
    """It is the service's, whatever was marked."""
    p, service = Play(), Service()
    box = running(service, p.e)
    see(p, chat(2))
    p.e.new_area()
    finish(service, p.e.worker, TranslateError(kind))
    p.e.answer(box.get(timeout=LIMIT))
    assert p.e._not_before > p.t and p.e.error == kind


@pytest.mark.parametrize("change", ["area", "service"])
def test_an_empty_answer_from_before_does_not_enlarge_what_waits_now(change):
    """The same text is there again: it waits for its own first request."""
    p, service = Play(), Service()
    box = running(service, p.e)
    old = p.e.worker
    see(p, no_line(3))
    assert service.asked.wait(LIMIT)
    p.e.new_area() if change == "area" else p.e.starting(Idle())
    see(p, no_line(3))
    assert p.e._pending is not None
    finish(service, old, Result([], 0.01))
    p.e.answer(box.get(timeout=LIMIT))
    assert not p.e._second and not p.e._large and p.e._unread is None
    p.e.worker = p.worker
    p.t += 100
    see(p, no_line(3), 1)
    assert [x.shape[0] for x in p.worker.sent] == [407]


# ------------------------------------------------------------- 3: one request at a time
def test_no_request_before_the_last_answer_was_handled():
    p, service = Play(), Service()
    box = running(service, p.e)
    see(p, chat(2))
    see(p, chat(5))                                  # waits
    finish(service, p.e.worker, TranslateError("quota"))
    see(p, chat(5), 3)                               # the worker is free, the answer still in the queue
    assert len(service.sent) == 1
    p.e.answer(box.get(timeout=LIMIT))
    see(p, chat(5), 3)
    assert len(service.sent) == 1                    # the limit's pause holds
    p.t += 100
    see(p, chat(5), 3)
    assert service.asked.wait(LIMIT) and len(service.sent) == 2
    service.go.set()


def goes_on(p, service):
    """After whatever happened, new text is sent again."""
    p.t += 1000
    n = len(service.sent)
    see(p, chat(7), 4, step=20.0)
    assert service.asked.wait(LIMIT) and len(service.sent) == n + 1
    service.go.set()


def test_a_restart_during_a_request_does_not_stop_the_translation():
    p, one, other = Play(), Service(), Service()
    late = running(one, p.e)
    old = p.e.worker
    see(p, chat(2))
    p.e.starting(Idle())
    box = running(other, p.e)                        # the answer before never came so far
    see(p, chat(4), 4)
    assert other.asked.wait(LIMIT)
    finish(one, old, message("old"))                 # it comes while the next request is open …
    p.e.answer(late.get(timeout=LIMIT))
    see(p, chat(6), 4)
    finish(other, p.e.worker, message("new"))
    see(p, chat(6), 3)
    assert len(other.sent) == 1                      # … and does not free the way for a third
    p.e.answer(box.get(timeout=LIMIT))
    assert [ln.text for ln in p.e.messages()] == ["new"] and p.e._open == 0
    goes_on(p, other)


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
@pytest.mark.parametrize("outcome", [ValueError("x"), SystemExit(1)], ids=["error", "exit"])
def test_every_request_gets_exactly_one_answer(outcome):
    p, service = Play(), Service()
    box = running(service, p.e)
    see(p, chat(2))
    finish(service, p.e.worker, outcome)
    p.e.answer(box.get_nowait())
    assert box.empty()
    goes_on(p, service)


def test_an_error_while_passing_an_answer_on_frees_the_worker_and_is_not_an_answer():
    calls = []

    def broken(outcome):
        calls.append(outcome)
        raise RuntimeError("x")
    service, hook = Service(), threading.excepthook
    threading.excepthook = lambda args: None
    try:
        worker = Worker(service, broken)
        assert worker.submit(None)
        finish(service, worker, message())
    finally:
        threading.excepthook = hook
    assert len(calls) == 1


def test_a_thread_that_cannot_start_does_not_stop_the_translation(monkeypatch):
    p, service = Play(), Service()
    running(service, p.e)

    class Full(threading.Thread):
        def start(self):
            raise RuntimeError("can't start new thread")
    with monkeypatch.context() as m:
        m.setattr(translate, "threading", SimpleNamespace(Thread=Full, Lock=threading.Lock))
        try:
            see(p, chat(2))
        except RuntimeError:                         # the look thread logs it and goes on
            pass
    assert not p.e.worker.busy and p.e._open == 0
    goes_on(p, service)


def test_an_error_while_an_answer_is_handled_does_not_stop_the_translation(monkeypatch):
    p, service = Play(), Service()
    box = running(service, p.e)
    see(p, chat(2))
    finish(service, p.e.worker, message())
    with monkeypatch.context() as m:
        m.setattr(p.e.transcript, "add", lambda lines: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            p.e.answer(box.get(timeout=LIMIT))
    goes_on(p, service)


def test_the_daily_limit_still_counts_the_open_request_of_the_service_before():
    p, one = Play(), Service()
    p.s["daily_cap"] = 1
    running(one, p.e)
    see(p, chat(2))
    p.e.starting(Idle())
    p.e.worker = p.worker
    see(p, chat(4), 4)
    assert p.worker.sent == [] and p.e.status == "cap"
    one.go.set()


# ------------------------------------------------------------- the window
@pytest.fixture
def win():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication
    from fogtranslate.app import MainWindow
    from fogtranslate.config import Settings
    app = QApplication.instance() or QApplication([])
    w = MainWindow(Settings())
    w.pump_timer.stop()
    yield w
    w.running = False
    w.close()
    del app


def test_a_failed_start_of_the_look_thread_before_does_not_stop_the_next(win):
    def no_key():
        raise TranslateError("key")
    first = Looper(win.engine, no_key, win.results.put, 0.2)
    first.start()
    first.join(LIMIT)                                # its message is in the queue; now the settings change
    first.stop()
    win.looper = SimpleNamespace(stop=lambda: None, join=lambda t: None)
    win.running = True
    win.engine.starting(Idle())
    win._pump()
    assert win.running and win.looper is not None and win.engine.status == "starting"


def test_the_look_thread_before_does_not_report_the_next_one_as_started(win):
    first = Looper(win.engine, lambda: object(), win.results.put, 0.2, find_game=lambda: None,
                   grabber_factory=lambda: SimpleNamespace(close=lambda: None))
    win.looper = first
    win.engine.starting(Idle())
    first.start()
    said = win.results.get(timeout=LIMIT)            # it has started, but the window has not read that yet
    first.stop()
    first.join(LIMIT)
    win.results.put(said)
    win.looper = SimpleNamespace(stop=lambda: None, join=lambda t: None)
    win.engine.starting(Idle())
    win._pump()
    assert said[0] == "started" and win.engine.status == "starting"


def test_the_look_thread_is_stopped_before_the_engine_starts_anew(win, monkeypatch):
    """The other way round it could still set its worker after the engine was told to start anew."""
    from fogtranslate import app
    order, starting = [], win.engine.starting
    win.looper = SimpleNamespace(stop=lambda: order.append("stop"), join=lambda t: None)
    monkeypatch.setattr(win.engine, "starting", lambda worker: (order.append("starting"), starting(worker)))
    monkeypatch.setattr(app, "Looper", lambda *a, **k: SimpleNamespace(start=lambda: order.append("start"), stop=lambda: None,
                                                                     join=lambda t: None))
    win._start_looper()
    assert order == ["stop", "starting", "start"]


@pytest.mark.parametrize("kind", ["store", "dearer"])
def test_a_warning_of_the_service_before_does_not_stop_the_next(win, kind):
    service = Service()
    old = Worker(service, lambda outcome: win.results.put(("answer", outcome)))
    win.engine.worker = old
    assert old.submit(None)
    win.engine.starting(Idle())
    win.running = True
    finish(service, old, TranslateError(kind))
    win._pump()
    assert win.running and win.engine.error == ""


def test_closing_with_an_open_request_ends(win):
    service = Service()
    win.engine.worker = Worker(service, lambda outcome: win.results.put(("answer", outcome)))
    assert win.engine.worker.submit(None) and service.asked.wait(LIMIT)
    assert win.close()                               # does not wait for the service
    service.go.set()


# ------------------------------------------------------------- 4: the edge of the game window
def test_an_area_never_reaches_past_the_game_window():
    assert geometry.from_relative((0.5, 0.5, 0.5, 0.5), (0, 0, 1919, 1079)) == (960, 540, 959, 539)
    for size in range(600, 3000, 7):
        view = geometry.window_space(size, size)
        for part in range(2, 98):
            rel = (part / 100, part / 100, round(1 - part / 100, 5), round(1 - part / 100, 5))
            x, y, w, h = geometry.from_relative(rel, view)
            assert x + w == size and y + h == size, (size, part)
            assert x == round(rel[0] * size) and y == round(rel[1] * size)      # learnt places count from here
    x, y, w, h = geometry.from_relative((0.98, 0.98, 0.0201, 0.0201), (10, 20, 300, 200))      # stored before
    assert x + w == 310 and y + h == 220
    assert geometry.valid_region((0.5, 0.5, 0.5001, 0.5001))           # what the settings file may hold
    assert geometry.from_relative((0.5, 0.5, 0.5001, 0.5001), (0, 0, 5200, 5200)) == (2600, 2600, 2600, 2600)


def test_a_marked_area_comes_back_as_it_was_marked():
    rng = np.random.default_rng(3)
    for _ in range(3000):
        vw, vh = int(rng.integers(800, 5200)), int(rng.integers(600, 2900))
        w, h = int(rng.integers(vw // 40 + 1, vw)), int(rng.integers(vh // 40 + 1, vh))
        box = int(rng.integers(0, vw - w + 1)), int(rng.integers(0, vh - h + 1)), w, h
        view = geometry.window_space(vw, vh)
        assert geometry.from_relative(geometry.to_relative(box, view), view) == box


# ------------------------------------------------------------- 5: what lies over the area
class Desk:
    """Windows above the game, lowest first; the walk goes 1 → 2 → …"""

    def __init__(self, monkeypatch, windows):
        self.windows, self.gone = dict(enumerate(windows, 2)), set()
        top = len(windows) + 1

        def prev(h, _):
            return None if h in self.gone or h == top else h + 1

        def listed(f, _):
            """What Windows' own list says at one moment, from the top down to the game."""
            for h in [*(self.now or [h for h in range(top, 1, -1) if h not in self.gone]), *([] if self.lost else [1])]:
                if not f(h, 0):
                    break

        def rect(h, ref):
            r = None if h in self.gone else self.windows[h]
            if isinstance(r, Exception):
                raise r
            if r is None:
                return 0
            ref._obj.left, ref._obj.top, ref._obj.right, ref._obj.bottom = r[0], r[1], r[0] + r[2], r[1] + r[3]
            return 1
        monkeypatch.setattr(window, "IS_WIN", True)
        monkeypatch.setattr(window, "still_there", lambda game: True)
        for name, value in (("GW_HWNDPREV", 3), ("GWL_EXSTYLE", -20), ("WS_EX_TRANSPARENT", 0x20), ("WS_EX_LAYERED", 0x80000),
                            ("DWMWA_EXTENDED_FRAME_BOUNDS", 9), ("DWMWA_CLOAKED", 14)):
            monkeypatch.setattr(window, name, value, raising=False)
        monkeypatch.setattr(window, "user32", SimpleNamespace(
            GetWindow=prev, IsWindowVisible=self.visible, IsIconic=lambda h: 0, GetWindowLongW=lambda h, i: 0,
            GetClassNameW=lambda h, buf, n: 0, GetWindowRect=rect, EnumWindows=listed), raising=False)
        monkeypatch.setattr(window, "WNDENUMPROC", lambda f: f, raising=False)
        monkeypatch.setattr(window, "dwmapi", SimpleNamespace(DwmGetWindowAttribute=lambda *a: 1), raising=False)
        self.closes_when_looked_at = None
        self.now, self.lost = [], False              # the list of now when it is another one; the game is not in it

    def visible(self, h):
        if h == self.closes_when_looked_at:
            self.gone.add(h)
        return h not in self.gone

    def free(self):
        return window.region_free(SimpleNamespace(hwnd=1), (0, 0, 10, 10))


AWAY, OVER = (500, 500, 50, 50), (0, 0, 50, 50)


def test_the_desk_of_these_tests_tells_free_from_covered(monkeypatch):
    assert Desk(monkeypatch, [AWAY, AWAY]).free() and not Desk(monkeypatch, [AWAY, OVER]).free()


@pytest.mark.parametrize("unknown", [None, OSError("x")], ids=["no position", "error"])
def test_a_window_whose_place_is_unknown_counts_as_over_the_area(monkeypatch, unknown):
    assert not Desk(monkeypatch, [AWAY, unknown, AWAY]).free()


def test_a_window_that_closes_during_the_check_costs_one_look_at_most(monkeypatch):
    desk = Desk(monkeypatch, [AWAY, AWAY, OVER])
    desk.closes_when_looked_at = 2                   # the walk breaks off here, the one over the area never comes
    assert not desk.free()
    after = Desk(monkeypatch, [AWAY, AWAY])          # the next look: the closed one is not in the list any more
    assert after.free()


def test_a_window_that_comes_to_the_front_during_the_check_is_seen(monkeypatch):
    """The walk was past its new place already, and it is gone from the old one."""
    desk = Desk(monkeypatch, [AWAY, AWAY])
    desk.windows[9] = OVER
    assert desk.free()
    desk.now = [3, 9, 2]
    assert not desk.free()
    desk.windows[9] = AWAY
    assert desk.free()
    desk.windows[9] = None                           # it closes: nobody knows where it was
    assert not desk.free()


def test_a_game_that_is_not_in_the_list_of_windows_counts_as_covered(monkeypatch):
    desk = Desk(monkeypatch, [AWAY])
    desk.lost = True
    assert not desk.free()


@pytest.mark.skipif(not window.IS_WIN, reason="Windows only")
def test_the_real_list_of_windows_has_an_end():
    """Real Windows, own window never shown: the walk from it reaches the top and does not count as broken off."""
    import ctypes
    from ctypes import wintypes as w
    make = ctypes.WINFUNCTYPE(w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)(("CreateWindowExW", window.user32))
    close = ctypes.WINFUNCTYPE(w.BOOL, w.HWND)(("DestroyWindow", window.user32))
    h = make(0, "STATIC", "", 0x80000000, 0, 0, 50, 50, None, None, None, None)
    try:
        assert any(window.windows_above(h) is not None for _ in range(20))     # another window may close just then
    finally:
        close(h)
    assert window.windows_above(h) is None           # closed: nothing is known about what lies above


class Shown:
    """A desk with nothing but the game; ``cloaked`` = Windows keeps it "visible" but does not draw it."""

    def __init__(self, monkeypatch):
        self.cloaked, self.looked, self.answers = 0, [], True

        def attribute(h, which, ref, size):
            if which != 14 or not self.answers:
                return 1
            ref._obj.value = self.cloaked
            return 0

        def client(h, ref):
            ref._obj.left, ref._obj.top, ref._obj.right, ref._obj.bottom = 0, 0, 3440, 1440
            return 1

        def says(text):
            return lambda h, buf, n: setattr(buf, "value", text)
        monkeypatch.setattr(window, "IS_WIN", True)
        monkeypatch.setattr(window, "GW_HWNDPREV", 3, raising=False)
        monkeypatch.setattr(window, "DWMWA_CLOAKED", 14, raising=False)
        monkeypatch.setattr(window, "WS_EX_TRANSPARENT", 0x20, raising=False)
        monkeypatch.setattr(window, "WS_EX_LAYERED", 0x80000, raising=False)
        monkeypatch.setattr(window, "WNDENUMPROC", lambda f: f, raising=False)
        monkeypatch.setattr(window, "dwmapi", SimpleNamespace(DwmGetWindowAttribute=attribute), raising=False)
        monkeypatch.setattr(window, "user32", SimpleNamespace(
            GetWindow=lambda h, rel: None, IsIconic=lambda h: 0, IsWindowVisible=lambda h: 1, GetClientRect=client,
            GetClassNameW=says("UnrealWindow"), GetWindowTextW=says("DeadByDaylight  "), ClientToScreen=lambda h, ref: 1,
            GetWindowRect=lambda h, ref: 1, EnumWindows=lambda f, _: f(1, 0)), raising=False)
        self.game = window.GameWindow(1, (0, 0, 3440, 1440))

    def look(self, p, in_front, n=3, meanwhile=None):
        def grab(box):
            self.looked.append(box)
            if meanwhile is not None:
                self.cloaked = meanwhile
            return chat(3)
        for _ in range(n):
            p.e.look(self.game, in_front, grab, window.region_free)
            p.t += 1


@pytest.mark.parametrize("in_front", [True, False], ids=["in front", "behind"])
@pytest.mark.parametrize("cloaked", [1, 2, 4], ids=["by itself", "by the desktop", "by its owner"])
def test_the_game_is_read_only_where_it_is_shown(monkeypatch, cloaked, in_front):
    p, desk = Play(), Shown(monkeypatch)
    p.e.settings["read_background"] = True
    desk.cloaked = cloaked
    desk.look(p, in_front)
    assert desk.looked == [] and p.worker.sent == [] and p.e.status == "covered"
    desk.cloaked = 0                                 # shown again: goes on by itself, as before
    desk.look(p, in_front)
    assert len(desk.looked) == 3 and len(p.worker.sent) == 1 and p.e.status in ("watching", "asking")


@pytest.mark.parametrize("in_front", [True, False], ids=["in front", "behind"])
def test_the_game_is_not_read_while_windows_does_not_say_it_is_shown(monkeypatch, in_front):
    p, desk = Play(), Shown(monkeypatch)
    p.e.settings["read_background"] = True
    desk.answers = False
    desk.look(p, in_front)
    assert desk.looked == [] and p.worker.sent == [] and p.e.status == "covered"
    desk.answers = True                              # Windows answers again: goes on by itself
    desk.look(p, in_front)
    assert len(desk.looked) == 3 and len(p.worker.sent) == 1


def test_a_picture_is_dropped_when_the_game_is_hidden_meanwhile(monkeypatch):
    p, desk = Play(), Shown(monkeypatch)
    desk.look(p, True, n=1)
    desk.look(p, True, n=1, meanwhile=2)             # calm since the look before: this one would go out
    assert len(desk.looked) == 2 and p.worker.sent == [] and p.e.status == "covered"


def test_a_picture_is_dropped_when_windows_stops_answering_meanwhile(monkeypatch):
    p, desk = Play(), Shown(monkeypatch)
    desk.look(p, True, n=1)

    def grab(box):
        desk.answers = False
        return chat(3)
    p.e.look(desk.game, True, grab, window.region_free)
    assert p.worker.sent == [] and p.e.status == "covered"


def test_a_hidden_game_still_counts_as_running(monkeypatch):
    desk = Shown(monkeypatch)
    desk.cloaked = 2
    assert FIND_GAME() == desk.game           # an update must not take it for closed


def test_the_window_checks_load_and_run_on_every_system(monkeypatch):
    import importlib.util
    monkeypatch.setattr(sys, "platform", "linux")
    spec = importlib.util.spec_from_file_location("fogtranslate_window_elsewhere", window.__file__)
    elsewhere = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, elsewhere)
    spec.loader.exec_module(elsewhere)
    assert not elsewhere.IS_WIN and not hasattr(elsewhere, "user32") and elsewhere.find_game() is None
    monkeypatch.setattr(sys.modules[__name__], "window", elsewhere)
    assert Desk(monkeypatch, [AWAY, AWAY]).free() and not Desk(monkeypatch, [AWAY, OVER]).free()


@pytest.mark.skipif(not window.IS_WIN, reason="Windows only")
def test_real_windows_says_when_a_window_is_not_drawn():
    """Own window, never shown: hidden by the window manager and back."""
    import ctypes
    from ctypes import wintypes as w
    make = ctypes.WINFUNCTYPE(w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)(("CreateWindowExW", window.user32))
    close = ctypes.WINFUNCTYPE(w.BOOL, w.HWND)(("DestroyWindow", window.user32))
    cloak = ctypes.WINFUNCTYPE(ctypes.c_long, w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD)(("DwmSetWindowAttribute", window.dwmapi))
    h = make(0, "STATIC", "", 0x80000000, 0, 0, 50, 50, None, None, None, None)
    try:
        for on in (0, 1, 0):
            value = ctypes.c_int(on)
            assert cloak(h, 13, ctypes.byref(value), 4) == 0 and window._cloaked(h) is bool(on)
    finally:
        close(h)


# ------------------------------------------------------------- 6: only the height changes
def test_a_change_of_height_alone_drops_what_waits():
    p = Play()
    p.e._not_before = 100.0
    see(p, chat(3), step=0.5)
    assert p.e._pending is not None
    p.t = 200.0
    lower = SimpleNamespace(client=(0, 0, 3440, 1200), minimized=False)
    for _ in range(3):
        p.e.look(lower, True, lambda box: scene(h=339).astype(np.uint8), FREE)
        p.t += 10
    assert p.worker.sent == []
    for _ in range(3):
        p.e.look(lower, True, lambda box: chat(3)[-339:], FREE)
        p.t += 10
    assert len(p.worker.sent) == 1                   # the chat in the new size goes out


def test_a_strip_with_only_the_new_lines_is_no_change_of_size():
    p = Play()
    assert p.look(no_line(3), 3, reads=True) == 1
    p.e._not_before = p.t + 100
    see(p, no_line(4), step=0.5)
    strip = p.e._pending
    assert strip is not None and strip.shape[0] < 407          # cut on purpose
    p.t += 200
    see(p, scene().astype(np.uint8), 1)
    assert len(p.worker.sent) == 2


# ------------------------------------------------------------- another service, chosen while the look thread runs
class Noted(Idle):
    """A worker that takes every picture."""

    def __init__(self):
        self.sent = []

    def submit(self, img):
        self.sent.append(img)
        return True


@pytest.fixture
def looking(win, monkeypatch):
    """The window with a look thread's worker of Gemini; ``due()`` is one look with a picture that is due."""
    from fogtranslate import app
    p, old = Play(), Noted()
    for key in ("region", "daily_cap"):
        win.settings.values[key] = p.s[key]
    win.settings.values["service"] = "gemini"
    for service in ("gemini", "claude"):
        win.settings.set_accepted(service, True)
    win._setup_done()
    e, t = win.engine, [1000.0]
    monkeypatch.setattr(e, "clock", lambda: t[0])
    e.starting(old)
    e.status = "watching"
    win.running, win.looper = True, SimpleNamespace(stop=lambda: None, join=lambda t: None)
    monkeypatch.setattr(app, "Looper", lambda *a, **k: SimpleNamespace(start=lambda: None, stop=lambda: None, join=lambda t: None))
    n = [0]

    def due(after=100.0):
        n[0] += 1
        for _ in range(3):
            e.look(GAME, True, lambda box: chat(1 + n[0] % 6, seed=n[0]), FREE)
            t[0] += after / 3
        return len(old.sent)
    assert due() == 1
    e.answer(message())
    return SimpleNamespace(win=win, e=e, old=old, due=due)


@pytest.mark.parametrize("to", ["claude", "openai", "ollama"])          # confirmed, not confirmed, on this PC
def test_nothing_goes_to_the_service_before_once_another_is_chosen(looking, monkeypatch, to):
    """The look thread gets its turn at every step of the change."""
    win, looks = looking.win, []
    for name in ("_service_ui", "_confirmed_now", "_start_worker", "_stop_looper"):
        def step(*a, _real=getattr(win, name), **k):
            looks.append(looking.due())
            return _real(*a, **k)
        monkeypatch.setattr(win, name, step)
    save = win.settings.save
    monkeypatch.setattr(win.settings, "save", lambda: (looks.append(looking.due()), save())[1])
    win.service.setCurrentIndex(win.service.findData(to))
    looks.append(looking.due())
    assert win.settings["service"] == to and len(looks) >= 5 and set(looks) == {1}


def test_the_gap_is_the_one_of_the_service_that_is_asked(looking):
    win, e = looking.win, looking.e
    assert looking.due(after=0.3) == 2               # Gemini was just asked
    e.answer(message())
    win.settings["service"] = "ollama"               # … as the window writes it, before anything else
    assert looking.due(after=3.0) == 2               # 3 s are enough for Ollama, not for Gemini
    win.settings["service"] = "gemini"
    assert looking.due(after=0.3) == 2 and looking.due(after=9.0) == 3


def test_a_service_chosen_in_the_assistant_is_the_one_that_is_asked(looking):
    win = looking.win
    win.settings["service"] = "claude"               # the assistant is open, the window was started beside it
    assert looking.due() == 1
    win._setup_done()
    new = Noted()
    assert win.running and win.engine.worker is not looking.old
    win.engine.worker = new
    assert looking.due() == 1 and len(new.sent) == 1
    win.settings["service"] = "openai"               # not confirmed
    win._setup_done()
    assert not win.running and win.engine.status == "unconfirmed"


@pytest.mark.parametrize("service", ["claude", "gemini", "openai", "ollama"])
@pytest.mark.parametrize("while_", ["the list of models", "the first try"])
def test_a_request_under_way_sends_no_picture_once_another_service_is_chosen(monkeypatch, service, while_):
    from fogtranslate import http, ollama, services
    from fogtranslate.config import Settings
    s, posts = Settings(), []
    s["service"] = service
    s.set_accepted(service, True)
    if service != "ollama":
        s.set_api_key(service, "made-up")
    module = services.MODULES[service]

    def leave():
        s["service"] = "claude" if service != "claude" else "gemini"

    def models(*a, **k):
        if while_ == "the list of models":
            leave()
        if service == "ollama":
            return [{"id": ollama.SUGGESTED[0], "label": ""}]
        raise TranslateError("net")               # the known names are used then

    def post(*a, **k):
        if a[1].endswith("/api/tags"):
            return 200, {"models": [{"name": ollama.SUGGESTED[0]}]}
        posts.append(a)
        leave()
        raise http.NetError("TimeoutError")            # Gemini: another model would step in
    monkeypatch.setattr(module, "available", models)
    monkeypatch.setattr(*((module.http, "request") if service == "ollama" else (module, "POST")), post)
    monkeypatch.setattr("time.sleep", lambda t: None)
    built = services.make(s)
    with pytest.raises(TranslateError) as e:
        built.request(np.zeros((40, 80, 3), np.uint8))
    assert len(posts) == (0 if while_ == "the list of models" else 1)
    assert e.value.kind == ("server" if service == "ollama" and posts else "changed")      # (Ollama never tries twice)


@pytest.mark.parametrize("to", ["claude", "openai"])                    # confirmed, not confirmed
@pytest.mark.parametrize("built_again", [True, False], ids=["another language", "same language"])
def test_the_service_of_the_assistant_starts_once_also_when_the_window_was_built_again(looking, monkeypatch, to, built_again):
    win, starts, real = looking.win, [], looking.win._start_looper
    monkeypatch.setattr(win, "_start_looper", lambda: (starts.append(1), real()))
    win.settings["service"] = to
    if built_again:
        win.rebuild()                                # the assistant does this when the language changes
        assert win.service.currentData() == to and starts == []
    win._setup_done()
    if to == "openai":
        assert starts == [] and not win.running and win.engine.status == "unconfirmed"
        return
    assert starts == [1] and win.running and win.engine.worker is not looking.old
    new = win.engine.worker = Noted()
    assert looking.due() == 1 and len(new.sent) == 1


def test_the_assistant_starts_nothing_anew_when_the_service_stayed(looking, monkeypatch):
    win = looking.win
    monkeypatch.setattr(win, "_start_looper", lambda: pytest.fail("started again"))
    win.rebuild()
    win._setup_done()
    assert win.running and win.engine.worker is looking.old and looking.due() == 2
