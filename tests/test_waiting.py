"""FTR-0018: a message that comes during the pause after an answer without any message is not lost. All pictures here are
made up. "Never learnt" = the chat's entry line has no known place yet, the state after the first start."""
import logging
from types import SimpleNamespace

import numpy as np
import pytest

from fogtranslate import engine as en
from fogtranslate import field
from fogtranslate.translate import MAX_SIDE, TranslateError
from test_field import RESULT, Play, chat, match, scene, write


def no_line(n):
    """The chat on a screen where its entry line is not recognised."""
    img = chat(n)
    img[RESULT[2] - 20:] = 30
    return img


def round_picture(seed):
    """A match without the black gap: bright marks that look like written lines, elsewhere in every picture."""
    img = scene(seed, 40) * 0.5
    rng = np.random.default_rng(seed)
    for n in range(3):
        write(img, int(rng.integers(0, 380)), int(rng.integers(5, 200)), 5, seed * 50 + n)
    return img.astype(np.uint8)


def shown_in(picture, img, rows):
    """Whether these rows of ``img`` are part of the picture sent."""
    want = img[rows[0]:rows[1]]
    h, w = want.shape[:2]
    return any(np.array_equal(picture[y:y + h, x:x + w], want)
               for x in range(0, picture.shape[1] - w + 1, w + en.SEAM) for y in range(picture.shape[0] - h + 1))


def paused(learnt=(), **kw):
    """The pause after an answer without a message has just begun; what was sent is gone from the screen."""
    p = Play(learnt, **kw)
    assert p.look(round_picture(900), 3) == 1 and p.e._not_before > p.t
    return p


# ------------------------------------------------------------- A: what waits
@pytest.mark.parametrize("picture", [chat, no_line])
def test_a_message_that_waits_is_not_pushed_out_by_a_match(picture):
    p, img = paused(), picture(1)
    if picture is chat:                              # the entry line ends the pause: nothing has to wait
        assert p.look(img, 3) == 1 and shown_in(p.worker.sent[1], img, (30, 60))
        return
    assert p.look(img, 6) == 0
    for k in range(20):
        p.look(round_picture(k + 1), 3)
        if len(p.worker.sent) > 1:
            break
    assert shown_in(p.worker.sent[1], img, (30, 60))


def test_a_message_seen_shorter_than_the_match_before_it_is_not_pushed_out_first():
    """The newest pictures stay as they always did: what stays longer comes on top of them."""
    p, img = paused(), no_line(1)
    for k in range(4):
        p.look(round_picture(k + 1), 4)
    p.look(img, 2)
    for k in range(12):
        p.look(round_picture(k + 100), 4)
        if len(p.worker.sent) > 1:
            break
    assert shown_in(p.worker.sent[1], img, (30, 60))


def test_a_picture_with_the_entry_line_goes_last():
    """However short it was seen: with the entry line it is the chat, the others may be anything."""
    p = Play()
    p.e._not_before = 60.0                           # after an error, say: the entry line does not end this pause
    img = chat(2)
    p.look(round_picture(50), 6)
    p.look(img, 3)
    for k in range(12):
        p.look(round_picture(k + 1), 5)
    assert p.worker.sent == [] and len(p.e._backlog) == en.BACKLOG_MAX + en.SAVED_MAX
    p.t = 61.0
    p.look(round_picture(99), 1)
    assert shown_in(p.worker.sent[0], img, (30, 90))


def test_only_so_many_pictures_wait():
    p = paused()
    for k in range(9):
        p.look(round_picture(k + 1), 3)
        assert len(p.e._backlog) == len(p.e._seen) <= en.BACKLOG_MAX + en.SAVED_MAX


def test_what_waited_for_another_area_leaves_nothing_behind():
    p = paused()
    for k in range(3):
        p.look(round_picture(k + 1), 3)
    p.e.new_area()
    assert p.e._backlog == p.e._seen == [] and p.e._pending is None


# ------------------------------------------------------------- B: marked again
def test_marking_the_area_again_ends_the_pause_after_empty_answers():
    p = paused()
    p.e.new_area()
    assert p.look(no_line(1), 6, reads=True) == 1
    assert p.e._empty == 0


