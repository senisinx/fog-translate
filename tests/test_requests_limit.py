"""FTR-0024: what waits stays, and translation and tests share one daily limit. Nothing is sent, the services are dummies."""
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6.QtWidgets")

from fogtranslate import engine as en, services  # noqa: E402
from fogtranslate.config import Settings  # noqa: E402
from fogtranslate.translate import Result, TranslateError  # noqa: E402
import test_own_click as oc  # noqa: E402
import test_requests_costs_window as rw  # noqa: E402
import test_switching  # noqa: E402
from test_field import FREE, RESULT, Play, chat  # noqa: E402
from test_requests_costs import answers, blank, end, full, held  # noqa: E402
from test_waiting import shown_in  # noqa: E402
from test_window import _pick  # noqa: E402

win, net, tests = test_switching.win, oc.net, rw.tests
_a_cipher = oc._a_cipher
CLIENT = (0, 0, 3440, 1440)


def window(hwnd=1, minimized=False):
    return SimpleNamespace(hwnd=hwnd, client=CLIENT, minimized=minimized)


def away(p, how, img=None, looks=3):
    """The game is not to be seen for a moment."""
    for _ in range(looks):
        if how == "covered":
            p.e.look(p.game, True, lambda b: img, lambda *a: False)
        elif how == "background":
            p.e.look(p.game, False, lambda b: img, FREE)
        else:
            p.e.look(window(minimized=True) if how == "minimised" else None, True, None)
        p.t += 0.5


# ------------------------------------------------------------- the game is minimised, or gone
@pytest.mark.parametrize("how", ["minimised", "no window", "covered"])
def test_the_same_chat_costs_nothing_when_the_game_comes_back(how):
    p = Play(game=window())
    assert p.look(chat(3), 4, reads=True) == 1
    for _ in range(5):
        away(p, how, chat(3))
        assert p.look(chat(3), 8, reads=True) == 0
    assert p.look(chat(4), 8, reads=True) == 1                 # a new line is seen as ever


@pytest.mark.parametrize("how", ["minimised", "no window", "covered"])
def test_what_waits_goes_out_when_the_game_comes_back(how):
    p = Play(game=window())
    p.e._not_before = 60.0
    p.look(full(0), 4)
    away(p, how, full(0))
    p.look(full(40), 4)
    p.t = 61.0
    assert p.look(full(40), 2) == 1
    assert shown_in(p.worker.sent[0], full(0), (4, 22)) and shown_in(p.worker.sent[0], full(40), (4, 22))


def test_what_waits_belongs_to_the_game_it_was_read_in():
    """Started again, the game has another window: the chat before is over, the new one is read from the beginning."""
    p = Play(game=window())
    p.e._not_before = 60.0
    p.look(full(0), 4)
    p.look(full(40), 4)
    assert p.e._pending is not None and p.e._backlog
    away(p, "no window")
    p.game = window(hwnd=2)
    p.t = 61.0
    assert p.look(blank(), 6) == 0 and p.e._pending is None and p.e._backlog == []
    assert p.look(full(40), 4) == 1 and not shown_in(p.worker.sent[0], full(0), (4, 22))


# ------------------------------------------------------------- every line is in a picture
@pytest.mark.parametrize("jump", [6, 40])
def test_every_line_goes_out_when_a_picture_waits_already(jump):
    p = Play()
    p.e._not_before = 60.0
    seen = (0, jump, jump + 1, jump + 2)
    for first in seen:
        p.look(full(first), 4)
    p.t = 61.0
    assert p.look(full(seen[-1]), 2) == 1
    for line in {first + k for first in seen for k in range(12)}:
        assert any(shown_in(p.worker.sent[0], full(first), (4 + 31 * (line - first), 22 + 31 * (line - first)))
                   for first in seen if 0 <= line - first < 12), line


def low(first, rows=8):
    """The same chat, but the area reaches further down than its lines."""
    img = full(first).copy()
    img[4 + 31 * rows:] = img[0:1]
    return img


@pytest.mark.parametrize("seen", [(0, 5, 9), (0, 5, 8), (0, 6, 9), (0, 5, 6, 9), (0, 3, 5, 8, 9, 12), (0, 1, 2, 3, 7, 8, 11)])
def test_every_line_goes_out_when_there_is_room_below_the_chat(seen):
    p = Play()
    p.e._not_before = 60.0
    for first in seen:
        p.look(low(first), 4)
    p.t = 61.0
    assert p.look(low(seen[-1]), 2) == 1
    for line in {first + k for first in seen for k in range(8)}:
        assert any(shown_in(p.worker.sent[0], low(first), (4 + 31 * (line - first), 22 + 31 * (line - first)))
                   for first in seen if 0 <= line - first < 8), line


