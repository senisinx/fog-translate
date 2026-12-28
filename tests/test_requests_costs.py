"""FTR-0020: which requests go out, and what is counted. All pictures and services are made up."""
import queue
from types import SimpleNamespace

import numpy as np
import pytest

from fogtranslate import engine as en
from fogtranslate.translate import Result, TranslateError
from test_field import FREE, RESULT, Play, chat, scene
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
    end(p, TranslateError("net"))
    p.look(chat(3), 40)
    assert len(p.worker.sent) == 2 and p.e.status == "asking"
    p.e.look(p.game, True, lambda box: chat(3), lambda *a: False)
    p.look(chat(3), 1)
    assert p.e.status == "watching"
