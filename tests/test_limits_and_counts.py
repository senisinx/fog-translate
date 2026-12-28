"""FTR-0024, second part: a limit or a silent service holds for whoever asks next, two senders keep their distance, and what
was sent is counted. Every service here is a dummy."""
import base64
import io
import json
import threading
import urllib.error
from datetime import datetime

import numpy as np
import pytest

from fogtranslate import engine as en, gemini, http, services
from fogtranslate.config import Settings
from fogtranslate.translate import Result, TranslateError, Worker, png_bytes
import test_own_click as oc
import test_unanswered
from test_field import FakeWorker, Play
from test_requests_costs import end, full, held, write
from test_requests_limit import meanwhile
from test_unanswered import PICTURE, today
from test_waiting import message, shown_in

line = test_unanswered.line                      # ``--test`` with a dummy service
_a_cipher = oc._a_cipher                         # keys are stored on every system
LIMIT = 10
MONTH, DAY = "%Y-%m", "%Y-%m-%d"


def error(kind, unanswered=False, worker=None):
    e = TranslateError(kind)
    e.unanswered = unanswered
    if worker is not None:
        e.worker = worker
    return e


SILENT = ("net", True)
PAUSES = [("quota", False, en.QUOTA_WAIT_S), ("credit", False, en.QUOTA_WAIT_S), (*SILENT, en.ERROR_WAIT_S)]


def again(p, *chosen):
    """Started anew, with each of ``chosen`` as the service."""
    for service in chosen:
        p.s["service"] = service
        p.worker = FakeWorker()
        p.e.starting(p.worker)
        p.e.started()


def waits(p, seconds, img=None):
    """Nothing goes out for ``seconds``, and then it does."""
    p.answer = lambda reads: None
    until = p.t + seconds
    n = 0
    while p.t < until - 1:
        n += p.look(full(20) if img is None else img, 2)
    assert n == 0
    p.t = until + 0.5
    assert p.look(full(20) if img is None else img, 4) == 1


# ------------------------------------------------------------- the pause belongs to the service
@pytest.mark.parametrize("kind,silent,wait", PAUSES)
@pytest.mark.parametrize("way", [("claude",), ("openai", "claude"), ("openai", "gemini", "claude")],
                         ids=["other settings", "there and back", "over two others"])
def test_a_late_answer_holds_for_its_service_when_it_is_the_chosen_one(way, kind, silent, wait):
    p = held(())
    first = p.worker
    assert p.look(full(0), 4) == 1
    again(p, *way)
    p.e.answer(error(kind, silent, first))
    waits(p, wait)


@pytest.mark.parametrize("kind,silent,wait", PAUSES)
def test_a_test_without_success_makes_the_translation_wait(kind, silent, wait):
    p = Play()
    p.e.give_back(p.e.take_place("claude"), error(kind, silent))
    waits(p, wait)


@pytest.mark.parametrize("outcome", [Result([], 0.0), error("net"), error("key"), error("answer"), None])
def test_any_other_end_of_a_test_makes_nothing_wait(outcome):
    p = Play()
    p.answer = lambda reads: None
    p.e.give_back(p.e.take_place("claude"), outcome)
    assert p.look(full(0), 4) == 1


def test_the_limit_of_another_service_waits_for_it():
    p = Play()
    p.answer = lambda reads: None
    p.e.give_back(p.e.take_place("openai"), error("quota"))
    assert p.look(full(0), 4) == 1                              # not the one that translates
    again(p, "openai")
    waits(p, en.QUOTA_WAIT_S - 2)


def test_the_next_test_is_allowed_during_the_pause():
    p = Play()
    p.e.give_back(p.e.take_place("claude"), error("quota"))
    assert p.e.take_place("claude") is not None


@pytest.mark.parametrize("first,second", [("quota", "net"), ("net", "quota")])
def test_the_longer_of_two_pauses_counts(first, second):
    p = Play()
    for kind in (first, second):
        p.e.give_back(p.e.take_place("claude"), error(kind, kind == "net"))
    waits(p, en.QUOTA_WAIT_S)