@pytest.mark.parametrize("kind", ["quota", "credit", "net"])
def test_marking_the_area_again_does_not_end_the_pause_after_an_error(kind):
    p = paused()
    p.e.answer(TranslateError(kind))
    until = p.e._not_before
    p.e.new_area()
    assert p.e._not_before == until and p.look(chat(1), 6) == 0


# ------------------------------------------------------------- C: asked once more
@pytest.mark.parametrize("learnt", [(), (RESULT,)])
def test_text_nothing_was_read_in_is_sent_once_more_and_only_once(learnt):
    p = Play(learnt)
    assert p.look(chat(3), 3) == 1
    assert p.look(chat(3), 8) == 1                   # with the entry line there: soon, not after the pause
    assert p.worker.sent[1].shape[:2] == (407 * 2, 606 * 2)      # the whole area, larger
    p.t += 200
    assert p.look(chat(3), 40) == 0                  # never again for the same text


def test_it_is_the_whole_area_even_when_only_a_new_line_was_sent():
    p = Play([RESULT])
    assert p.look(chat(3), 3, reads=True) == 1
    assert p.look(chat(4), 3) == 1 and p.worker.sent[-1].shape[0] < 407
    assert p.look(chat(4), 8, reads=True) == 1 and p.worker.sent[-1].shape[0] == 407 * 2


def test_the_second_look_is_at_the_text_that_was_sent():
    """More lines came while the request waited for its turn: the second look goes by them, not by the first of them."""
    p = Play([RESULT])
    p.s["min_gap_s"] = 5
    assert p.look(chat(1), 3, reads=True) == 1
    p.look(chat(2), 3)
    assert p.look(chat(3), 40) == 2
    assert [s.shape[:2] for s in p.worker.sent[1:]] == [(407, 606), (814, 1212)]


def test_a_line_that_comes_while_the_request_is_under_way_takes_the_unread_ones_along():
    p = Play([RESULT])
    p.answer = lambda reads: None                    # a slow service
    p.look(chat(3), 3)
    p.worker.busy = True
    p.look(chat(4), 6)
    assert p.e._pending.shape[0] < 407               # only the strip with the new line waits
    p.worker.busy = False
    Play.answer(p, False)
    p.look(chat(4), 8)
    assert len(p.worker.sent) == 2 and p.worker.sent[1].shape[:2] == (814, 1212)


def slow(waiting, looks=6):
    """The first request is under way while more lines come; then its answer has no message."""
    p = Play([RESULT])
    p.answer = lambda reads: None
    p.look(chat(1), 3)
    p.worker.busy = True
    for n in waiting:
        p.look(chat(n), looks)
    p.worker.busy = False
    Play.answer(p, False)
    return p


def test_a_picture_that_has_not_settled_does_not_replace_the_one_that_waits():
    p = slow((2, 3), 12)
    p.look(chat(2), 1)
    p.look(chat(0), 60)
    assert len(p.worker.sent) == 2
    assert shown_in(p.worker.sent[1], np.asarray(en.enlarge(chat(3), en.AGAIN_SCALE)), (180, 230))     # the third line


def test_the_unread_lines_go_along_also_when_the_chat_closes_at_once():
    p = slow((2,))
    p.look(chat(0), 60)
    assert len(p.worker.sent) == 2 and p.worker.sent[1].shape[:2] == (814, 1212)


def test_a_new_picture_does_not_use_up_its_second_look_with_the_one_of_an_older_text():
    p = Play([RESULT])
    p.s["min_gap_s"] = 5
    p.look(chat(1), 3)
    p.look(chat(2), 2)
    last = None
    for k in range(7):
        last = chat(3, seed=k + 5)
        last[30:130, 81:535] = 30
        write(last, 34 + 12 * k, 105, 6, 7000 + k)
        p.look(last, 2)
    p.look(last, 100)
    assert any(s.shape[:2] == (814, 1212) and shown_in(s, np.asarray(en.enlarge(last, en.AGAIN_SCALE)), (200, 260))
               for s in p.worker.sent[-1:])


