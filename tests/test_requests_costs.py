"""FTR-0020: which requests go out, and what is counted. All pictures and services are made up."""
import queue
from types import SimpleNamespace

import numpy as np
import pytest

from fogtranslate import engine as en
from fogtranslate.translate import Result, TranslateError
from test_field import FREE, RESULT, FakeWorker, Play, chat, scene, write
from test_waiting import message, no_line, shown_in

DAY = "2026-12-26"
CHARGED = ["refused", "answer", "empty"]


def outcome(kind):
    return Result([], 0.0) if kind == "empty" else TranslateError(kind)


def answers(kind, learnt=(RESULT,), **settings):
    """Every request gets this answer."""
    p = Play(learnt)
    p.s.values.update(settings)
    p.answer = lambda reads: Play.answer(p, True) if reads else p.e.answer(outcome(kind))
    return p


def held(learnt=(RESULT,), **settings):
    """A request stays open until ``end``."""
    p = Play(learnt)
    p.s.values.update(settings)
    p.answer = lambda reads: None
    submit = p.worker.submit

    def begin(img):
        p.worker.busy = True
        return submit(img)
    p.worker.submit = begin
    return p


def end(p, result):
    p.worker.busy = False
    return p.e.answer(result)


def blank():
    """The area without a chat."""
    return scene().astype(np.uint8)


# ------------------------------------------------------------- after answers without a message
@pytest.mark.parametrize("kind", CHARGED)
def test_another_service_gets_unread_text_also_after_the_chat_was_closed(kind):
    p = answers(kind)
    assert p.look(chat(3), 40) == 2
    p.look(blank(), 20)
    assert p.look(chat(3), 40) == 0                  # the same service: not a third time
    p.e.starting(p.worker)
    assert p.look(chat(3), 40) == 0
    p.s["service"] = "openai"
    p.e.starting(p.worker)
    assert p.look(chat(3), 6, reads=True) == 1
    p.s["service"] = "claude"                        # it was read: nothing to ask the next one
    p.e.starting(p.worker)
    assert p.look(chat(3), 40) == 0


@pytest.mark.parametrize("kind", CHARGED)
def test_every_service_gets_unread_text_twice_at_most(kind):
    p = answers(kind)
    for service in ("claude", "openai", "ollama"):
        p.s["service"] = service
        p.e.starting(p.worker)
        assert p.look(chat(3), 40) == 2
        p.look(blank(), 20)
        p.t += 400
        assert p.look(chat(3), 60) == 0


@pytest.mark.parametrize("kind", CHARGED)
def test_a_new_message_keeps_its_own_second_look(kind):
    """A is asked, B comes meanwhile: the second look at A shows B for the first time."""
    p = held()
    p.look(chat(3), 3)
    p.look(chat(4), 6)
    end(p, outcome(kind))
    p.look(chat(4), 8)
    assert len(p.worker.sent) == 2
    end(p, outcome(kind))
    p.look(chat(4), 80)
    assert len(p.worker.sent) == 3 and shown_in(p.worker.sent[2], np.asarray(en.enlarge(chat(4), en.AGAIN_SCALE)), (240, 290))
    end(p, outcome(kind))
    p.t += 400
    p.look(chat(4), 80)
    assert len(p.worker.sent) == 3                   # and never again


@pytest.mark.parametrize("kind", CHARGED)
def test_the_search_for_the_entry_line_has_a_second_look_too_and_then_waits_for_new_text(kind):
    p = answers(kind)

    def search(img):
        n = 0
        for _ in range(5):
            p.e._lost = en.LOST_S                    # text without the line for a quarter of an hour, once more
            if p.look(img, 6):
                n += 1
                assert p.e._lost <= en.LOST_S - en.LOST_AGAIN_S + 5          # so long until the next try
            p.t += en.LOST_AGAIN_S
        return n
    assert search(no_line(3)) == 2 and search(no_line(4)) == 2


def test_an_error_between_two_charged_answers_gives_no_third():
    p = Play([RESULT])
    todo = ["refused", "net", "refused", "refused", "refused"]
    p.answer = lambda reads: p.e.answer(TranslateError(todo.pop(0)))
    while p.t < 200:
        p.look(chat(3))
        p.t += 0.5
    assert p.s.requests_today(DAY) == 2 and len(p.worker.sent) == 3