def test_an_error_of_the_translation_does_not_shorten_the_pause_of_a_late_limit():
    p = held(())
    first = p.worker
    assert p.look(full(0), 4) == 1
    again(p, "claude")
    assert p.look(full(20), 4) == 1
    p.e.answer(error("quota", worker=first))
    end(p, error("net"))
    waits(p, en.QUOTA_WAIT_S)


@pytest.mark.parametrize("n", [1, 3])
def test_a_silent_test_leaves_the_pause_after_empty_answers_as_it_is(n):
    p = held(())
    assert p.look(full(0), 4) == 1
    p.e._empty = n
    end(p, Result([], 0.0))
    until = p.e._not_before
    p.e.give_back(p.e.take_place("claude"), error(*SILENT))
    assert p.e._not_before == until and p.e._empty_at is not None


def test_a_limit_also_holds_for_the_second_look():
    """The second look at what an answer had nothing to say about does not wait for the end of that pause; a limit it does."""
    p = held(())
    assert p.look(full(0), 4) == 1
    end(p, Result([], 0.0))
    p.e.give_back(p.e.take_place("claude"), error("quota"))
    assert p.e._can_send(p.t + 30, hurry=True) is False and p.e._can_send(p.t + 61, hurry=True)


def test_the_pause_stays_with_its_service_when_another_is_chosen():
    p = Play()
    p.answer = lambda reads: None
    p.e.give_back(p.e.take_place("claude"), error("quota"))
    again(p, "openai")
    assert p.look(full(0), 4) == 1
    p.worker.busy = False
    end(p, message())
    again(p, "claude")
    assert p.look(full(20), 4) == 0


# ------------------------------------------------------------- the last line that waits
def lines(first, n=8, y0=4, short=()):
    """``n`` lines from ``first`` on, the upper one at ``y0``; those in ``short`` have one word."""
    img = np.full((407, 606, 3), 25, np.uint8)
    for k in range(n):
        if y0 + 31 * k < 385:
            write(img, y0 + 31 * k, 30, 1 if first + k in short else 6, 5000 + first + k)
    return img


@pytest.mark.parametrize("short", [(4, 8), (8,), (3, 4, 8, 12)])
@pytest.mark.parametrize("y0", [4, 36, 60])
def test_a_short_line_is_kept_like_a_long_one(y0, short):
    def pic(first):
        return lines(first, 8, y0, short)
    p, seen = Play(), (0, 5, 9)
    p.e._not_before = 60.0
    for first in seen:
        p.look(pic(first), 4)
    p.t = 61.0
    p.look(pic(seen[-1]), 3, reads=True)
    for ln in range(seen[-1] + 8):
        places = [(f, y0 + 31 * (ln - f)) for f in seen if 0 <= ln - f < 8 and y0 + 31 * (ln - f) < 385]
        assert any(shown_in(s, pic(f), (y, y + 18)) for s in p.worker.sent for f, y in places), ln


def test_a_new_line_in_free_space_keeps_no_picture_more():
    """There is room above the chat. It moved on while it waited; then a line joins below without moving it."""
    p = held(())
    for first, n in ((0, 8), (1, 8), (2, 8), (2, 9)):
        meanwhile(p, lines(first, n, 44, (0, 1)))
        if (first, n) == (2, 8):
            end(p, error("net"))
    assert len(p.worker.sent) == 1 and p.e._pending is not None and not p.e._backlog