def test_the_pause_is_skipped_once_until_a_message_was_read():
    """The entry line is there, nothing is ever read, and new text keeps coming: as many requests as before FTR-0018."""
    p = Play([RESULT])
    for k in range(200):
        p.look(chat(2 + k % 7, seed=k), 3)
    assert 8 <= len(p.worker.sent) <= 11


def test_a_new_message_takes_the_unread_one_along():
    """One request for both, with the whole area: the second look for the one, the first for the other (which then has a
    second one too)."""
    p = Play([RESULT])
    assert p.look(chat(3), 3, reads=True) == 1 and p.look(chat(4), 3) == 1
    assert p.look(chat(5), 12) == 1 and p.worker.sent[-1].shape[0] == 814
    p.t += 60
    assert p.look(chat(5), 60) == 1
    p.t += 400
    assert p.look(chat(5), 60) == 0


def test_without_the_entry_line_it_waits_for_the_end_of_the_pause():
    """It may be a picture of the game: the pause that saves requests holds, and most such pictures are gone by then."""
    p = Play()
    assert p.look(no_line(2), 3) == 1
    assert p.look(no_line(2), 26) == 0
    assert p.look(no_line(2), 10) == 1
    p.t += 200
    assert p.look(no_line(2), 40) == 0
    p = paused()
    assert sum(p.look(scene(3).astype(np.uint8), 5) for _ in range(20)) == 0         # gone: no second request


def test_a_text_that_was_read_is_not_sent_again():
    p = Play([RESULT])
    assert p.look(chat(3), 3, reads=True) == 1 and p.look(chat(3), 100) == 0


def test_the_second_look_counts_in_the_daily_limit():
    p = Play([RESULT])
    p.s["daily_cap"] = 1
    assert p.look(chat(3), 3) == 1 and p.look(chat(3), 20) == 0
    assert p.e.status == "cap"


def test_a_match_costs_no_more_requests_than_before():
    """Never learnt, no black gap: pictures that change all the time. The engine sent 11 in these five minutes before FTR-0018 too."""
    p = Play()
    n = sum(p.look(round_picture(k), 4) for k in range(150))
    assert 8 <= n <= 11, n


def test_a_still_picture_of_the_game_costs_one_request_more():
    p = Play()
    assert p.look(round_picture(1), 60) == 2                    # … and only one that stands longer than the pause
    p.t += 200
    assert p.look(round_picture(1), 20) == 0


# ------------------------------------------------------------- D: small windows
@pytest.mark.parametrize("height,times", [(1440, 1), (2160, 1), (1080, 4 / 3), (768, 1.875), (400, 3)])
def test_small_text_is_sent_as_large_as_at_1440(height, times):
    img = np.zeros((200, 300, 3), np.uint8)
    out = en.enlarge(img, en.text_scale(height))
    assert out.shape == (round(200 * times), round(300 * times), 3) and out.dtype == np.uint8
    if times == 1:
        assert out is img


def test_a_picture_is_never_made_larger_than_the_service_takes():
    img = np.zeros((900, 300, 3), np.uint8)
    assert max(en.enlarge(img, 3.0).shape) <= MAX_SIDE
    img = np.zeros((MAX_SIDE + 100, 300, 3), np.uint8)
    assert en.enlarge(img, 3.0) is img


def test_small_pictures_go_into_columns_when_that_leaves_room_to_enlarge_them():
    parts = [np.full((217, 240, 3), n, np.uint8) for n in range(5)]
    assert en.stack_parts(parts).shape[1] == 240                       # nothing to gain at a large window
    wide = en.stack_parts(parts, want=en.text_scale(768))
    assert wide.shape[1] > 240 and min(en.enlarge(wide, 1.875).shape[i] / wide.shape[i] for i in (0, 1)) > 1.87


def test_the_picture_from_a_small_window_is_enlarged():
    game = SimpleNamespace(client=(0, 0, 1360, 768), minimized=False)
    p = Play(game=game, area=(97, 119, 240, 217))
    img = scene(1, 30, 217, 240) * 0.4
    write(img, 60, 6, 4, 7)
    assert p.look(img.astype(np.uint8), 3) == 1
    assert p.worker.sent[0].shape[:2] == (round(217 * 1.875), 450)