def meanwhile(p, img, times=4):
    """Looks while the request before is still open."""
    for _ in range(times):
        p.e.look(p.game, True, lambda box: img, FREE)
        p.t += 0.5


def waiting(p):
    return p.worker.sent + p.e._backlog + [x for x in (p.e._pending,) if x is not None]


@pytest.mark.parametrize("seen,rows", [((0, 4, 8), 7), ((0, 3, 7), 6), ((0, 4, 8, 12), 7)])
def test_a_line_never_sent_stays_although_the_ones_above_wait_for_their_second_look(seen, rows):
    p = held(())
    assert p.look(low(0, rows), 4) == 1
    meanwhile(p, low(seen[1], rows))
    end(p, Result([], 0.0))                                     # no message in it
    for first in seen[2:]:
        meanwhile(p, low(first, rows))
    for line in range(seen[-1] + rows):
        assert any(shown_in(x, low(first, rows), (4 + 31 * (line - first), 22 + 31 * (line - first)))
                   for x in waiting(p) for first in seen if 0 <= line - first < rows), line


def test_the_border_holds_for_a_picture_that_moved_on_while_it_waited():
    p = held(())
    assert p.look(low(0, 7), 4) == 1
    meanwhile(p, low(2, 7))
    meanwhile(p, low(4, 7))
    end(p, Result([], 0.0))
    meanwhile(p, low(6, 7))                                     # the first line never sent (7) is still there
    assert not p.e._backlog and p.e._pending is not None


@pytest.mark.parametrize("outcome", [Result([], 0.0), TranslateError("net")], ids=["empty", "did not arrive"])
def test_one_look_at_another_picture_keeps_none_more_after_an_answer_without_lines(outcome):
    p = Play([RESULT])
    p.answer = lambda reads: None
    p.look(chat(1), 3)
    meanwhile(p, chat(2), 12)
    meanwhile(p, chat(3), 12)
    end(p, outcome)
    p.look(chat(2), 1)
    assert not p.e._backlog


@pytest.mark.parametrize("seen", [(0, 1, 2), (0, 1, 2, 3), (0, 2, 3, 4)])
def test_lines_the_service_saw_keep_no_picture_more_for_their_second_look(seen):
    p = held(())
    assert p.look(low(0), 4) == 1
    end(p, Result([], 0.0))
    for first in seen[1:]:                                      # only lines of the first request leave
        assert p.look(low(first), 3) == 0
    assert not p.e._backlog and p.e._pending is not None


@pytest.mark.parametrize("seen", [(0, 1, 2), (0, 1, 2, 3), (0, 2, 3, 5)])
def test_after_a_request_that_did_not_arrive_every_line_still_there_stays(seen):
    p = held(())
    assert p.look(low(0), 4) == 1
    meanwhile(p, low(seen[1]))
    end(p, TranslateError("net"))
    for first in seen[2:]:
        meanwhile(p, low(first))
    p.t = p.e._not_before + 1
    assert p.look(low(seen[-1]), 2) == 1
    for line in range(seen[1], seen[-1] + 8):
        assert any(shown_in(p.worker.sent[1], low(first), (4 + 31 * (line - first), 22 + 31 * (line - first)))
                   for first in seen[1:] if 0 <= line - first < 8), line


def test_lines_that_overlap_keep_no_picture_more():
    p = Play()
    p.e._not_before = 60.0
    for first in range(4):
        p.look(full(first), 4)
    assert len(p.e._backlog) == 1


# ------------------------------------------------------------- the switches of the window
@pytest.fixture
def running(win, monkeypatch):
    """The window while it translates; ``starts`` = how often it began anew."""
    starts = []

    def started():
        starts.append(win.settings["service"])
        win._asked = win._asks()
    monkeypatch.setattr(win, "_start_looper", started)
    _pick(win, "ollama")
    win.running = True
    win._start_worker()
    starts.clear()
    return SimpleNamespace(win=win, starts=starts)


@pytest.mark.parametrize("name,setting", [("show_all", "show_all"), ("background", "read_background"),
                                          ("to_tray", "close_to_tray"), ("hide_caps", "hide_in_captures")])
