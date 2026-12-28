"""1.0: no request without the chat. All pictures here are made up – none is taken from a recording or a screenshot."""
import json
import urllib.request
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from fogtranslate import engine as en
from fogtranslate import field, relupdate, update
from fogtranslate.config import Settings
from fogtranslate.engine import Engine
from fogtranslate.lines import ChatLine
from fogtranslate.translate import Result

WINDOW = (3440, 1440)
AREA = (2719, 775, 606, 407)                       # reaches over the edge of the 16:9 picture (x = 3000)
GAME = SimpleNamespace(client=(0, 0) + WINDOW, minimized=False)
FLAT = SimpleNamespace(client=(0, 0, 2560, 1440), minimized=False)       # a 16:9 screen
FREE = lambda game, box: True                      # noqa: E731
RESULT, LOBBY = (81, 535, 318, 372), (81, 535, 290, 346)
GAP = 281                                          # 3000 − 2719: from here on black in a match


def scene(seed=1, level=60, h=407, w=606):
    """A soft picture behind everything (no sharp edges, so nothing like text)."""
    rng = np.random.default_rng(seed)
    g = rng.uniform(0.6, 1.4, (h // 40 + 2, w // 40 + 2))
    y, x = np.linspace(0, g.shape[0] - 1.001, h), np.linspace(0, g.shape[1] - 1.001, w)
    yi, xi = y.astype(int), x.astype(int)
    fy, fx = (y - yi)[:, None], (x - xi)[None]
    up = g[yi][:, xi] * (1 - fx) + g[yi][:, xi + 1] * fx
    down = g[yi + 1][:, xi] * (1 - fx) + g[yi + 1][:, xi + 1] * fx
    return np.repeat(((up * (1 - fy) + down * fy) * level)[..., None], 3, axis=2)


def write(img, y, x0, words, seed, level=230):
    """A line of "writing": small upright strokes, different for every seed."""
    rng = np.random.default_rng(seed)
    x = x0
    for _ in range(words * 5):
        top = y + int(rng.integers(0, 7))
        img[top:y + 18, x:x + 2] = level
        if rng.random() < 0.6:
            img[top:top + 2, x:x + 6] = level
        x += 8 + 6 * (rng.random() < 0.2)


def chat(lines=0, place=RESULT, level=60, seed=1, card=False):
    """The open chat: panel, near-black entry line with grey text, ``lines`` messages."""
    x0, x1, top, bottom = place
    img = scene(seed, level)
    img[max(0, bottom - 343):top, x0:x1] *= 0.42
    img[top:bottom, x0:x1] *= 0.10
    write(img, top + 18, x0 + 65, 2, 99, level=90)
    for n in range(lines):
        write(img, 34 + 30 * n, x0 + 24, 6, 1000 + n)
    if card:                                       # another program's card over the right half of the line
        img[top - 90:bottom + 6, x0 + 250:] = 28
        write(img, top + 12, x0 + 270, 4, 5)
    return img.astype(np.uint8)


def match(seed=1, black=True, level=70):
    """A match: the picture up to the edge, black beside it; bright perk symbols that look like written lines."""
    img = scene(seed, level) * 0.5
    for n in range(4):
        write(img, 230 + 34 * n, 20, 5, seed * 50 + n)
    if black:
        img[:, GAP:] = 0
    return img.astype(np.uint8)


class FakeWorker:
    busy = False

    def __init__(self):
        self.sent = []

    def submit(self, img):
        self.sent.append(img)
        return True


class Play:
    """An engine whose clock runs half a second per look; every request is answered at the next look."""

    def __init__(self, learnt=(), game=GAME, area=AREA):
        self.game, self.t = game, 0.0
        s = Settings()
        w, h = game.client[2:]
        s["region"] = [area[0] / w, area[1] / h, area[2] / w, area[3] / h]
        s["daily_cap"] = 5000
        if learnt:
            s["chat_field"] = {"area": field.area_key(s["region"], (w, h)), "places": [list(p) for p in learnt]}
        self.s, self.worker = s, FakeWorker()
        self.e = Engine(s, self.worker, clock=lambda: self.t, now=lambda: datetime(2026, 12, 26, 20, 0))

    def look(self, img, times=1, reads=False):
        """How many requests went out over these looks; ``reads``: the service finds a new message in each."""
        before = len(self.worker.sent)
        for _ in range(times):
            n = len(self.worker.sent)
            self.e.look(self.game, True, lambda box: img, FREE)
            self.t += 0.5
            if len(self.worker.sent) > n:
                self.answer(reads)
        return len(self.worker.sent) - before

    def answer(self, reads):
        lines = [ChatLine("Meg", f"message {self.t}", "en", "x", True)] if reads else []
        self.e.answer(Result(lines=lines, cost_usd=0.0))

    @property
    def places(self):
        stored = self.s["chat_field"]
        return [tuple(p) for p in stored["places"]] if stored else []


# ---------------------------------------------------------------- the two signs
@pytest.mark.parametrize("place", [RESULT, LOBBY])
@pytest.mark.parametrize("level", [16, 60, 170])            # a dark, a usual and a bright lobby
@pytest.mark.parametrize("card", [False, True])
def test_the_entry_line_is_found_where_it_is(place, level, card):
    img = chat(2, place, level, card=card)
    got = field.find(img, 1440)
    assert got is not None and field.same(got, place), got
    assert field.there(img, place) and field.find(img, 1440, 54) is not None
    other = LOBBY if place == RESULT else RESULT
    assert not field.there(img, other)


@pytest.mark.filterwarnings("error")
@pytest.mark.parametrize("cut", range(0, 14))
def test_a_line_at_the_edge_of_the_area_is_no_place_and_no_warning(cut):
    """The area ends with the line or just below (above) it: nothing is left to compare the line with."""
    top, bottom = RESULT[2:]
    for img in (chat(2)[:bottom + cut], chat(2)[top - cut:]):
        for height in (None, bottom - top):
            got = field.find(img, 1440, height)
            assert got is None or field.there(img, got)
    for img in (chat(2)[:bottom + cut], chat(2)[top - cut:]):
        small = field.grey(img[:, :604]).reshape(len(img), 151, 4).mean(axis=2)
        at = top if len(img) == bottom + cut else cut
        got = field._exact(small, 20, 112, at, bottom - top)
        assert got is None or field.there(img, got)


def test_a_closed_chat_or_a_match_has_no_entry_line():
    for seed in range(1, 8):
        for level in (16, 60, 170):
            img = scene(seed, level).astype(np.uint8)
            assert field.find(img, 1440) is None and not field.there(img, RESULT)
            assert field.find(match(seed), 1440) is None


def test_the_black_strip_beside_the_picture():
    strips = field.gap_strip(AREA, WINDOW)
    assert strips == ((285, 303), (259, 277))
    assert field.gap_black(match(), strips)
    assert not field.gap_black(match(black=False), strips) and not field.gap_black(chat(1), strips)
    assert not field.gap_black(chat(0, level=16), strips)                    # a dark lobby is not black
    assert not field.gap_black(np.zeros((407, 606, 3), np.uint8), strips)    # all black says nothing
    with_card = match()
    with_card[40:200, 330:] = 90                                             # another program's card in the bar
    assert field.gap_black(with_card, strips)
    left = field.gap_strip((3440 - AREA[0] - AREA[2],) + AREA[1:], WINDOW)   # the same area on the left side
    assert left == ((303, 321), (329, 347))
    assert field.gap_strip(AREA, (2560, 1440)) is None                       # 16:9: there is no bar
    assert field.gap_strip((3100, 775, 300, 407), WINDOW) is None            # the area does not reach the edge


# ---------------------------------------------------------------- never blind
def test_as_long_as_no_line_was_learnt_everything_but_the_gap_is_as_before():
    p = Play()
    assert p.look(match(1, black=False), 3) == 1                # no gap, never learnt: sent, as in 0.16
    assert p.places == []                                       # nothing was read, nothing learnt
    p = Play()
    assert sum(p.look(match(seed), 4) for seed in range(1, 12)) == 0          # the gap: a match
    assert not p.e.chat_seen


def test_a_chat_without_an_entry_line_is_still_read():
    """Another screen, an area that ends above the line: never found, so never held back."""
    p = Play()
    for n in range(1, 6):
        img = chat(n)
        img[RESULT[2] - 20:] = 30                               # no line anywhere
        assert p.look(img, 6, reads=True) == 1, n
    assert p.places == []


def test_the_line_is_learnt_when_a_message_was_read_and_only_then():
    p = Play()
    assert p.look(chat(1), 3, reads=False) == 1 and p.places == []
    p.t += 60
    assert p.look(chat(2), 3, reads=True) == 1
    assert len(p.places) == 1 and field.same(p.places[0], RESULT)
    assert sum(p.look(match(seed, black=False), 4) for seed in range(1, 12)) == 0   # from now on: only with the line
    assert p.look(chat(3), 3, reads=True) == 1


def test_every_new_line_is_sent_at_a_learnt_place_and_an_empty_chat_is_not():
    for place, level in ((RESULT, 60), (LOBBY, 16), (LOBBY, 120)):      # usual, dark, bright
        p = Play([place])
        assert p.look(chat(0, place, level), 6) == 0
        for n in range(1, 6):
            assert p.look(chat(n, place, level), 5, reads=True) == 1, (place, level, n)


def test_the_picture_behind_the_chat_does_not_count():
    """Something with sharp edges beside the panel changes all the time: only the panel's text is compared."""
    p = Play([RESULT])
    assert p.look(chat(2), 5, reads=True) == 1
    for seed in range(1, 10):
        img = chat(2)
        write(img, 100, 540, 1, seed)
        write(img, 384, 100, 7, seed)
        assert p.look(img, 3) == 0


def test_the_second_place_is_learnt_too():
    """Lobby and result screen show the line at different heights."""
    p = Play([RESULT])
    assert p.look(chat(1, LOBBY), 4, reads=True) == 1
    assert len(p.places) == 2 and field.same(p.places[1], LOBBY) and field.same(p.places[0], RESULT)
    assert p.look(chat(2, LOBBY), 4, reads=True) == 1 and p.look(chat(3, RESULT), 4, reads=True) == 1
    assert len(p.places) == 2


def test_a_message_that_was_there_before_the_line_is_not_lost():
    """The chat fades in: its text is held back at first, then the line shows and the same text goes out."""
    p = Play([LOBBY])
    early = chat(2, LOBBY)
    early[LOBBY[2] - 4:] = 40
    assert p.look(early, 6) == 0
    assert p.look(chat(2, LOBBY), 2, reads=True) == 1


def test_a_known_place_across_the_black_strip_cannot_be_the_chat(monkeypatch):
    p = Play([RESULT])
    monkeypatch.setattr(field, "there", lambda img, place: True)              # the picture happens to fit
    assert sum(p.look(match(seed), 4) for seed in range(1, 12)) == 0


def test_menus_in_16_9_beside_black_bars_keep_their_chat():
    """A screen that shows the menus beside black bars as well: the line inside the picture is found all the same."""
    area = (2419, 775, 606, 407)                                # the picture ends at 581
    p = Play(area=area)

    def shown(n):
        img = chat(n)
        img[:, 581:] = 0
        return img
    assert field.gap_black(shown(1), field.gap_strip(area, WINDOW))
    assert p.look(shown(1), 14, reads=True) == 1 and len(p.places) == 1
    assert p.look(shown(2), 3, reads=True) == 1                 # learnt: at once


# ---------------------------------------------------------------- start over, way back, pause
def test_another_area_or_window_size_starts_over():
    p = Play([RESULT])
    r = list(p.s["region"])
    p.s["region"] = [r[0], r[1] - 0.01, r[2], r[3]]
    assert p.look(match(1, black=False), 3) == 1
    p = Play([RESULT])
    p.game = SimpleNamespace(client=(0, 0, 3440, 1400), minimized=False)
    assert p.look(match(1, black=False), 3) == 1


def test_the_way_back_when_the_chat_has_moved(monkeypatch):
    """A learnt place that is no longer true and a line that is never found: after ``LOST_S`` with text one request
    goes out, then one every ``LOST_AGAIN_S``; the first that reads a message ends the holding back."""
    monkeypatch.setattr(field, "find", lambda *a: None)
    monkeypatch.setattr(en, "LOST_S", 90.0)                     # a tenth, for a quick test
    monkeypatch.setattr(en, "LOST_AGAIN_S", 30.0)
    pictures = [match(1 + n, black=False) for n in range(20)]
    p = Play([(20, 474, 200, 254)], game=FLAT)
    at = []
    for n in range(400):                                        # 200 s, something new every 2 s
        if p.look(pictures[n // 4 % 20]):
            at.append(p.t)
    assert len(at) == 4 and en.LOST_S <= at[0] <= en.LOST_S + 10
    assert all(en.LOST_AGAIN_S <= b - a <= en.LOST_AGAIN_S + 10 for a, b in zip(at, at[1:]))
    p.look(match(50, black=False), int(2 * en.LOST_AGAIN_S) + 8, reads=True)
    assert p.places == []                                       # the old place no longer counts …
    assert p.look(match(51, black=False), 8) == 1               # … and everything is as before


def test_the_line_shows_now_and_then_so_there_is_no_try_without_it(monkeypatch):
    monkeypatch.setattr(en, "LOST_S", 90.0)
    p = Play([RESULT], game=FLAT)
    for _ in range(4):
        assert p.look(match(3, black=False), 120) == 0          # a minute each
        p.look(chat(0), 2)


@pytest.mark.parametrize("learnt", [[RESULT], []])
def test_the_pause_after_empty_answers_ends_when_the_line_comes_up(learnt):
    p = Play(learnt)
    p.look(match(1), 3)
    p.e._empty, p.e._empty_at = 6, p.t                          # many answers without a message before
    p.e._not_before = p.t + 300
    assert p.look(chat(1), 4, reads=True) == 1


def test_a_pause_after_an_error_or_a_reached_limit_stays():
    p = Play([RESULT])
    p.look(match(1), 3)
    p.e._not_before = p.t + 60                                  # QUOTA_WAIT_S: _empty_at is not set
    assert p.look(chat(1), 10) == 0


# ---------------------------------------------------------------- FTR-0028: text held back for want of the line
ELSEWHERE = (81, 535, 180, 234)                    # a learnt place where the line is not


def cut_off(lines, seed=1, **kw):
    """The area ends with the entry line, which cannot be found there."""
    img = chat(lines, seed=seed, **kw)
    img[RESULT[2] - 4:] = 40
    return img


def menu(n, black=False):
    """A screen without a chat that stands still: written lines, no entry line."""
    img = chat(0, seed=n)
    img[RESULT[2] - 4:] = 40
    for k in range(4):
        write(img, 40 + 40 * k, 20, 5, 7000 + 50 * n + k)
    if black:
        img[:, GAP:] = 0
    return img


def test_marking_the_area_again_forgets_where_the_line_was():
    p = Play([ELSEWHERE])
    assert p.look(cut_off(2), 6) == 0                           # held back
    p.e.new_area(list(p.s["region"]))                           # the very same box: "Save" without a new one
    assert p.places == []
    assert p.look(cut_off(2), 3, reads=True) == 1               # at once


def test_marking_the_area_again_searches_the_line_anew():
    """What a search had met before does not count either, though it still looks like the line."""
    old = (81, 535, 96, 150)
    p = Play()
    img = chat(0)
    img[96:150, 81:330] = 6                                     # something dark in the picture
    for n in range(3):
        write(img, 190 + 30 * n, 105, 6, 1000 + n)
    p.look(chat(0), 1)
    p.e._spot = old
    assert field.there(img, old)
    p.e.new_area(list(p.s["region"]))
    assert p.look(img, 3, reads=True) == 1
    assert len(p.places) == 1 and field.same(p.places[0], RESULT)


def test_steady_text_goes_out_without_the_line():
    p = Play([ELSEWHERE])
    assert p.look(cut_off(3), 8, reads=True) == 0               # it may still be fading in
    assert p.look(cut_off(3), 6, reads=True) == 1
    assert p.t <= 7 and p.places == []                           # something was read: the old place no longer counts
    assert p.look(cut_off(4), 3, reads=True) == 1               # from now on at once


def test_text_that_changes_or_none_at_all_is_not_steady():
    p = Play([ELSEWHERE])
    assert sum(p.look(menu(n), 6) for n in range(12)) == 0      # another one every three seconds
    p = Play([ELSEWHERE])
    assert p.look(cut_off(0), 200) == 0


@pytest.mark.parametrize("card", [0, 100])
def test_steady_text_in_a_match_never_goes_out(card):
    """Perk symbols stand still too. Also with another program's card over part of the strip beside the picture."""
    p = Play([ELSEWHERE])
    img = menu(1, black=True)
    if card:
        img[:card, GAP:] = 28
        assert not field.gap_black(img, field.gap_strip(AREA, WINDOW))
    assert p.look(img, 200) == 0


def beside(rows, more=0):
    """A match with another program's card over so many rows of the strip beside the picture (and ``more`` pixels)."""
    img = menu(1, black=True)
    (x0, x1), _inside = field.gap_strip(AREA, WINDOW)
    img[:rows, x0:x1] = 28
    img[rows, x0:x0 + more] = 28
    return img


def test_the_strip_must_be_lit_all_the_time():
    """A card that grows for one look: the seconds before, when it covered little, do not count."""
    p = Play([ELSEWHERE])
    strips = field.gap_strip(AREA, WINDOW)
    assert not field.gap_black(beside(100), strips) and field.gap_lit(beside(204), strips)
    for _ in range(5):
        assert p.look(beside(100), 20) == 0
        assert p.look(beside(204), 1) == 0


def test_a_strip_lit_by_exactly_half_is_not_lit():
    img, strips = beside(203, 9), field.gap_strip(AREA, WINDOW)
    x0, x1 = strips[0]
    assert np.count_nonzero(img[:, x0:x1, 0]) * 2 == img.shape[0] * (x1 - x0)
    assert not field.gap_lit(img, strips)
    assert Play([ELSEWHERE]).look(img, 100) == 0


@pytest.mark.parametrize("between", ["blank", "scene", "covered", "no game", "background", "window", "line", "stopped"])
def test_the_steady_time_starts_over_after_an_interruption(between):
    p = Play([ELSEWHERE])
    if between == "line":
        p = Play([ELSEWHERE, RESULT])
    game = SimpleNamespace(client=GAME.client, minimized=False, hwnd=1)
    p.game = game
    img = cut_off(2)
    assert p.look(img, 8) == 0                                  # 3.5 seconds
    if between == "blank":
        p.look(cut_off(0), 20)
    elif between == "scene":
        noise = np.random.default_rng(3).integers(0, 2, img.shape[:2] + (1,)) * np.array([230] * 3)
        assert p.look(noise.astype(np.uint8), 20) == 0 and not p.e.gate.stats["chat"]
    elif between == "line":
        p.look(chat(0), 20)
    elif between == "window":
        p.game = SimpleNamespace(client=GAME.client, minimized=False, hwnd=2)
    elif between == "stopped":
        p.t += 10
        p.e.starting(p.worker)
    else:
        p.s["read_background"] = between != "background"
        for _ in range(20):
            p.e.look(None if between == "no game" else game, between != "background", lambda box: img,
                     lambda *a: between != "covered")
            p.t += 0.5
        p.s["read_background"] = True
    assert p.look(img, 8) == 0
    assert p.look(img, 2) == 1


def test_a_match_that_cannot_be_told_from_a_menu_waits_as_before():
    """A dark picture beside the black strip, and a 16:9 screen without one."""
    p = Play([ELSEWHERE])
    img = menu(1, black=True)
    img[:, GAP - 30:] = 0
    assert not field.gap_black(img, field.gap_strip(AREA, WINDOW)) and p.look(img, 200) == 0
    p = Play([ELSEWHERE], game=FLAT, area=(1800, 775, 606, 407))
    assert p.look(menu(1), 200) == 0


def test_the_strip_of_a_lobby_is_lit():
    for level in (30, 60, 170):                                 # a darker one waits as before
        for seed in range(5):
            assert field.gap_lit(chat(3, LOBBY, level, seed), field.gap_strip(AREA, WINDOW)), (level, seed)


def test_text_held_back_before_a_match_starts_over_after_it():
    p = Play([ELSEWHERE])
    assert p.look(cut_off(2), 7) == 0
    assert p.look(menu(1, black=True), 20) == 0
    assert p.look(cut_off(2), 7) == 0


def test_a_screen_without_a_chat_that_stands_still_costs_two_requests():
    """Nothing is read in it: once, and the second look every such text has (FTR-0018) – then never again."""
    p = Play([ELSEWHERE])
    assert p.look(menu(1), 720) == 2                            # six minutes
    assert p.places == [ELSEWHERE]


def test_menus_that_change_all_the_time_are_bounded(monkeypatch):
    """Each is another text. They go out at most every ``STEADY_AGAIN_S``, and once a share of the daily limit was wasted
    the pause after empty answers grows to ``EMPTY_MAX_S``."""
    monkeypatch.setattr(field, "find", lambda *a: None)         # (there is none; the search only takes time)
    p = Play([ELSEWHERE])
    p.s["daily_cap"] = 16                                       # a quarter: 4
    screens, at = [menu(n) for n in range(7)], []
    for n in range(150):                                        # another one every 10 s: 25 minutes
        for _ in range(20):
            if p.look(screens[n % 7], 1):
                at.append(p.t)
    gaps = [b - a for a, b in zip(at, at[1:])]
    assert min(gaps) >= 30.0 and len(at) > 4
    assert min(gaps[5:]) >= en.EMPTY_MAX_S and len(at) <= 5 + 1500 / en.EMPTY_MAX_S


def test_the_daily_limit_and_the_pauses_hold_for_steady_text():
    p = Play([ELSEWHERE])
    p.s["daily_cap"] = 10
    p.s.values["requests"] = {}
    for _ in range(10):
        p.s.count_request("2026-12-26", "2026-12", 0.0)
    assert p.look(cut_off(2), 100) == 0 and p.e.status == "cap" and not p.e._probing
    p = Play([ELSEWHERE])
    p.e._not_before = 60.0                                      # a limit of the service, an error
    assert p.look(cut_off(2), 119) == 0 and p.look(cut_off(2), 4, reads=True) == 1
    p = Play([ELSEWHERE])
    p.e._empty, p.e._empty_at, p.e._not_before = 3, 0.0, 60.0   # empty answers
    assert p.look(cut_off(2), 119) == 0 and p.look(cut_off(2), 4, reads=True) == 1
    p = Play([ELSEWHERE])
    p.s["min_gap_s"], p.e._last_request = 20.0, 0.0
    assert p.look(cut_off(2), 39) == 0 and p.look(cut_off(2), 4, reads=True) == 1


# ---------------------------------------------------------------- what is kept
def test_only_numbers_are_kept():
    p = Play()
    p.look(chat(1), 3, reads=True)
    p.s.save()
    with open(p.s.path, encoding="utf-8") as fh:
        stored = json.load(fh)["chat_field"]
    assert set(stored) == {"area", "places"} and all(isinstance(v, (int, float)) for v in stored["area"])
    assert all(isinstance(v, int) for place in stored["places"] for v in place)
    assert Settings()["chat_field"] == stored


@pytest.mark.parametrize("odd", [None, 5, "x", [], {}, {"area": 1}, {"area": None, "places": [[1, 2, 3, 4]]},
                                 {"places": "abcd"}, {"places": [[1, 2]]}, {"places": [["a", 1, 2, 3]]},
                                 {"places": [[90, 10, 50, 100], [1, 9, 100, 50], [-4, 9, 1, 60]]}])
def test_an_odd_entry_in_the_settings_counts_as_nothing_learnt(odd):
    key = [0.5, 0.5, 0.2, 0.3, 3440, 1440]
    if isinstance(odd, dict) and "area" not in odd:
        odd = {"area": key, **odd}
    assert field.places(odd, key) == []


# ---------------------------------------------------------------- 1.0 is newer than 0.16
def test_an_installed_0_16_finds_1_0():
    name = "FogTranslate-Setup-1.0.exe"
    base = relupdate.DOWNLOAD_PREFIX + "v1.0/"
    release = {"tag_name": "v1.0", "draft": False, "prerelease": False,
               "assets": [{"name": n, "browser_download_url": base + n, "size": 1000} for n in (name, name + ".sha256")]}

    class Opener:
        def open(self, req: urllib.request.Request, timeout=None):
            import io
            return io.BytesIO(json.dumps(release).encode())
    assert relupdate.check("0.16", Opener())[0] == "available"
    assert relupdate.check("1.0", Opener())[0] == "current"
    assert update._check_zip(lambda: '__version__ = "1.0"\n').state in ("newer", "current")
    assert update.version_tuple("0.16") < update.version_tuple("1.0")