# ------------------------------------------------------------- E: the log
def test_the_log_tells_what_was_sent_in_numbers(caplog):
    caplog.set_level(logging.INFO, logger="fogtranslate.engine")
    p = Play([RESULT])
    p.look(chat(3), 12)
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("Request")]
    assert len(lines) == 2
    assert lines[0].startswith("Request: 606×407") and "entry line yes" in lines[0] and "place known yes" in lines[0]
    assert "second look no" in lines[0] and "second look yes" in lines[1] and "1212×814" in lines[1]
    assert "Meg" not in caplog.text and "message" not in caplog.text


def test_the_pictures_of_a_match_with_the_gap_still_never_go_out():
    p = Play()
    assert sum(p.look(match(seed), 4) for seed in range(1, 12)) == 0


# ------------------------------------------------------------- charged answers that cannot be used
REFUSED = [TranslateError("refused"), TranslateError("answer")]
KINDS = ["refused", "answer"]


def answering(outcome, learnt=(RESULT,), **settings):
    """Every request gets this answer; ``outcome`` None: one without a message."""
    p = Play(learnt)
    p.s.values.update(settings)
    if outcome is not None:
        p.answer = lambda reads: Play.answer(p, True) if reads else p.e.answer(outcome)
    return p


@pytest.mark.parametrize("learnt,picture", [((RESULT,), chat), ((), no_line)], ids=["entry line", "never learnt"])
@pytest.mark.parametrize("outcome", REFUSED, ids=KINDS)
def test_the_same_chat_is_not_paid_for_again_and_again(outcome, learnt, picture):
    p, img = answering(outcome, learnt), picture(3)
    while p.t < 600:                                 # ten minutes, a look every 2 s
        p.look(img)
        p.t += 1.5
    assert len(p.worker.sent) == 2 and p.e.status == "error" and p.e.error == outcome.kind
    assert p.s.requests_today("2026-12-26") == 2