def test_what_only_the_window_shows_starts_nothing_anew(running, name, setting):
    box = getattr(running.win, name)
    before = running.win.settings[setting]
    box.setChecked(not box.isChecked())
    assert running.starts == [] and running.win.settings[setting] != before and Settings()[setting] != before


def test_another_model_or_language_starts_anew_once(running):
    win = running.win
    win.model.setCurrentIndex(win.model.findData("gemma3:4b"))
    win._settings_changed()
    win._settings_changed()                                     # the same once more
    assert running.starts == ["ollama"]
    win.target.setCurrentIndex(win.target.findData("fr"))
    assert running.starts == ["ollama"] * 2


def test_without_its_confirmation_it_stops(running):
    win = running.win
    win.settings.set_api_key("claude", "made-up")
    win.settings.set_accepted("claude", True)
    _pick(win, "claude")
    assert win.running and running.starts == ["claude"]
    win.accept.setChecked(False)
    assert not win.running and win.engine.status == "unconfirmed" and running.starts == ["claude"]


def test_the_real_start_knows_what_it_was_made_of(win, monkeypatch):
    from fogtranslate import app
    monkeypatch.setattr(app, "Looper", lambda *a, **k: SimpleNamespace(start=lambda: None, stop=lambda: None,
                                                                          join=lambda wait: None))
    _pick(win, "ollama")
    win._start_looper()
    assert win._asked == win._asks() == ("ollama", "auto", win.settings["target"], False, True, 0)


def test_reading_behind_another_window_ends_at_once():
    """No new start is needed for it: every look asks the setting. What was read while it was on may still go out."""
    p = Play(game=window())
    p.e._not_before = 60.0
    grabbed = []

    def look(front):
        p.e.look(p.game, front, lambda b: grabbed.append(1) or full(0), FREE)
        p.t += 0.5
    for _ in range(4):
        look(False)
    assert len(grabbed) == 4 and p.e._pending is not None
    p.s["read_background"] = False
    p.t = 61.0
    for _ in range(4):
        look(False)
    assert len(grabbed) == 4 and p.worker.sent == [] and p.e.status == "background"
    look(True)
    assert len(p.worker.sent) == 1
    p.s["read_background"] = True
    look(False)
    assert len(grabbed) == 6


# ------------------------------------------------------------- a reached limit of the service
@pytest.mark.parametrize("kind", ["quota", "credit"])
def test_a_limit_that_is_told_late_holds_when_that_service_is_chosen_again(kind):
    p = held()
    p.s["service"] = "openai"
    p.e.starting(p.worker)
    assert p.look(chat(2), 3) == 1
    old, other = p.worker, SimpleNamespace(busy=False, submit=lambda img: True)
    p.s["service"] = "ollama"
    p.e.starting(other)
    late = TranslateError(kind)
    late.worker = old
    p.e.answer(late)
    assert p.e._not_before < p.t and p.e.error == ""           # nothing of it for the one chosen now
    p.t += 20
    p.s["service"] = "openai"
    p.e.starting(SimpleNamespace(busy=False, submit=lambda img: True))
    assert p.e._not_before - p.t == pytest.approx(en.QUOTA_WAIT_S - 20)


# ------------------------------------------------------------- the daily limit
@pytest.mark.parametrize("how", ["open", "covered", "minimised"])
def test_a_raised_limit_reads_what_it_held_back(how):
    p = answers("empty", daily_cap=1)
    p.game = window()
    p.look(chat(2), 6, True)
    p.t += 60
    assert p.look(chat(4), 6, True) == 0 and p.e.status == "cap"
    if how != "open":
        away(p, how, chat(4))
        assert p.e.status != "cap"
    p.s["daily_cap"] = 50
    p.e.cap_raised()
    assert p.look(chat(4), 6, reads=True) == 1
    assert p.look(chat(4), 60, reads=True) == 0


def test_a_limit_raised_before_it_was_reached_reads_nothing_again():
    p = Play()
    assert p.look(chat(3), 6, reads=True) == 1
    p.e.cap_raised()
    assert p.look(chat(3), 60, reads=True) == 0


def test_a_raised_limit_keeps_what_only_waits_for_a_test():
    p = held((), daily_cap=1)
    p.e.take_place("claude")                                    # a test: whether it counts is not known yet
    p.look(full(0), 4)
    p.look(full(40), 4)
    assert p.e.status == "cap" and p.e._backlog and p.worker.sent == []
    p.s["daily_cap"] = 50
    p.e.cap_raised()
    assert p.look(full(40), 4) == 1
    assert shown_in(p.worker.sent[0], full(0), (4, 22)) and shown_in(p.worker.sent[0], full(40), (4, 22))
    assert p.worker.sent[0].shape[0] < 2.5 * full(0).shape[0]   # each of the two once