@pytest.mark.parametrize("kind,stays", [("refused", False), ("answer", False), ("quota", True), ("key", True), ("net", True)])
def test_a_new_area_does_not_show_what_was_said_about_the_picture_of_the_old_one(kind, stays):
    """An error that is not about the picture (key, limit, connection) still holds, and so does its pause."""
    p = answers(kind)
    p.look(chat(3), 3)
    assert (p.e.status, p.e.error) == ("error", kind)
    p.e.new_area()
    p.look(blank(), 3)
    assert (p.e.status == "error") is stays


def test_an_error_is_shown_again_once_the_chat_is_uncovered():
    p = answers("quota")
    p.look(chat(3), 3)
    p.e.look(p.game, True, lambda box: chat(3), lambda *a: False)
    assert p.e.status == "covered"
    p.look(chat(3), 2)
    assert (p.e.status, p.e.error) == ("error", "quota")


def test_a_new_request_ends_the_error_also_when_it_is_covered_meanwhile():
    p = held()
    p.look(chat(3), 3)
    end(p, TranslateError("refused"))
    p.look(chat(3), 8)                               # the second look does not wait for the end of the pause
    assert len(p.worker.sent) == 2 and p.e.status == "asking" and p.e._not_before > p.t + 2
    p.e.look(p.game, True, lambda box: chat(3), lambda *a: False)
    p.look(chat(3), 1)
    assert p.e.status == "watching"


# ------------------------------------------------------------- another service
def test_another_service_does_not_wait_for_the_limit_of_the_one_before_and_that_one_still_does():
    p = answers("quota")
    p.look(chat(3), 3)
    p.e.starting(p.worker)                           # other settings, the same service
    assert p.look(chat(3), 6) == 0
    p.s["service"] = "openai"
    p.e.starting(p.worker)
    assert p.look(chat(3), 6, reads=True) == 1
    p.s["service"] = "claude"
    p.e.starting(p.worker)
    assert p.look(chat(4), 20) == 0                  # back again: its minute is not over
    p.t += en.QUOTA_WAIT_S
    assert p.look(chat(4), 6, reads=True) == 1


@pytest.mark.parametrize("empty", CHARGED)
@pytest.mark.parametrize("kind,wait", [("quota", en.QUOTA_WAIT_S), ("credit", en.QUOTA_WAIT_S), ("net", en.ERROR_WAIT_S)])
def test_the_limit_of_a_service_stays_also_when_the_one_in_between_read_nothing(kind, wait, empty):
    p = answers(kind)
    p.look(chat(3), 3)
    until = p.e._not_before
    p.s["service"] = "openai"
    p.e.starting(p.worker)
    p.answer = lambda reads: Play.answer(p, True) if reads else p.e.answer(outcome(empty))
    assert p.look(chat(3), 3) == 1                   # at once, and it is read by nobody
    p.s["service"] = "claude"
    p.e.starting(p.worker)
    assert p.e._not_before == until and p.t < until
    while p.t < until:
        assert p.look(chat(3), 1) == 0
    assert p.look(chat(3), 6, reads=True) == 1


def test_a_request_dropped_because_of_another_service_is_no_error():
    p = held()
    p.look(chat(3), 3)
    end(p, TranslateError("changed"))
    assert p.e.status == "watching" and p.e.error == "" and p.e._not_before <= p.t
    assert p.s.requests_today(DAY) == 0
    p.look(chat(3), 6)
    assert len(p.worker.sent) == 2                   # the picture did not arrive: once more


def test_the_gap_of_gemini_counts_from_the_last_picture_really_sent():
    p = held()
    p.s["service"] = "gemini"
    p.e.starting(p.worker)
    p.look(chat(2), 12)
    assert len(p.worker.sent) == 1
    sent_at = p.t                                    # another model stepped in only now
    result = message()
    result.worker, p.worker.sent_at = p.worker, sent_at
    end(p, result)
    p.look(chat(3), 40)
    assert len(p.worker.sent) == 2
    assert p.e._last_request - sent_at >= en.SERVICE_GAP_S["gemini"]