@pytest.mark.parametrize("every", [4, 20])
def test_a_chat_that_goes_on_costs_no_more_than_with_empty_answers(every):
    sent, waits = [], []
    for outcome in (None, REFUSED[0]):
        p = answering(outcome, daily_cap=40)         # few requests a day: the long pauses count too
        for k in range(300 // every):
            p.look(chat(1 + k % 7, seed=k // 7), every)
            waits.append(p.e._not_before)
            p.t += every                             # 7.5 minutes in all
        sent.append(len(p.worker.sent))
    assert sent[0] == sent[1] < 40 and waits[:len(waits) // 2] == waits[len(waits) // 2:]


@pytest.mark.parametrize("outcome", REFUSED, ids=KINDS)
def test_the_pause_grows_with_each_in_a_row_and_a_message_read_ends_that(outcome):
    p = answering(outcome, (), daily_cap=10)         # no entry line: that one would end it too
    waits = []
    for _ in range(6):
        p.e.answer(outcome)
        waits.append(p.e._not_before - p.t)
    assert waits == [15.0, 30.0, 60.0, 120.0, 240.0, 300.0]
    p.t += 300
    assert p.look(no_line(2), 3, reads=True) == 1 and p.e._empty == 0
    p.e.settings["daily_cap"] = 5000
    p.e.answer(outcome)
    assert p.e._not_before - p.t == en.EMPTY_WAIT_S


@pytest.mark.parametrize("outcome", REFUSED, ids=KINDS)
def test_a_message_that_comes_in_the_pause_is_sent_when_it_ends(outcome):
    p = answering(outcome, ())
    assert p.look(no_line(2), 3) == 1
    until = p.e._not_before
    assert p.look(no_line(3), 6) == 0
    img = scene(5).astype(np.uint8)                  # gone again before the pause ends
    while p.t < until + 1:
        p.look(img)
    assert len(p.worker.sent) == 2 and p.t - until <= 1.5
    assert shown_in(p.worker.sent[1], np.asarray(en.enlarge(no_line(3), en.AGAIN_SCALE)), (60, 230))


def test_a_message_that_waits_behind_a_refused_one_is_kept():
    p = answering(None)
    p.answer = lambda reads: None
    p.look(chat(3), 3)
    p.worker.busy = True
    p.look(chat(4), 6)
    p.worker.busy = False
    p.e.answer(REFUSED[0])
    p.look(chat(0), 60)                              # the chat closes at once
    assert len(p.worker.sent) == 2 and p.worker.sent[1].shape[:2] == (814, 1212)


@pytest.mark.parametrize("outcome", REFUSED, ids=KINDS)
def test_another_area_starts_without_the_pause(outcome):
    p = answering(outcome, ())
    assert p.look(no_line(1), 3) == 1 and p.e._not_before > p.t
    p.e.new_area()
    assert p.e._empty == 0 and p.look(no_line(2), 6, reads=True) == 1


@pytest.mark.parametrize("outcome", REFUSED, ids=KINDS)
def test_an_answer_about_the_area_before_makes_the_new_one_not_wait(outcome):
    p = answering(None)
    p.answer = lambda reads: None
    p.look(chat(1), 3)
    p.e.new_area()
    p.e.answer(outcome)
    assert p.e._empty == 0 and p.e._not_before <= p.t and p.e.status == "watching"
    assert p.s.requests_today("2026-12-26") == 1


@pytest.mark.parametrize("outcome", REFUSED, ids=KINDS)
def test_another_service_gets_the_chat_at_once_the_same_one_does_not(outcome):
    p = answering(outcome)
    p.look(chat(3), 40)
    assert len(p.worker.sent) == 2
    p.e.starting(p.worker)                           # other settings, the same service
    assert p.look(chat(3), 40) == 0 and p.e._empty == 2
    p.s["service"] = next(s for s in ("gemini", "openai", "claude") if s != p.s["service"])
    p.e.starting(p.worker)
    assert p.e._empty == 0 and p.look(chat(3), 6, reads=True) == 1


@pytest.mark.parametrize("kind,wait", [("net", en.ERROR_WAIT_S), ("server", en.ERROR_WAIT_S), ("quota", en.QUOTA_WAIT_S),
                                       ("credit", en.QUOTA_WAIT_S)])
def test_answers_nobody_charged_for_wait_as_before(kind, wait):
    p = answering(TranslateError(kind))
    p.look(chat(3), 3)
    for _ in range(3):
        sent = len(p.worker.sent)
        assert p.e._not_before - p.t == pytest.approx(wait, abs=0.5)         # never longer
        while len(p.worker.sent) == sent:
            p.look(chat(3))
    assert p.e._empty == 0 and p.s.requests_today("2026-12-26") == 0


def test_one_request_at_a_time_also_after_a_refused_one():
    p = answering(None)
    p.answer = lambda reads: None
    p.look(chat(3), 3)
    p.e.answer(REFUSED[0])
    p.look(chat(3), 3)
    assert len(p.worker.sent) == 2                   # the second look, its answer still open
    p.t += 400
    assert p.look(chat(5), 20) == 0


@pytest.mark.parametrize("before", [0, 8], ids=["the first", "many before"])
@pytest.mark.parametrize("outcome", [None, *REFUSED], ids=["empty", *KINDS])
def test_the_pause_ends_as_soon_as_a_message_was_read(outcome, before):
    """The second look did not wait for its end and read the chat: the next message goes out after the usual gap."""
    p = answering(outcome, daily_cap=20)
    p.e._empty, p.e._wasted = before, ("2026-12-26", before)
    assert p.look(chat(2), 3) == 1
    until = p.e._not_before
    assert p.look(chat(2), 6, reads=True) == 1 and p.t < until - 5
    p.look(chat(2), 4)
    shown = p.t
    assert p.look(chat(3), 6, reads=True) == 1 and p.t - shown <= 3 and p.e._empty == 0


@pytest.mark.parametrize("kind", ["quota", "credit", "net"])
def test_a_message_that_was_read_ends_no_other_pause(kind):
    p = answering(REFUSED[0])
    p.look(chat(2), 3)
    p.e.answer(TranslateError(kind))
    until = p.e._not_before
    p.e.answer(message())
    assert p.e._not_before == until > p.t


def message():
    from fogtranslate.lines import ChatLine
    from fogtranslate.translate import Result
    return Result([ChatLine("Meg", "hola", "es", "hallo", True)], 0.01)


# ------------------------------------------------------------- FTR-0030: a message in the pause after an empty answer
def words(img, count=1, row=0):
    """Bright writing in the entry line, as wide as its grey words or what somebody types."""
    img = img.copy()
    write(img, RESULT[2] + 18, RESULT[0] + 65, count, 4242 + row)
    return img


def few(n=1):
    """The open chat with a little writing that is no message, beside its entry line."""
    img = chat(0)
    write(img, 34, 105, 2, 600 + n)
    return img


@pytest.mark.parametrize("learnt", [(), (RESULT,)], ids=["never learnt", "learnt"])
def test_a_message_beside_the_entry_line_does_not_wait_for_the_pause(learnt):
    """The line was there all the time, and the text before it had its two looks: nothing else ends the pause."""
    p = Play(learnt)
    assert p.look(few(), 10) == 2 and p.e._not_before - p.t > 10
    assert p.look(chat(3), 4, reads=True) == 1
    assert p.e._empty == 0 and p.look(chat(4), 6, reads=True) == 1


def test_after_one_that_went_early_in_vain_a_much_longer_text_still_does():
    p = Play()
    assert p.look(few(), 10) == 2
    assert p.look(few(2), 6) == 1                    # another little text: early, and in vain
    assert p.look(few(3), 6) == 0                    # … the next one of that size waits
    assert p.look(chat(4), 4, reads=True) == 1


def test_a_message_that_joins_unread_text_goes_early_too():
    """That text waits for its second look at the end of the pause; the message below it takes it along."""
    p = Play()
    assert p.look(few(), 10) == 2
    img = few(2)
    assert p.look(img, 6) == 1 and p.e._unread is not None
    for n in range(4):
        write(img, 94 + 30 * n, 105, 6, 800 + n)
    assert p.look(img, 4, reads=True) == 1 and p.worker.sent[-1].shape[0] == 814


def test_only_a_message_beside_the_line_goes_early():
    p = Play()
    p.look(round_picture(1), 3)
    assert p.look(no_line(4), 20) == 0               # without the line it may be a picture of the game
    p = Play()
    p.look(few(), 10)
    p.e.answer(TranslateError("quota"))              # a reached limit is another pause
    assert p.look(chat(3), 20) == 0


def test_what_went_early_is_made_up_for_by_a_longer_pause():
    p = Play()
    p.look(few(), 10)
    end = p.e._not_before
    assert p.look(few(2), 3) == 1
    assert p.e._not_before == end + en.EMPTY_SOON_S


def test_the_words_in_the_entry_line_alone_are_not_sent():
    p = Play()
    p.e.new_area()
    for n in range(4):                               # somebody types
        assert p.look(words(chat(0), 1 + n, n), 5) == 0
    assert p.e.chat_seen and p.e._empty == 0
    assert p.look(words(chat(2), 4, 9), 4, reads=True) == 1 and p.places


def test_a_message_below_a_wrong_line_is_sent():
    """Something dark above the messages looks like the line: what stands outside it counts wherever it is."""
    p = Play()
    img = scene(1)
    img[60:114, 81:535] *= 0.1
    for n in range(3):
        write(img, 170 + 30 * n, 105, 6, 1000 + n)
    img = img.astype(np.uint8)
    p.look(img, 1)
    p.e._spot = (81, 535, 60, 114)
    assert p.look(img, 4, reads=True) == 1


def test_what_is_no_chat_costs_as_much_as_before(monkeypatch):
    """Never learnt, no line: 11 requests in these five minutes, as before FTR-0030."""
    p = Play()
    monkeypatch.setattr(field, "find", lambda *a: None)
    assert sum(p.look(round_picture(k), 4) for k in range(150)) == 11


@pytest.mark.parametrize("learnt", [(), (RESULT,)], ids=["never learnt", "learnt"])
def test_text_beside_a_line_that_is_never_a_message_costs_no_more(learnt):
    """Something looks like the line for good, and the text beside it changes all the time: 11 requests, as before."""
    p = Play(learnt)
    p.look(chat(3, seed=99), 2)
    n = sum(p.look(chat(1 + k % 7, seed=k), 4) for k in range(150))
    assert n == 11, n
