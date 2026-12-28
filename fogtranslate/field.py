"""Pure: is the chat open in the marked area? (1.0)

Text-like edges alone were not enough: in a match the perk icons beside the chat's place looked like lines of text
(measured on 24 recorded matches: 340 requests, none with a message). Two things tell the chat apart:

* **the gap** – on a screen wider than 16:9 a match is drawn 16:9 in the middle; the strip right beside that picture is
  black over the whole height. Lobby and result screen fill the window. Only a narrow strip counts: other programs put
  their cards into the black bar.
* **the entry line** – the chat's "Enter text…" bar: much darker than the panel above and the picture below it, about
  eight times as wide as high. It is compared by ratio, not by level – behind a bright lobby it is as light as the panel
  is in a dark one. The place is searched, never assumed: it differs between lobby and result screen.

A place is four numbers in pixels of the area: (x0, x1, top, bottom) of the entry line. No picture is kept.
"""
from __future__ import annotations

import numpy as np

from .change import grey

GAP_NEAR, GAP_FAR = 4 / 1440, 22 / 1440      # the strip beside the 16:9 picture (share of the window's height)
GAP_LEVEL = 6                # brightest channel of a pixel that still counts as black (a recording is never exactly 0)
GAP_LIT = 0.08               # this share of the strip may be lit (the edge of a card); a dark lobby: 0.79 and more
GAP_OPEN = 0.5               # … and from this share on it is taken for no match at all: the card of another program covers less
RATIO, STEP = 1.3, 1.0       # above and below are lighter than the line: > line · RATIO + STEP
LINE_MAX = 30.0              # the line itself is dark, even in front of a bright lobby (11)
LEFT = 0.45                  # a known place is checked by its left part – a card may lie over the right one
SHARE = 0.75                 # … and this share of its columns must be lighter above, and below
WIDE = 8.3                   # the line is this many times as wide as high
TALL = 5.45                  # the messages' panel above the line, in heights of the line
LINE_H = 0.0375              # height of the line as a share of the window's height (54 of 1440) …
LINE_RANGE = (0.6, 1.5)      # … searched from/to this multiple of it (other interface scales)
MAX_SPOTS = 6                # candidates looked at closely in one search
COL = 4                      # columns are averaged by this many pixels for the search


def gap_strip(area, window) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """Columns (from, to) of the marked area right beside the 16:9 picture, and the same number just inside the
    picture; None when the window is not wider than 16:9 or the area does not reach over both. ``area`` (x, y, w, h) and ``window`` (w, h) in pixels."""
    w, h = window
    side = (w - h * 16 / 9) / 2
    far = GAP_FAR * h
    if side < 2 * far:
        return None
    near = GAP_NEAR * h
    for edge, out in ((w - side, 1), (side, -1)):
        strips = []
        for s in (out, -out):                                  # outside the picture, inside it
            a, b = sorted((edge + s * near - area[0], edge + s * far - area[0]))
            strips.append((round(a), round(b)))
        if all(a >= 0 and b <= area[2] and b > a for a, b in strips):
            return strips[0], strips[1]
    return None


def gap_black(img: np.ndarray, strips) -> bool:
    """Whether the 16:9 picture of a match ends here: black beside it, something to see inside. All black says nothing."""
    if strips is None:
        return False

    def lit(strip):
        part = img[:, strip[0]:strip[1], :3].max(axis=2) > GAP_LEVEL
        return np.count_nonzero(part) > GAP_LIT * part.size
    return not lit(strips[0]) and bool(lit(strips[1]))


def gap_lit(img: np.ndarray, strips) -> bool:
    """Whether most of the strip beside the 16:9 picture shows something: no match. False when that cannot be told."""
    if strips is None:
        return False
    part = img[:, strips[0][0]:strips[0][1], :3].max(axis=2) > GAP_LEVEL
    return bool(np.count_nonzero(part) >= GAP_OPEN * part.size)


def across(place, strips) -> bool:
    """Whether the line would lie across the strip beside the picture – it cannot while that strip is black."""
    return strips is not None and place[0] < strips[0][1] and strips[0][0] < place[1]


def _lighter(around, line):
    return around > line * RATIO + STEP