# ------------------------------------------------------------- the distance between two senders
@pytest.fixture
def google(monkeypatch):
    """Gemini as a dummy with its own time: ``posts`` = when a picture went out, ``bodies`` = what, ``during`` runs while the
    models are asked for, ``waiting`` while a translation waits for its turn."""
    class G:
        during, waiting, busy, stopped = None, None, False, False

        def __init__(self):
            self.t, self.posts, self.bodies = 100.0, [], []
            self.s = oc.ready(Settings(), "gemini")
            self.s["service"] = "gemini"

        def get(self, *a, **k):
            run, self.during = self.during, None
            if run:
                run()
            raise http.NetError("x")

        def post(self, *a, **k):
            self.posts.append(self.t)
            self.bodies.append(a[3]["contents"][0]["parts"][0]["inlineData"]["data"])
            if self.busy:
                return 503, {}
            raise http.NetError("x")

        def picture(self, img):
            return base64.standard_b64encode(png_bytes(img)).decode("ascii")

        def is_set(self):
            return self.stopped

        def stop(self):
            self.stopped = True

        def wait(self, seconds):
            run, self.waiting = self.waiting, None
            self.t += 1 if run else seconds
            if run:
                run()

        def translate(self):
            self.made.stopped = self
            with pytest.raises(TranslateError) as e:
                self.made.request(PICTURE)
            return e.value
    g = G()
    monkeypatch.setattr(services.time, "monotonic", lambda: g.t)
    monkeypatch.setattr(services.time, "sleep", lambda s: setattr(g, "t", g.t + s))
    monkeypatch.setattr(gemini, "GET", g.get)
    monkeypatch.setattr(gemini, "POST", g.post)
    g.made = services.make(g.s)
    return g


def test_a_translation_waits_when_a_test_went_out_meanwhile(google):
    def test():
        google.t += 2
        services.test_request(google.s, None, "gemini")
        google.t += 1
    google.during = test
    google.translate()
    assert google.posts[0] == 102.0 and google.posts[1] == 102.0 + en.SERVICE_GAP_S["gemini"]


def test_a_test_does_not_wait_for_the_translation(google):
    google.translate()
    n = len(google.posts)
    services.test_request(google.s, None, "gemini")
    assert len(google.posts) > n


def test_the_further_tries_of_one_request_do_not_wait_for_the_first(google):
    google.busy = True
    google.translate()
    assert len(google.posts) > 1 and google.posts[1] - google.posts[0] < en.SERVICE_GAP_S["gemini"]


def test_two_translators_of_the_same_service_keep_the_distance(google):
    other = services.make(google.s)
    google.translate()
    n, last = len(google.posts), google.posts[-1]
    google.made, google.t = other, google.t + 1
    google.translate()
    assert google.posts[n] == pytest.approx(last + en.SERVICE_GAP_S["gemini"])


@pytest.mark.parametrize("service", ["claude", "openai"])
def test_the_other_services_send_as_before(service, monkeypatch):
    s = oc.ready(Settings(), service)
    s["service"] = service
    posts = []

    def post(*a, **k):
        posts.append(1)
        raise http.NetError("x")
    module = services.MODULES[service]
    monkeypatch.setattr(module, "POST", post)
    monkeypatch.setattr(module, "GET", lambda *a, **k: (_ for _ in ()).throw(http.NetError("x")))
    monkeypatch.setattr("time.sleep", lambda t: None)
    services.test_request(s, None, service)
    n = len(posts)
    with pytest.raises(TranslateError) as e:
        services.make(s).request(PICTURE)
    assert e.value.kind == "net" and len(posts) == 2 * n > 0


# ------------------------------------------------------------- what an answer says
def broken(how):
    class Body(io.BytesIO):
        def read(self, *a):
            raise how

    class Opener:
        def open(self, req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, "limit", {"Retry-After": "7"}, Body())
    return Opener()


@pytest.mark.parametrize("how", [TimeoutError("slow"), ConnectionResetError(), http.http.client.IncompleteRead(b"")])
def test_the_status_of_an_error_counts_also_without_its_text(how):
    status, body, names = http.exchange("POST", "https://example.invalid", body={}, opener=broken(how))
    assert (status, body, names["retry-after"]) == (429, {}, "7")