def shared(win, p):
    """The engine of the window reads made-up pictures."""
    e = win.engine
    e.worker, e.clock = p.worker, lambda: p.t
    win.settings["region"], win.settings["chat_field"] = p.s["region"], p.s["chat_field"]
    p.e, p.s = e, win.settings
    e.starting(p.worker)
    return p


@pytest.mark.parametrize("where", ["window", "assistant"])
@pytest.mark.parametrize("free", [False, True], ids=["counted", "cost nothing"])
def test_a_test_takes_the_last_place_of_the_day(win, tests, where, free):
    _pick(win, "ollama")
    p = shared(win, held())
    win.settings["daily_cap"] = 1
    if where == "window":
        win.test_service()
    else:
        win.wizard = rw.assistant(win.settings, engine=win.engine)
        win.wizard.test()
    assert tests.began.wait(rw.LIMIT)
    assert tests.asked == ["ollama"] and win.engine.open_requests() == 1
    assert p.look(chat(2), 6) == 0 and win.engine.status == "cap"
    if free:
        tests.outcome = TranslateError("net")
    tests.ended()
    (win if where == "window" else win.wizard)._pump()
    assert win.engine.open_requests() == 0 and rw.today(win.settings) == (0 if free else 1)
    assert p.look(chat(2), 6) == (1 if free else 0)            # it had only waited


def test_no_test_goes_out_beside_the_last_translation(win, tests):
    _pick(win, "ollama")
    p = shared(win, held())
    win.settings["daily_cap"] = 1
    assert p.look(chat(2), 4) == 1
    win.test_service()
    wiz = win.wizard = rw.assistant(win.settings, engine=win.engine)
    wiz.test()
    assert tests.asked == [] and "limit" in wiz.result.text() and "limit" in win.status.text()


def test_the_window_knows_of_a_test_in_the_assistant(win, tests):
    win.settings["daily_cap"] = 1
    win.open_setup()
    wiz = win.wizard
    wiz.radios["ollama"].setChecked(True)
    wiz.next()
    wiz.test()
    assert tests.began.wait(rw.LIMIT)
    win.test_service()
    assert tests.asked == ["ollama"] and "limit" in win.status.text()
    wiz.skip()
    win.test_service()                                          # closed, and still under way: its place is not free yet
    assert tests.asked == ["ollama"] and win.engine.open_requests() == 1
    tests.ended()
    win._pump()
    assert rw.today() == 1 and win.engine.open_requests() == 0


def test_closing_gives_every_place_back(win, tests):
    _pick(win, "ollama")
    win.test_service()
    assert win.engine.open_requests() == 1 and win._count_the_rest()
    assert win.engine.open_requests() == 0 and rw.today() == 1
    tests.ended()
    win._pump()
    assert win.engine.open_requests() == 0 and rw.today() == 1


# ------------------------------------------------------------- the distance between requests to Gemini
@pytest.mark.parametrize("service,waits", [("gemini", True), ("openai", False)])
def test_a_translation_keeps_its_distance_from_a_test(service, waits):
    p = held()
    p.s["service"] = service
    p.e.starting(p.worker)
    place = p.e.take_place(service)
    assert p.look(chat(2), 6) == (0 if waits else 1)
    if not waits:
        return
    done = Result([], 0.0)
    done.sent_at = p.t - 1.0                                    # its last picture went out a second ago
    p.e.give_back(place, done)
    first = done.sent_at + en.SERVICE_GAP_S[service]
    while not p.worker.sent and p.t < first + 5:
        p.look(chat(2), 1)
    assert first <= p.t - 0.5 <= first + 1


def test_a_test_of_another_service_holds_nothing_up():
    p = held()
    p.s["service"] = "gemini"
    p.e.starting(p.worker)
    p.e.take_place("claude")
    assert p.look(chat(2), 4) == 1


def test_a_test_says_when_it_went_out(net):
    s = oc.ready(Settings(), "gemini")
    before = time.monotonic()
    outcome = services.test_request(s, None, "gemini")
    assert any(a[0] == "POST" for a in net.asked) and before <= outcome.sent_at <= time.monotonic()
    assert services.test_request(oc.ready(Settings(), "claude"), None, "claude").sent_at == -1e9