@pytest.mark.parametrize("service", ["gemini", "claude"])
def test_the_time_of_the_last_picture_sent_is_that_of_the_model_that_stepped_in(monkeypatch, service):
    from fogtranslate import services
    from fogtranslate.config import Settings
    from fogtranslate.translate import Worker
    s, now, posts = Settings(), [100.0], []
    s["service"] = service
    s.set_accepted(service, True)
    s.set_api_key(service, "made-up")
    module = services.MODULES[service]

    def post(*a, **k):
        posts.append(now[0])
        now[0] += 4
        return (503, {}, {}) if len(posts) == 1 else (400, {}, {})
    monkeypatch.setattr(services.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(module, "POST", post if service == "claude" else lambda *a, **k: post()[:2])
    monkeypatch.setattr(module, "GET", lambda *a, **k: (500, {}))
    monkeypatch.setattr("time.sleep", lambda t: None)
    made = services.make(s)
    with pytest.raises(TranslateError):
        made.request(np.zeros((40, 80, 3), np.uint8))
    assert len(posts) >= 2
    assert Worker(made, None).sent_at == (posts[-1] if service == "gemini" else -1e9)       # only where a gap is kept


# ------------------------------------------------------------- the daily limit
def test_what_waits_goes_out_when_the_last_request_of_the_day_cost_nothing():
    p = held(daily_cap=1)
    p.look(chat(2), 3)
    p.e.starting(p.worker)                           # started anew while it is under way
    p.worker.busy = False
    p.t += 20
    p.look(chat(4), 4)
    assert len(p.worker.sent) == 1 and p.e.status == "cap"
    old = TranslateError("net")
    old.worker = object()
    p.e.answer(old)
    p.look(blank(), 10)                              # the chat is closed by now
    assert len(p.worker.sent) == 2 and shown_in(p.worker.sent[1], chat(4), (60, 140))
    end(p, message())
    assert p.look(chat(6), 60) == 0 and p.s.requests_today(DAY) == 1


def test_the_next_day_reads_once_what_the_limit_held_back():
    from datetime import datetime
    p = answers("empty", daily_cap=1)
    p.s.count_request(DAY, DAY[:7], 0.0)
    assert p.look(chat(3), 40) == 0 and p.e.status == "cap"
    p.e.now = lambda: datetime(2026, 12, 27, 0, 1)
    assert p.look(chat(3), 6, reads=True) == 1
    p.s["daily_cap"] = 100
    assert p.look(chat(3), 60) == 0
    p.e.now = lambda: datetime(2026, 12, 28, 0, 1)   # nothing was held back
    assert p.look(chat(3), 60) == 0


def test_the_next_day_reads_nothing_again_when_the_limit_was_raised_meanwhile():
    from datetime import datetime
    p = answers("empty", daily_cap=1)
    p.s.count_request(DAY, DAY[:7], 0.0)
    assert p.look(chat(3), 40) == 0
    p.s["daily_cap"] = 100
    p.e.cap_raised()
    assert p.look(chat(3), 6, reads=True) == 1
    p.e.now = lambda: datetime(2026, 12, 27, 0, 1)
    assert p.look(chat(3), 60) == 0


# ------------------------------------------------------------- what waits
@pytest.mark.parametrize("kind", ["net", "quota", "credit", "busy"])
def test_a_message_that_came_during_a_failed_request_goes_out_once(kind):
    p = held()
    p.look(chat(2), 3)
    p.look(chat(4), 4)
    failed = p.t
    end(p, TranslateError(kind))
    p.look(blank(), 200)
    wait = en.QUOTA_WAIT_S if kind in ("quota", "credit") else en.ERROR_WAIT_S
    assert len(p.worker.sent) == 2 and shown_in(p.worker.sent[1], chat(4), (60, 150))
    assert p.e._last_request - failed >= wait
    end(p, TranslateError(kind))                     # that one failed too: nothing waits, nothing is sent again
    p.look(blank(), 200)
    assert len(p.worker.sent) == 2


@pytest.mark.parametrize("away", ["covered", "minimised"])
@pytest.mark.parametrize("kind", ["net", "quota"])
def test_what_waited_while_the_chat_was_out_of_sight_goes_out_once(kind, away):
    """It is sent at the first look afterwards; the next look shows the same text and is no reason for another request."""
    p = held()
    p.look(chat(3), 3)
    p.look(chat(4), 6)
    end(p, TranslateError(kind))
    for _ in range(140):
        if away == "covered":
            p.e.look(p.game, True, lambda box: chat(4), lambda *a: False)
        else:
            p.e.look(None, True, None)
        p.t += 0.5
    assert len(p.worker.sent) == 1
    p.look(chat(4), 1)
    assert len(p.worker.sent) == 2 and shown_in(p.worker.sent[1], chat(4), (60, 140))
    end(p, message())
    p.t += 10
    assert p.look(chat(4), 40) == 0
    assert p.look(chat(5), 6) == 1                   # a new message is one


def test_the_place_of_the_entry_line_is_learnt_only_from_a_picture_sent_alone():
    p = held(())
    p.e._not_before = 60.0
    p.look(no_line(4), 4)
    p.look(chat(2, seed=9), 4)
    assert p.e._backlog and p.e._spot is not None
    p.t = 61.0
    p.look(chat(2, seed=9), 1)
    assert len(p.worker.sent) == 1
    end(p, message())
    assert p.places == []
    p.t += 10
    p.look(chat(3, seed=9), 4)
    assert len(p.worker.sent) == 2
    end(p, message())
    assert len(p.places) == 1                        # one request later


def full(first, n=12):
    """The chat up to the upper edge of the area, the entry line is not known."""
    img = np.full((407, 606, 3), 25, np.uint8)
    for k in range(n):
        write(img, 4 + 31 * k, 30, 6, 5000 + first + k)
    return img


def test_the_first_line_is_not_lost_when_the_chat_moves_on_by_one():
    p = Play()
    p.e._not_before = 60.0
    p.look(full(0), 4)
    p.look(full(1), 4)
    p.look(full(2), 4)
    assert len(p.e._backlog) == 1                    # the later ones overlap
    p.t = 61.0
    assert p.look(full(2), 2) == 1
    assert shown_in(p.worker.sent[0], full(0), (4, 22)) and shown_in(p.worker.sent[0], full(2), (345, 363))


def test_a_line_already_sent_keeps_no_second_picture():
    p = Play()
    assert p.look(full(0), 3, reads=True) == 1
    p.e._not_before = p.t + 60
    p.look(full(1), 4)
    p.look(full(2), 4)
    assert p.e._pending is not None and p.e._backlog == []


def test_what_waits_for_its_second_look_keeps_no_second_picture():
    """Its lines were sent before."""
    p = answers("empty", ())
    assert p.look(full(0), 3) == 1
    p.look(full(1), 4)
    p.look(full(2), 4)
    assert p.e._second and p.e._backlog == []


# ------------------------------------------------------------- the game window
def test_another_size_of_the_window_starts_over_although_the_area_stays_as_large():
    p = Play(game=SimpleNamespace(client=(0, 0, 2560, 1440), minimized=False), area=(1280, 720, 640, 360))
    p.e._not_before = 60.0
    img = np.full((360, 640, 3), 25, np.uint8)
    for k in range(3):
        write(img, 40 + 40 * k, 30, 6, 70 + k)
    p.look(img, 4)
    assert p.e._pending is not None
    p.game = SimpleNamespace(client=(0, 0, 2560, 1443), minimized=False)
    p.t = 61.0
    assert p.look(np.full((360, 640, 3), 25, np.uint8), 4) == 0
    assert p.look(img, 60, reads=True) == 1          # read anew, once
    p.game = SimpleNamespace(client=(50, 80, 2560, 1443), minimized=False)
    assert p.look(img, 20) == 0                      # only moved: the same picture


@pytest.mark.parametrize("client", [(0, 0, 2560, 0), (0, 0, 0, 1440)])
def test_a_window_without_a_picture_is_not_read(client):
    p, asked = Play(), []
    p.e.look(SimpleNamespace(client=client, minimized=False), True, asked.append, FREE)
    assert asked == [] and p.e.status == "no_game"


def test_a_look_that_was_stopped_changes_nothing():
    """Stopped while it takes the picture, and before it begins."""
    import threading
    from fogtranslate.looper import Looper
    p, inside, go = Play(), threading.Event(), threading.Event()

    def grab(box):
        inside.set()
        assert go.wait(20)
        return chat(2)
    loop = Looper(p.e, lambda: SimpleNamespace(request=lambda i: Result([], 0.0)), queue.Queue().put, 0.2,
                  find_game=lambda: p.game, in_front=lambda g: True, region_free=FREE,
                  grabber_factory=lambda: SimpleNamespace(grab=grab, close=lambda: None))
    loop.start()
    assert inside.wait(20)
    loop.stop()
    p.e.status = "idle"
    go.set()
    loop.join(20)
    assert p.e.status == "idle"
    p.e.look(None, True, None, None, lambda: True)
    assert p.e.status == "idle"


# ------------------------------------------------------------- what is counted
USAGE = {"claude": ("usage", {"input_tokens": 1000, "output_tokens": 10}),
         "gemini": ("usageMetadata", {"promptTokenCount": 1000, "candidatesTokenCount": 10}),
         "openai": ("usage", {"input_tokens": 1000, "output_tokens": 10})}
USELESS = {"claude": [{"stop_reason": "refusal"}, {"stop_reason": "schema_enforcement_failed"},
                      {"content": [{"type": "text", "text": "no JSON"}]}, {"content": [{"type": "text", "text": None}]}],
           "gemini": [{"promptFeedback": {"blockReason": "SAFETY"}}, {"candidates": []}, {"candidates": 7},
                      {"candidates": [{"finishReason": "SAFETY"}]}],
           "openai": [{"incomplete_details": {"reason": "content_filter"}}, {"output": []}, {"output": [{"type": "message", "content": 7}]}]}


@pytest.mark.parametrize("numbers", ["there", "odd"])
@pytest.mark.parametrize("service,data", [(s, d) for s, all_ in USELESS.items() for d in all_])
def test_an_answer_that_cannot_be_used_counts_with_what_it_cost(service, data, numbers):
    from fogtranslate import services
    from fogtranslate.config import Settings
    module, (field_, usage) = services.MODULES[service], USAGE[service]
    usage = usage if numbers == "there" else {k: "many" for k in usage}
    answer = (200, {**data, field_: usage}, {})[:3 if service == "claude" else 2]
    translator = module.Translator("made-up", post=lambda *a: answer)
    with pytest.raises(TranslateError) as e:
        translator.request(np.zeros((9, 9, 3), np.uint8))
    cost = module.cost_usd(translator.model, usage) if numbers == "there" else 0.0
    assert e.value.kind in en.BILLED_ERRORS and e.value.cost_usd == pytest.approx(cost) and (cost > 0) == (numbers == "there")
    p = Play()
    p.e.answer(e.value)
    assert p.s["spent"][DAY[:7]] == pytest.approx(cost, abs=1e-6) and p.s.requests_today(DAY) == 1
    s = Settings()                                   # "Test service"
    services.count_test(s, services.test_request(s, lambda _s: translator))
    assert list(s["spent"].values()) == [pytest.approx(cost, abs=1e-6)]


def test_what_was_counted_at_the_end_is_not_counted_again():
    p = held()
    p.look(chat(2), 3)
    p.e.count_open()
    assert p.s.requests_today(DAY) == 1 and p.e.open_requests() == 0
    end(p, message())
    assert p.s.requests_today(DAY) == 1
    p.t += 10
    p.look(chat(4), 4)
    end(p, message())
    assert p.s.requests_today(DAY) == 2


@pytest.mark.parametrize("late", [TranslateError("net"), message()], ids=["failed", "read"])
@pytest.mark.parametrize("first", ["old", "new"])
def test_what_was_counted_at_the_end_is_that_request_and_no_other(first, late):
    """The program goes on after all, and the next request is answered before or after the one that was counted."""
    p = held()
    p.look(chat(2), 3)
    old, p.worker = p.worker, FakeWorker()
    p.e.count_open()
    p.e.starting(p.worker)
    p.t += 10
    assert p.look(chat(2), 4) == 1 and p.e.open_requests() == 1
    new = Result(message().lines, 0.5)
    late.worker, new.worker = old, p.worker
    if first == "old":
        p.e.answer(late)
        assert p.e.open_requests() == 1 and p.s.requests_today(DAY) == 1         # the new one is still open
        p.e.answer(new)
    else:
        p.e.answer(new)
        assert p.s.requests_today(DAY) == 2 and p.s["spent"][DAY[:7]] == pytest.approx(0.5)
        p.e.answer(late)
    assert p.s.requests_today(DAY) == 2 and p.s["spent"][DAY[:7]] == pytest.approx(0.5) and p.e.open_requests() == 0
    p.t += 10
    p.look(chat(4), 4)
    new.worker = p.worker
    p.e.answer(new)
    assert p.s.requests_today(DAY) == 3