class Odd:
    """Went out without an answer, and then something unexpected."""
    unanswered = True

    def request(self, img):
        raise ZeroDivisionError


def test_an_unexpected_error_still_says_that_nobody_answered(monkeypatch):
    s = Settings()
    outcome = services.test_request(s, lambda settings: Odd())
    services.count_test(s, outcome)
    assert outcome.kind == "other" and outcome.unanswered and today(s) == 1
    got, there = [], threading.Event()
    assert Worker(Odd(), lambda o: (got.append(o), there.set())).submit(PICTURE) and there.wait(LIMIT)
    assert got[0].unanswered and got[0].kind == "other"


def test_an_unexpected_error_before_anything_went_out_does_not_count():
    s = Settings()
    outcome = services.test_request(s, lambda settings: 1 // 0)
    services.count_test(s, outcome)
    assert outcome.kind == "other" and not outcome.unanswered and today(s) == 0


# ------------------------------------------------------------- the counters
def test_from_the_command_line_nothing_goes_out_that_cannot_be_counted(line, monkeypatch, capsys):
    def full_disk(self):
        raise OSError(28, "x")
    monkeypatch.setattr(Settings, "_write", full_disk)
    assert line.run() == 1 and line.asked == [] and "nothing is sent" in capsys.readouterr().out


def test_from_the_command_line_a_count_that_was_not_saved_is_said(line, monkeypatch, capsys):
    real, n = Settings._write, []

    def second_fails(self):
        n.append(1)
        if len(n) > 1:
            raise OSError(28, "x")
        real(self)
    monkeypatch.setattr(Settings, "_write", second_fails)
    line.run()
    assert len(line.asked) == 1 and "not be counted" in capsys.readouterr().out


BAD = ["abc", None, [1], {}, True, -3, float("nan"), float("inf")]


@pytest.mark.parametrize("bad", BAD, ids=repr)
def test_a_counter_that_is_no_number_is_left_out_and_nothing_else(bad):
    now = datetime.now()
    s = Settings()
    s["daily_cap"] = 25
    s.set_accepted("gemini", True)
    s["requests"] = {"2026-12-01": bad, now.strftime(DAY): 12}
    s["spent"] = {"2026-11": bad, now.strftime(MONTH): 0.5}
    s.save()
    s = Settings()
    assert s["requests"] == {now.strftime(DAY): 12} and s["spent"] == {now.strftime(MONTH): 0.5}
    assert s["daily_cap"] == 25 and s.accepted("gemini")
    services.count_test(s, Result([], 0.25))
    assert today() == 13 and Settings()["spent"][now.strftime(MONTH)] == 0.75


def test_a_whole_number_written_with_a_point_is_a_number():
    now = datetime.now().strftime(DAY)
    s = Settings()
    s["requests"], s["spent"] = {now: 12.0}, {now[:7]: 1}
    s.save()
    with open(s.path, encoding="utf-8") as fh:
        assert json.load(fh)["requests"] == {now: 12.0}
    assert today() == 12 and Settings()["spent"] == {now[:7]: 1}


# ------------------------------------------------------------- the key in use
def test_a_stored_key_saved_again_is_another_one_after_the_environment_stood_in(monkeypatch):
    """It could not be read when the translator was built: that one has the key of the environment."""
    from fogtranslate import secret
    s = oc.ready(Settings(), "claude")
    s["service"] = "claude"
    kept = s.api_key("claude")
    monkeypatch.setenv(Settings.ENV_KEYS["claude"], "made-up-other")
    with monkeypatch.context() as m:
        m.setattr(secret, "unprotect", lambda text: "")
        built = services.make(s)
    s.set_api_key("claude", kept)
    with pytest.raises(TranslateError) as e:
        built.request(PICTURE)
    assert e.value.kind == "key"
    n = s.key_changes["claude"]
    s.set_api_key("claude", kept)                               # from now on it is the same again
    assert s.key_changes["claude"] == n