def there(img: np.ndarray, place) -> bool:
    """Whether the entry line is at this place."""
    x0, x1, top, bottom = place
    h = bottom - top
    k = max(3, h // 9)
    a, b = x0 + 4, int(x0 + LEFT * (x1 - x0))
    y0, y1 = top - 3 - 2 * k, bottom + 4 + 2 * k
    if y0 < 0 or bottom + 4 + k > img.shape[0] or b - a < 8 or b > img.shape[1]:
        return False
    g = grey(img[y0:y1, a:b])
    line = np.median(g[top + 4 - y0:bottom - 4 - y0], axis=0)
    if float(np.median(line)) > LINE_MAX:
        return False
    above, below = np.median(g[:2 * k], axis=0), np.median(g[bottom + 4 - y0:], axis=0)
    return bool(np.mean(_lighter(above, line)) >= SHARE and np.mean(_lighter(below, line)) >= SHARE)


def find(img: np.ndarray, window_h: int, height: int | None = None) -> tuple[int, int, int, int] | None:
    """Search the entry line; its place or None. ``height``: the line's height when one is known already – the same
    window has only this one, and the search takes a fraction of the time."""
    h, w = img.shape[:2]
    cols = w // COL
    if cols < 10:
        return None
    small = grey(img[:, :cols * COL]).reshape(h, cols, COL).mean(axis=2)
    total = np.zeros((h + 1, cols), np.float32)
    np.cumsum(small, axis=0, out=total[1:])
    usual = LINE_H * window_h
    low, high = usual * LINE_RANGE[0], usual * LINE_RANGE[1]
    if height:
        low, high = height - 4, height + 4
    met = []
    for n in range(max(12, round(low)), round(high) + 1, 2):
        k = max(3, n // 9)
        tops = np.arange(3 + 2 * k, h - n - 4 - k, 2)
        wide = min(round(WIDE * n / COL), cols)
        half = round(0.5 * WIDE * n / COL)                      # enough: a card may lie over the right half
        if len(tops) == 0 or wide * COL < 0.6 * WIDE * n:
            continue
        m = max(2, n // 6)                                      # the line's upper and lower rim, free of its grey text
        line = (total[tops + 4 + m] - total[tops + 4] + total[tops + n - 4] - total[tops + n - 4 - m]) / (2 * m)
        above = (total[tops - 3] - total[tops - 3 - 2 * k]) / (2 * k)
        end = np.minimum(tops + n + 4 + 2 * k, h)
        below = (total[end] - total[tops + n + 4]) / (end - tops - n - 4)[:, None]
        ok = (line <= LINE_MAX) & _lighter(above, line) & _lighter(below, line)
        rows = np.nonzero(np.count_nonzero(ok, axis=1) >= SHARE * half)[0]
        if len(rows) == 0:
            continue
        run = np.zeros((len(rows), cols + 1), np.int32)
        np.cumsum(ok[rows], axis=1, out=run[:, 1:])
        left = run[:, half:half + cols - wide + 1] - run[:, :cols - wide + 1]
        inside = run[:, wide:] - run[:, :-wide]
        starts = np.arange(inside.shape[1])
        side = max(2, n // (2 * COL))
        outside = run[:, starts] - run[:, np.maximum(starts - side, 0)]      # the line begins here, not further left
        score = (inside - outside).astype(np.float32) * COL
        i, x = np.unravel_index(int(np.argmax(np.where(left >= SHARE * half, score, -1e9))), score.shape)
        if left[i, x] < SHARE * half:
            continue
        met.append((float(score[i, x]), int(x), wide, int(tops[rows[i]]), n))
    seen = set()
    for _score, *spot in sorted(met, reverse=True):            # the widest first: a dark thing in the picture is smaller
        place = _exact(small, *spot)
        if place is not None and place not in seen:
            seen.add(place)
            if there(img, place):
                return place
            if len(seen) >= MAX_SPOTS:
                break
    return None


def _exact(small, x, wide, top, n) -> tuple[int, int, int, int] | None:
    """The line's real edges near where the search met it: the sharpest step down above and up below (as ratios)."""
    h, cols = small.shape
    part = np.log(np.median(small[:, x:x + wide], axis=1) + 2.0)
    step = np.zeros(h + 1)
    y = np.arange(3, h - 2)
    step[y] = (part[y] + part[y + 1] + part[y + 2] - part[y - 1] - part[y - 2] - part[y - 3]) / 3
    r = max(4, n // 5)
    a, b = max(0, top - r), top + r
    c, d = top + n - r, min(h, top + n + r)
    if b - a < 1 or d - c < 1:
        return None
    y0, y1 = a + int(np.argmin(step[a:b])), c + int(np.argmax(step[c:d]))
    k = max(3, (y1 - y0) // 9)
    if y1 - y0 < 12 or y0 - 3 - 2 * k < 0 or y1 + 4 + k > h:    # nothing left above or below to compare with (``there``)
        return None
    wide = min(round(WIDE * (y1 - y0) / COL), cols)
    # left and right end: the columns that are darker than what is above and below them
    line = np.median(small[y0 + 4:y1 - 4], axis=0)              # the grey "Enter text…" and its symbol do not count
    ok = _lighter(small[y0 - 3 - 2 * k:y0 - 3].mean(axis=0), line) \
        & _lighter(small[y1 + 4:y1 + 4 + 2 * k].mean(axis=0), line)
    run = np.concatenate(([0], np.cumsum(ok)))
    starts = np.arange(cols - wide + 1)
    side = max(2, (y1 - y0) // (2 * COL))
    before, first = run[starts] - run[np.maximum(starts - side, 0)], run[np.minimum(starts + side, cols)] - run[starts]
    x0 = int(np.argmax(run[wide:] - run[:-wide] - before + 2 * first))      # nothing to the left, the line at once
    return x0 * COL, min(cols, x0 + wide) * COL, y0, y1


def text_box(place, shape) -> tuple[int, int, int, int]:
    """(x0, x1, y0, y1) of the messages' panel above the entry line, inside the picture."""
    x0, x1, top, bottom = place
    return max(0, x0), min(shape[1], x1), max(0, round(top - TALL * (bottom - top))), top


# ---------------------------------------------------------------- what was learnt (settings "chat_field")
MAX_PLACES = 4               # lobby, result screen and a little room
NEAR = 8                     # places this close (each number, in pixels) are the same one


def same(a, b) -> bool:
    """The same line; its right end does not count (a card may have covered it)."""
    return all(abs(a[i] - b[i]) <= NEAR for i in (0, 2, 3))


def area_key(region, window) -> list:
    """What the places belong to: another marked area or another window size starts over."""
    return [round(float(v), 5) for v in region] + [int(window[0]), int(window[1])]


def places(stored, key) -> list[tuple[int, int, int, int]]:
    """The places learnt for this area; anything odd in the file counts as nothing learnt."""
    try:
        if list(stored["area"]) != list(key):
            return []
        got = [tuple(int(v) for v in p) for p in stored["places"]]
    except (TypeError, KeyError, ValueError, OverflowError):
        return []
    return [p for p in got if len(p) == 4 and 0 <= p[0] < p[1] and 0 <= p[2] and p[3] - p[2] >= 12][-MAX_PLACES:]
