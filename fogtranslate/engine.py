"""The loop without Qt: look at the region, ask Claude when something new has settled, keep what to show.

Rules: look only while nothing lies over the region (then it shows the game, not another program); at most
one picture at a time, at least ``min_gap_s`` apart, at most ``daily_cap`` requests a day – the one for suggested answers
(FTR-0035, beside the next picture where the service allows it) counts like every other.
"""
from __future__ import annotations

import functools
import logging
import threading
import time
from dataclasses import replace
from datetime import datetime

from . import field, geometry
from .change import MIN_TEXT_PX, ChangeGate, differs, first_new_row, scroll_shift
from .lines import ChatLine, Transcript, same_words
from .translate import REPLIES_FOR, Result, ToAnswer, TranslateError

log = logging.getLogger(__name__)
KEEP_SHOWN = 6
KEEP_COPIED = 20             # suggested answers the user copied: read in the chat, they are the user's own messages
KEEP_AT = 0.35                   # scrolled this share of the area since the last kept picture → keep another one
BACKLOG_MAX = 4                  # kept pictures waiting for the next request: the newest ones …
SAVED_MAX = 2                    # … and of those pushed out the ones most likely to be the chat (``_keep``)
READ_HEIGHT = 1440               # window height at which the chat was read well: text of a smaller window is enlarged …
LARGEST = 3.0                    # … to the size it has there, at most this many times
AGAIN_SCALE = 2.0                # text nothing was read in goes out once more, this much larger
SEAM = 6                         # dark rows between stacked pictures
ERROR_WAIT_S = 10.0              # after any other failed request
SILENT_MAX_S = 120.0             # … doubled up to this while requests go out and no answer comes: each may be charged
QUOTA_WAIT_S = 60.0              # after a "limit reached" answer, wait at least this long
SERVICE_GAP_S = {"gemini": 6.5}  # Google's limits depend on the account; about 9 requests a minute stay below them
EMPTY_WAIT_S = 15.0              # after an answer without any message: wait, doubled each time in a row …
EMPTY_MAX_S = 300.0              # … up to this (the area shows something that is not chat)
EMPTY_SOON_S = 30.0              # but no longer than this while few requests were wasted today, or once the chat
#                                  opens again – a real message must not wait for minutes (Saru, 12.12.2026)
EMPTY_SHARE = 0.25               # "few": up to this share of the daily limit went to answers without a message
REOPEN_S = 5.0                   # the chat counts as opened again when the area was without it for this long
GONE_LOOKS = 2                   # looks in a row without chat text before the chat counts as gone
SEARCH_S = 1.0                   # text without the chat's entry line: look for the line at most this often …
GAP_SEARCH_S = 5.0               # … and in a match (black gap beside the picture) this often
LOST_S = 900.0                   # text but no entry line at any known place for this long (added up): one request may go
LOST_AGAIN_S = 300.0             # out to see whether the chat has moved – and again after this much more
STEADY_S = 4.0                   # beside a lit strip (no match) the same lines this long are enough: the entry line may
#                                  lie at the edge of the area, where it is not found (FTR-0028) …
STEADY_AGAIN_S = 30.0            # … at most this often
BILLED_ERRORS = ("answer", "refused")   # the service answered (and charged), but nothing usable came back


def _locked(fn):
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self.lock:
            return fn(self, *args, **kwargs)
    return wrapper


class Engine:
    """Used from two threads: the look thread (``look``) and the window (``answer``, ``visible``) – one lock."""

    def __init__(self, settings, worker, clock=time.monotonic, now=datetime.now):
        self.lock = threading.RLock()
        self.settings = settings
        self.worker = worker
        self.clock = clock
        self.now = now
        self.gate = ChangeGate()
        self.transcript = Transcript()
        self._unanswered: list[str] = []       # keys of messages just read that get suggested answers with the next request
        self._answers_at = -1e9                # when that last went out …
        self._no_answers_before = -1e9         # … and not again before this, after one that failed
        self._copied: list[str] = []           # suggested answers the user copied (in memory only)
        self.shown: dict[str, float] = {}      # key of a message on screen → when it (last) changed
        self.status = "idle"         # idle | no_region | no_game | background | covered | watching | asking | cap | error
        self.error = ""
        self._last_request = -1e9
        self._sent_at = -1e9         # when a service with ``SERVICE_GAP_S`` was last really sent a picture (``Worker``)
        self._not_before = -1e9      # after a limit answer
        self._blocked = -1e9         # … that came late or to a test: nothing goes before this, not even a second look
        self._pauses: dict[str, float] = {}      # both, of the services chosen before
        self._silent = 0             # requests without any answer since the last one (``TranslateError.unanswered``)
        self._capped = ""            # the day something was not sent because of the daily limit
        self._pending = None
        self._backlog: list = []     # earlier pictures whose lines may have scrolled out of the current one
        self._seen: list = []        # … for each of them: (chat for certain, looks it was on screen)
        self._seen_now = (False, 0)  # … and for the pending one
        self._fresh = 0              # first row of the pending picture that shows new text
        self._text = None            # text of the pending picture
        self._whole = None           # the whole area it was cut from (the picture itself without a cut)
        self._second = False         # the pending picture is the second look at text nothing was read in
        self._large = False          # such a picture waits: what goes out next is enlarged
        self._hurry = False          # … and does not wait for the end of the pause after an empty answer
        self._hurried = False        # that happened since a message was last read
        self._under_way = None       # text of the newest picture in the request under way
        self._unread = None          # text the last answer found no message in: goes out once more
        self._again = None           # the text that had this second look last
        self._first = None           # the text the pending second look is about (a newer line may have joined it)
        self._mute = False           # the last answer to a picture had no message in it (``_empty`` is about the pause)
        self._ref = None             # text of the newest picture that is kept or sent
        self._waits = False          # the answer of the last request to this worker is not handled yet
        self._stale = False          # … and that request was about the area marked before
        self._size = None            # shape of the last picture of the area, size of the game window
        self._window = None          # the game's window at the last look: another one is another session
        self._open = 0               # requests sent, answer not yet counted (counted in the window's thread)
        self._asked_by: list = []    # … the worker of each (it has one request at a time)
        self._counted = 0            # … counted before their answer came (``count_open``)
        self._places: dict = {}      # tests of a service not counted yet → which service (``take_place``)
        self.last_counts = {}       # numbers of the last answer, for the log (never text)
        self.last_seconds = 0.0     # how long the last answer took
        self.last_sent = None        # the last picture sent (in memory only) – "Letzten Ausschnitt zeigen"
        self.chat_seen = False       # the marked area shows chat text right now (the overlay follows this)
        self._gone = 0               # looks in a row without chat text
        self._empty = 0              # answers in a row that read no message at all, refused ones (``BILLED_ERRORS``) too
        self._empty_at = None        # when the last of them came, while its pause runs
        self._wasted = ("", 0)       # (day, answers without a message that day, since the program started)
        self._no_chat_since = None   # since when the area shows no chat
        self._spot = None            # where a search met the entry line, not (yet) learnt
        self._spot_new = False       # … just now
        self._asked = None           # … at the time of the request under way
        self._single = True          # that request shows one picture, not several from different times
        self._probe = False          # the request under way is a try without an entry line (LOST_S)
        self._probing = False        # … the next one is
        self._searched = -1e9        # when the entry line was last searched
        self._no_line = GONE_LOOKS   # looks in a row without an entry line at a known place
        self._lost = 0.0             # seconds with text but without an entry line since one was last seen
        self._held = None            # text without the entry line, beside a lit strip …
        self._held_s = 0.0           # … seconds it has been the same at every look
        self._steady_at = -1e9       # when such text last went out
        self._looked = None          # when the last look was
        self._where = None           # (field.area_key, window height) of the last look
        self._service = settings["service"]      # the service the worker asks (``starting``)

    @_locked
    def region_on_screen(self, game) -> tuple[int, int, int, int] | None:
        rel = self.settings["region"]
        if game is None or rel is None:
            return None
        cx, cy, cw, ch = game.client
        x, y, w, h = geometry.from_relative(rel, geometry.window_space(cw, ch))
        return cx + x, cy + y, w, h

    @_locked
    def look(self, game, in_front: bool, grab, region_free=None, stopped=lambda: False) -> None:
        """One tick. ``grab(box)`` returns the BGR picture of a screen box. The region is read only while
        ``region_free(game, box)`` says nothing lies over it, before and after the picture was taken – otherwise
        it could be another program's window, and that must never be sent. That holds with DBD in front too: a
        notification or a window kept on top lies over it all the same (0.13). With DBD behind another window
        ``read_background`` must be on as well. ``stopped``: the look thread was, so it changes nothing any more."""
        if stopped():
            return
        self._try_answers()
        held, self._held = self._held, None      # a look that does not get as far as ``_read`` ends the steady time
        if self.settings["region"] is None:
            self.status = "no_region"
            self._chat_gone()
            return
        if game is None or game.minimized or min(game.client[2:]) <= 0:
            self.status = "no_game"          # what was read and what waits stays: the window mostly comes back as it was
            self._chat_gone()
            return
        window = getattr(game, "hwnd", None)
        if self._window not in (None, window):
            self._forget()                   # started again: the chat of the session before is over
            held = None
        self._window = window
        box = self.region_on_screen(game)
        if not in_front and not self.settings["read_background"]:
            self.status = "background"
            self._chat_gone()
            return
        free = region_free is not None and region_free(game, box)
        img = grab(box) if free else None
        if not free or (img is not None and not region_free(game, box)):     # … or something came up meanwhile
            if stopped():
                return
            self.status = "covered"
            self._chat_gone()
            return
        if img is None:
            return
        size = img.shape, tuple(game.client[2:])
        if self._size not in (None, size):
            self._forget()                   # the area changed size (marked again, window resized)
        self._size = size
        if self._capped and self._capped != self.now().strftime("%Y-%m-%d"):
            self._capped = ""                # a new day: what the limit held back is read now
            self.gate.reset()
            self._ref = None
        if self.status in ("idle", "no_game", "background", "covered", "no_region"):
            self.status = "error" if self.error and self.clock() < self._not_before else "watching"      # it still holds
        self._held = held
        fired, line = self._read(img, box, game)
        if fired is None:                    # a match, or text that is not the chat: nothing new is kept or sent
            self._gone += 1
            if self._gone >= GONE_LOOKS:
                self._chat_gone()
            self._try_send()
            return
        mask = self.gate.last_mask
        if self.gate.stats.get("chat") or line:
            self._chat_opened()
            self.chat_seen, self._gone = True, 0
        else:                                # one look without text can be a line scrolling or the chat fading in
            self._gone += 1
            if self._gone >= GONE_LOOKS:
                self._chat_gone()
        # A fast chat: before lines scroll out of the area, keep a picture of them for the next request
        # (simulated 10.11.2026: 6 messages/s with a 4 s answer lost 27 of 60 without this). ``_ref`` is the text
        # of the oldest picture not yet safe; "far" = the chat moved KEEP_AT of the area since then.
        far = self._moved_far(mask, img.shape[0])
        if not self.gate.stats.get("chat"):
            # no written lines in the area (chat closed, the game behind it): nothing is kept or sent – what
            # already waits may still go out
            self._try_send()
            return
        if far and not line and self._spot is None:      # kept unsent: is it the chat? (``_read`` looks only when it is sent)
            self._search(img, None, self.clock())
        sure = line or self._spot is not None            # the entry line is there: the chat for certain
        if self._pending is not None:
            if far or (fired and self._loses(mask)):
                self._keep(img, mask, sure)  # the unsent picture goes to the backlog, this one is the new one
            else:
                if fired:                    # still shows the unsent lines (moved less than KEEP_AT)
                    self._pending, self._whole, self._text = img, img, mask
                self._seen_now = (self._seen_now[0] or sure, self._seen_now[1] + 1)
            self._try_send()
            return
        if fired:
            top = self.gate.crop_top
            again = self._still_in(mask)
            if again:                    # lines nothing was read in: the whole area, that is their second look
                top = 0
            self._pending = img[top:] if 0 < top < img.shape[0] - 8 else img     # only the new lines
            self._ref, self._text, self._whole = mask, mask, img
            self._seen_now, self._fresh = (sure, 1), top
            if again:
                self._look_again(sure)
        elif far:
            large = self._still_in(mask)
            self._keep(img, mask, sure)      # a request is under way or the text never settles
            if large:
                self._large, self._unread = True, None
        elif self._unread is not None and not differs(self._unread, mask) and self._can_send(self.clock(), self._may_hurry(sure)):
            self._pending = self._whole = img
            self._ref, self._text, self._seen_now = mask, mask, (sure, 1)
            self._look_again(sure)
            self.gate.mark_sent(mask)
        self._try_send()

    def _loses(self, mask) -> bool:
        """Whether a line that is in no other picture and was never sent has left the area since the newest one that waits
        was kept."""
        shift = scroll_shift(self._ref, mask) or 0
        return shift > 0 and shift > self._fresh - _top(mask) + 2        # what would be above all text has left

    def _still_in(self, mask) -> bool:
        """Whether the text an answer found no message in is (partly) in this one too."""
        return self._unread is not None and (not differs(self._unread, mask) or scroll_shift(self._unread, mask) is not None)

    def _may_hurry(self, sure: bool) -> bool:
        """The second look at the chat itself does not wait for the end of the pause after an empty answer – once until a
        message was read, so that the pause keeps saving requests."""
        return sure and not self._hurried

    def _look_again(self, sure: bool):
        """FTR-0018: the pending picture shows text an answer found no message in. It goes out once more – the whole area,
        larger. Once per text, and it counts like every request. Without the entry line it waits for the end of the pause:
        it may be a picture of the game, which is mostly gone by then."""
        self._second, self._large, self._hurry = True, True, self._may_hurry(sure)
        self._first, self._unread = self._unread, None
        if not self._backlog and self._ref is self._text:        # what was sent once may go, a line that joined it may not
            self._fresh = first_new_row(self._first, self._text)

    def _read(self, img, box, game) -> tuple[bool | None, bool]:
        """(fired, line): whether the picture should be sent – None when it does not show the chat – and whether the
        entry line is at a learnt place. Until a line was learnt for this area nothing is held back but matches with
        the black gap (1.0: on other screens the line may look different, and no message may get lost)."""
        cx, cy, cw, ch = game.client
        key = field.area_key(self.settings["region"], (cw, ch))
        if self._where is None or self._where[0] != key:
            self._spot = self._asked = None
            self._lost, self._no_line = 0.0, GONE_LOOKS
            self._held = None
        self._where = (key, ch)
        t = self.clock()
        passed = min(2.0, max(0.0, t - self._looked)) if self._looked is not None else 0.0
        self._looked = t
        known = field.places(self.settings["chat_field"], key)
        strips = field.gap_strip((box[0] - cx, box[1] - cy, box[2], box[3]), (cw, ch))
        gap = field.gap_black(img, strips)
        place = next((p for p in reversed(known) if not (gap and field.across(p, strips)) and field.there(img, p)), None)
        if place is not None:
            self._line_opened(t)
            self._spot, self._lost, self._no_line = None, 0.0, 0
            self._held = None
            return self.gate.look(img, field.text_box(place, img.shape)), True
        self._no_line += 1
        if self._spot is not None and ((gap and field.across(self._spot, strips)) or not field.there(img, self._spot)):
            self._spot = None
        if self._spot is not None and self._spot_new:          # still there at the next look: the chat has come up
            self._spot_new = False
            self._line_opened(t)
        if gap:
            self._held = None                # what was held back before a match starts over after it
            return self._gap(img, known, t, strips), False
        fired = self.gate.look(img, field.text_box(self._spot, img.shape) if known and self._spot else None)
        if not known:                        # as before 1.0; where the line is counts once a message was read there
            if fired and self._spot is None:
                self._search(img, None, t)
            return fired, False
        if self._spot is not None or not self.gate.stats["chat"] or not field.gap_lit(img, strips):
            self._held = None                # steady only counts in a row, and only while the strip is lit (no match)
        elif differs(self._held, self.gate.last_mask):
            self._held, self._held_s = self.gate.last_mask, 0.0
        else:
            self._held_s += passed
        if self.gate.stats["waiting"] or fired:      # new text, but the chat is not where it was
            self._lost += passed
        if not fired:
            return (None if self._spot is None else False), False
        if self._spot is not None:           # met at the look before and still there
            self._lost = 0.0
            return True, False
        if t - self._searched >= SEARCH_S:
            self._search(img, known, t)
        steady = self._held is not None and self._held_s >= STEADY_S and t - self._steady_at >= STEADY_AGAIN_S
        if self._spot is None and (steady or self._lost >= LOST_S) and self._can_send(t):
            self._steady_at = t
            self._lost = min(self._lost, LOST_S - LOST_AGAIN_S)
            self._probing = True
            return True, False
        self.gate.take_back()                # the chat may be fading in: this text is still new at the next look
        return None, False

    def _gap(self, img, known, t, strips) -> bool | None:
        """A match, by the black strip beside its picture. Should the chat be there all the same (a screen whose menus
        are 16:9 too), its line is found in two looks in a row."""
        if self._spot is not None:
            return self.gate.look(img)
        if t - self._searched >= GAP_SEARCH_S:
            self._search(img, known, t)
            if self._spot is not None and field.across(self._spot, strips):
                self._spot = None
        return None

    def _search(self, img, known, t: float):
        self._searched = t
        self._spot = field.find(img, self._where[1], known[-1][3] - known[-1][2] if known else None)
        self._spot_new = self._spot is not None

    def _line_opened(self, t: float):
        """The entry line has come up: a pause after empty answers was for what was there before."""
        if self._no_line >= GONE_LOOKS and self._empty_at is not None:
            self._not_before = min(self._not_before, t)
            self._empty, self._empty_at = 0, None

    def _learn(self):
        """Messages were read: where the entry line was in that picture is the chat's place from now on."""
        if self._where is None or not self._single or (self._asked is None and not self._probe):
            return                           # (of several pictures nobody knows which one was read)
        key = self._where[0]
        known = [] if self._probe else field.places(self.settings["chat_field"], key)
        if self._asked is not None:
            known = [p for p in known if not field.same(p, self._asked)] + [self._asked]
        self.settings["chat_field"] = {"area": key, "places": [list(p) for p in known[-field.MAX_PLACES:]]}
        log.info("Chatfeld: %d Ort(e) gelernt%s", len(known), " – der alte galt nicht mehr" if self._probe else "")

    def _chat_gone(self):
        """Nothing of the chat is seen: no text in the area, or it is not looked at (no game, covered, in the
        background)."""
        self.chat_seen, self._gone = False, 0
        if self._no_chat_since is None:
            self._no_chat_since = self.clock()

    def _chat_opened(self):
        """The area shows chat. After a while without it, the pause after empty answers is cut short."""
        since, self._no_chat_since = self._no_chat_since, None
        if since is not None and self._empty_at is not None and self.clock() - since >= REOPEN_S:
            self._not_before = min(self._not_before, self._empty_at + EMPTY_SOON_S)

    def _empty_wait(self, day: str) -> float:
        """How long to wait after another answer without a message."""
        self._wasted = (day, self._wasted[1] + 1 if self._wasted[0] == day else 1)
        few = self._wasted[1] <= EMPTY_SHARE * int(self.settings["daily_cap"])
        return min(EMPTY_WAIT_S * 2 ** min(self._empty - 1, 10), EMPTY_SOON_S if few else EMPTY_MAX_S)

    @_locked
    def chat_shown(self) -> bool:
        """Whether translations may be on screen: always without ``hide_without_chat``, else only while the marked
        area shows the chat (in a match, in menus without chat or with a window over it there is nothing to
        translate, and the overlay would cover something else)."""
        return self.chat_seen or not self.settings["hide_without_chat"]

    def _moved_far(self, mask, height: int) -> bool:
        ref = self._ref
        if ref is None or mask is None or int(ref.sum()) < MIN_TEXT_PX or int(mask.sum()) < MIN_TEXT_PX:
            return False
        if not differs(ref, mask):
            return False
        shift = scroll_shift(ref, mask)
        return shift is None or shift >= KEEP_AT * height

    def _forget(self):
        """Drop what waits to be sent and what counts as sent: pictures of another size cannot be stacked."""
        self.gate.reset()
        self._drop_waiting()
        self._ref = self._under_way = self._unread = self._again = None
        self._probing = False

    def _not_arrived(self):
        """The request brought nothing: the whole chat goes out again – what came meanwhile stays, as the whole area, also
        when the chat closes. Only a text that had its two looks has had them."""
        again = self._again
        if self._pending is None:
            self._forget()
        else:
            self._pending = self._whole
            self._fresh = (scroll_shift(self._ref, self._text) or 0) + _top(self._text)     # every line of it waits, not only new
            self.gate.reset()
        self._again = again

    @_locked
    def open_requests(self) -> int:
        """Requests and tests sent that are not counted yet."""
        return self._open + len(self._places)

    @_locked
    def take_place(self, service: str):
        """A test of ``service`` wants to go out: its place below the daily limit until ``give_back``, None without one.
        The window and the assistant ask here, so that together with the translation nobody goes beyond the limit."""
        day = self.now().strftime("%Y-%m-%d")
        if self.settings.requests_today(day) + self.open_requests() >= int(self.settings["daily_cap"]):
            return None
        place = object()
        self._places[place] = service
        return place

    @_locked
    def give_back(self, place, outcome=None):
        """That test is counted, or cost nothing. ``SERVICE_GAP_S`` holds after it as after a translation, and so does the
        pause of a limit or of a service that does not answer."""
        service = self._places.pop(place, None)
        self._sent_at = max(self._sent_at, getattr(outcome, "sent_at", -1e9))
        if service is not None:
            self._pause(service, outcome)

    def _wait_after(self, error, service: str) -> float:
        """Seconds until ``service`` is asked again after this error."""
        wait = QUOTA_WAIT_S if error.kind in ("quota", "credit") else ERROR_WAIT_S
        if error.unanswered and service == self._service:
            self._silent += 1
            wait = max(wait, min(ERROR_WAIT_S * 2 ** min(self._silent - 1, 10), SILENT_MAX_S))
        return wait

    def _pause(self, service: str, outcome):
        """A test, or the answer to a worker before: a limit, or no answer at all, holds for the service, whoever asked."""
        if not isinstance(outcome, TranslateError) or not (outcome.unanswered or outcome.kind in ("quota", "credit")):
            return
        until = self.clock() + self._wait_after(outcome, service)
        if service == self._service:
            self._blocked = max(self._blocked, until)
        else:
            self._pauses[service] = max(self._pauses.get(service, -1e9), until)

    @_locked
    def count_open(self):
        """The program ends: nobody will tell whether these were charged, so they count, without a cost."""
        n = self.now()
        for _ in range(self._open):
            self.settings.count_request(n.strftime("%Y-%m-%d"), n.strftime("%Y-%m"), 0.0)
        self._counted, self._open = self._counted + self._open, 0
        self._asked_by.clear()

    def _drop_waiting(self):
        self._pending = self._whole = self._text = None
        self._backlog, self._seen, self._seen_now = [], [], (False, 0)
        self._second = self._large = self._hurry = False

    @_locked
    def new_area(self, region=None):
        """The chat area was marked again: start over with it. A pause after empty answers was for what the old one showed
        (FTR-0018: up to 30 s nothing was read after marking); the one after an error or a reached limit stays. Where the
        entry line was learnt is forgotten, also when the box is the same (FTR-0028: it held the text back)."""
        if region is not None:
            self.settings["region"] = list(region)       # only here, under the lock: no look sees the new area with the old state
        self.settings["chat_field"] = None
        self._where = None                   # the next look starts over: no line met, none missed (``_read``)
        self._forget()
        self._stale = self._waits            # what is asked right now was about the area before
        self._end_empty_pause()
        self._mute = False
        if self.error in BILLED_ERRORS:      # said about a picture of the old area
            self.error = ""
            if self.status == "error":
                self.status = "watching"
        self._unanswered = []
        self.transcript.clear()
        self.shown.clear()

    def _end_empty_pause(self):
        if self._empty_at is not None:
            self._not_before = min(self._not_before, self.clock())
        self._empty, self._empty_at = 0, None

    @_locked
    def cap_raised(self):
        """The daily limit was raised above today's count: go on and read the chat again."""
        if self.status == "cap":
            self.status = "watching"
        if self._capped:                     # also while the chat is covered or the game away: something was not sent
            self._capped = ""
            self.gate.reset()
            self._ref = None

    @_locked
    def install(self, worker, stopped) -> bool:
        """The look thread's worker is ready. False when that thread was stopped meanwhile: another start is under way."""
        if stopped.is_set():
            return False
        self.worker = worker
        return True

    def current(self, outcome) -> bool:
        """Whether this answer comes from the worker in use (``Worker`` puts itself on it), or from its one for suggestions."""
        return getattr(outcome, "worker", self.worker) in (self.worker, getattr(self.worker, "answers", None))

    @_locked
    def starting(self, worker):
        """Started anew (another service, other settings). What waits or is still being asked is read again by the new
        worker; with nothing open the text counts as read, so a change of settings costs no request."""
        self.worker = worker
        if self._waits or self._pending is not None:
            self._forget()
        if self._service != self.settings["service"]:
            if self._mute:                   # what the one before read nothing in, the new one may read: at once
                self._forget()
                self._end_empty_pause()      # its own pause, before the one of the new service counts
                self._mute = False
            self._pauses[self._service] = self._blocked
            if self._empty_at is None:       # an error or a reached limit is about that service, also when it comes back
                self._pauses[self._service] = max(self._blocked, self._not_before)
                self._not_before = -1e9
            self._service = self.settings["service"]
            self._silent = 0
            self._blocked = self._pauses.pop(self._service, -1e9)
            self._not_before = max(self._not_before, self._blocked)
        self._waits = self._stale = False
        self._held = None
        self._unanswered, self._no_answers_before = [], -1e9
        self.status, self.error = "starting", ""

    @_locked
    def started(self):
        if self.status == "starting":
            self.status = "idle"

    @_locked
    def failed(self, error):
        self.status, self.error = "error", error.kind

    def _keep(self, img, mask, sure: bool = False):
        """The unsent picture moves to the backlog, the current one becomes the pending one. The newest ``BACKLOG_MAX`` stay as
        always. FTR-0018: a message that waited for the end of a pause was pushed out by a match and never read – so of the
        older ones ``SAVED_MAX`` stay too: with the entry line first, then those on screen the longest, then the oldest."""
        if self._pending is not None:
            self._backlog.append(self._pending)
            self._seen.append(self._seen_now)
            if len(self._backlog) > BACKLOG_MAX + SAVED_MAX:
                n = min(range(SAVED_MAX + 1), key=lambda i: (self._seen[i], -i))
                del self._backlog[n], self._seen[n]
        self._fresh = first_new_row(self._text, mask) if self._pending is not None else 0    # above: in the one before, too
        self._pending = self._whole = img
        self._seen_now = (sure, 1)
        self._ref = self._text = mask
        self._second = self._hurry = False   # that was the picture that waited until now; the new one has its own second look
        self.gate.mark_sent(mask)

    def _stacked(self, scale: float = 1.0):
        """Backlog (oldest first) and the pending picture as one picture: top to bottom, and in columns (left
        first) when that keeps the text larger – the service scales the picture to ``MAX_SIDE``, and five
        600-pixel pictures in one column sent the text at half size exactly when the chat was fastest (0.12)."""
        if not self._backlog:
            return self._pending
        return stack_parts(self._backlog + [self._pending], want=max(1.0, scale))

    def asks_another_service(self) -> bool:
        """The worker is one of another service than the one chosen now: nothing is sent until the next start."""
        return self.settings["service"] != self._service

    def _can_send(self, t: float, hurry: bool = False) -> bool:
        """``hurry``: a pause after an empty answer does not count, one after an error or a reached limit does."""
        if self.asks_another_service():
            return False                     # the user has just chosen another one: nothing more to the one before
        soon = t - self._last_request < float(self.settings["min_gap_s"]) or self._too_close(t)
        paused = t < self._blocked or (t < self._not_before and not (hurry and self._empty_at is not None))
        return not (self._waits or self.worker.busy or soon or paused)

    def _too_close(self, t: float) -> bool:
        """``SERVICE_GAP_S``: the service was asked just now, by whatever part of the program."""
        gap = SERVICE_GAP_S.get(self._service, 0.0)
        if not gap:
            return False
        last = max(self._last_request, self._answers_at, self._sent_at)
        return t - last < gap or self._service in self._places.values()     # a test of it is out: when is not known yet

    def _room(self) -> bool:
        """Whether another request stays below the daily limit."""
        day = self.now().strftime("%Y-%m-%d")
        return self.settings.requests_today(day) + self.open_requests() < int(self.settings["daily_cap"])

    def _ask_answers(self, lines):
        """These messages were just read: the newest of them that others wrote get suggested answers."""
        if getattr(self.worker, "answers", None) is None:
            return
        new = {*self._unanswered, *(ln.key() for ln in lines)}
        newest = [ln for ln in self.transcript.entries if ln.translate and ln.sender][-REPLIES_FOR:]
        self._unanswered = [ln.key() for ln in newest if ln.key() in new and not ln.replies and not self._own(ln)]
        self._try_answers()

    def _try_answers(self):
        """Send the request for suggested answers. The translation goes first: with a service that wants a distance
        between two requests, what waits for it is sent before."""
        if not self._unanswered or self.asks_another_service():
            return
        worker, t = getattr(self.worker, "answers", None), self.clock()
        first = self._service in SERVICE_GAP_S and (self._waits or self._pending is not None)
        paused = t < max(self._blocked, self._no_answers_before) or (t < self._not_before and self._empty_at is None)
        if worker is None or worker.busy or first or paused or self._too_close(t):
            return
        keys, self._unanswered = self._unanswered, []
        lines = tuple(ln for ln in self.transcript.entries if ln.key() in keys)
        if not lines or not self._room():
            return                           # at the daily limit there are none, and nothing else changes
        if worker.submit(ToAnswer(lines)):
            self._open += 1
            self._asked_by.append(worker)
            self._answers_at = t
            worker.asks = self._service

    @_locked
    def replied(self, outcome) -> bool:
        """A finished request for suggested answers (in the Qt thread). True when messages got some. Nothing that went wrong
        with it is said or holds up the translation – but a limit, which is the service's. Each message is asked about once."""
        self._count(outcome)
        current, failed = self.current(outcome), isinstance(outcome, TranslateError)
        if failed and current:
            self._no_answers_before = self.clock() + ERROR_WAIT_S
        if failed and (not current or outcome.kind in ("quota", "credit")):
            self._pause(getattr(getattr(outcome, "worker", None), "asks", self._service), outcome)
        if failed or not current:
            return False
        found = {ln.key(): ln.replies for ln in outcome.lines if ln.replies and not self._own(ln)}
        changed = False
        for i, ln in enumerate(self.transcript.entries):
            if ln.key() in found:            # a better reading since then is another message: it gets its own
                self.transcript.entries[i] = replace(ln, replies=found[ln.key()])
                self.shown[ln.key()] = self.clock()
                changed = True
        return changed

    def _try_send(self):
        if self._pending is None:
            return
        t = self.clock()
        if not self._can_send(t, self._hurry):
            return
        day = self.now().strftime("%Y-%m-%d")
        used, cap = self.settings.requests_today(day), int(self.settings["daily_cap"])
        if used + self.open_requests() >= cap:
            self.status = "cap"
            if used >= cap:                  # else the last one is still open: if it costs nothing, this one goes
                self._capped = day
                self._probing = False        # a try without an entry line did not go out either
                self._drop_waiting()
            return
        scale = text_scale(self._where[1] if self._where else READ_HEIGHT) * (AGAIN_SCALE if self._large else 1.0)
        picture = enlarge(self._stacked(scale), scale)
        waited = len(self._backlog)
        if self.worker.submit(picture):
            self._open += 1
            self._asked_by.append(self.worker)
            self.worker.asks = self._service
            self._waits = True
            self.gate.went_out(self._text)
            self.last_sent = picture
            self._last_request, self._capped = t, ""
            again, large, self._under_way = self._second, self._large, self._text
            if again:                        # a line that joined it is seen for the first time: it has its second look yet
                self._again = self._first if differs(self._first, self._text) else self._text
                self._hurried = self._hurried or self._hurry
            self._drop_waiting()
            self.status, self.error = "asking", ""
            self._asked, self._probe, self._probing, self._single = self._spot, self._probing, False, not waited
            known = self._where and field.places(self.settings["chat_field"], self._where[0])
            log.info("Request: %d×%d, %d text px, %d earlier picture(s), entry line %s, place known %s, second look %s",
                     picture.shape[1], picture.shape[0], self.gate.stats.get("text_px", 0), waited,
                     "yes" if self._no_line == 0 or self._spot is not None else "no", "yes" if known else "no",
                     "yes" if large else "no")                   # numbers only, never text

    @_locked
    def answer(self, outcome) -> bool:
        """A finished request (in the Qt thread). True when the transcript changed. Every answer is counted; one from the
        worker before does nothing else (but a limit holds for its service, ``_pause``), and one about the area before only
        makes the program wait after an error."""
        n = self.now()
        current, stale = self.current(outcome), self._stale
        if current:                          # before anything that may fail: the next request waits for this
            self._waits = self._stale = False
        failed, billed = isinstance(outcome, TranslateError), self._count(outcome)
        self.last_counts = {}
        if current and billed:
            self._silent = 0
        if not current:
            self._pause(getattr(outcome.worker, "asks", self._service), outcome)
            return False
        if stale and billed:
            self.status, self.error = "watching", ""
            return False
        asked, self._under_way, self._unread = self._under_way, None, None
        if failed and outcome.kind == "changed":         # not sent, and no error either
            self._not_arrived()
            if self.status == "asking":
                self.status = "watching"
            return False
        if isinstance(outcome, TranslateError):
            self.status = "error"
            self.error = outcome.kind
            if billed:                       # it arrived and was charged: the same picture again would be, too
                self._nothing_read(asked, n)
                return False
            self._empty_at = None            # this pause is another one
            # the picture of that request never arrived: forget what counts as sent, so the whole chat goes out
            # again – after a pause, so a lasting error (no key, no network) is not hammered every 2 s
            self._not_arrived()
            self._not_before = self.clock() + self._wait_after(outcome, self._service)
            return False
        assert isinstance(outcome, Result)
        self.status = "watching"
        self.error = ""
        if outcome.lines:
            self._end_empty_pause()          # the second look may have come long before its end
            self._hurried = self._mute = False
            self._learn()
        else:
            # the service found no message in what was sent: whatever the area shows, asking again at once only
            # costs – wait longer each time until an answer reads something
            self._nothing_read(asked, n)
        added, replaced = self.transcript.add([
            replace(ln, at=n.strftime("%H:%M")) for ln in outcome.lines])
        self.last_counts = {"read": len(outcome.lines), "foreign": sum(1 for ln in outcome.lines if ln.translate),
                            "new": len(added), "replaced": len(replaced),
                            "seconds": round(float(getattr(outcome, "seconds", 0.0)), 2)}
        self.last_seconds = float(getattr(outcome, "seconds", 0.0))
        t = self.clock()
        for old_key, line in replaced.items():
            self.shown.pop(old_key, None)
            self.shown[line.key()] = t
        for line in added:
            self.shown[line.key()] = t
        self._ask_answers([*added, *replaced.values()])
        return bool(added or replaced)

    def _count(self, outcome) -> bool:
        """Count a finished request once, with its cost. True when the service answered, and so charged for it."""
        worker = getattr(outcome, "worker", self.worker)
        early = self._counted > 0 and worker not in self._asked_by       # this very request was counted before (``count_open``)
        if early:
            self._counted -= 1
        else:
            self._open = max(0, self._open - 1)
            if worker in self._asked_by:
                self._asked_by.remove(worker)
        self._sent_at = max(self._sent_at, getattr(worker, "sent_at", -1e9))
        billed = not isinstance(outcome, TranslateError) or outcome.kind in BILLED_ERRORS
        if (billed or outcome.unanswered) and not early:
            n = self.now()
            self.settings.count_request(n.strftime("%Y-%m-%d"), n.strftime("%Y-%m"), outcome.cost_usd)
        return billed

    def _nothing_read(self, asked, n):
        """A charged answer without a message: wait, longer each time in a row, and show the service the same text only
        once more."""
        self._empty += 1
        self._mute = True
        self._empty_at = self.clock()
        if asked is not None and (self._again is None or differs(self._again, asked)):
            self._unread = asked
            if self._probe:                  # a try without an entry line: the same text may go out with the next one
                self.gate.reset()
            if self._pending is not None and self._still_in(self._text):
                self._pending = self._whole          # came meanwhile: the whole area, not only its new line
                self._look_again(self._seen_now[0])
        self._not_before = self._empty_at + self._empty_wait(n.strftime("%Y-%m-%d"))

    @_locked
    def copied(self, text: str) -> None:
        """The user took this suggested answer: once it stands in the chat, nobody needs answers to it."""
        self._copied = [*self._copied, text][-KEEP_COPIED:]

    def _own(self, line: ChatLine) -> bool:
        return any(same_words(line.text, text) for text in self._copied)

    def to_answer(self, lines) -> ChatLine | None:
        """The message whose suggested answers are shown: the newest foreign one of ``lines``, if it has some – never an
        older one in its place."""
        if not self.settings["suggest_replies"]:
            return None
        newest = next((ln for ln in reversed(lines) if ln.translate and ln.sender), None)
        return newest if newest is not None and newest.replies else None

    def wanted(self, line: ChatLine) -> bool:
        return line.translate or bool(self.settings["show_all"])

    @_locked
    def messages(self) -> list[ChatLine]:
        """The transcript as the window lists it."""
        return [ln for ln in self.transcript.entries if self.wanted(ln)]

    @_locked
    def visible(self) -> list[ChatLine]:
        """Messages for the overlay: the latest ``KEEP_SHOWN`` translations, as long as something new came within
        ``show_s`` – a running view of the chat, not just the last change (Saru, 09.11.2026: the Chinese lines
        had faded already when the next English line arrived, so they looked untranslated)."""
        limit = self.clock() - float(self.settings["show_s"])
        self.shown = {k: t for k, t in self.shown.items() if t >= limit}
        if not self.shown:
            return []
        return [ln for ln in self.transcript.entries if self.wanted(ln)][-KEEP_SHOWN:]



def _top(mask) -> int:
    """The first row with text."""
    return int(mask.any(axis=1).argmax())


def text_scale(height: int) -> float:
    """How much a picture from a game window of this height is enlarged: DBD's text grows with the window."""
    return min(LARGEST, max(1.0, READ_HEIGHT / max(1, height)))


def enlarge(img, scale: float):
    """The picture ``scale`` times as large, never beyond ``MAX_SIDE`` – there it stays as it is."""
    from .translate import MAX_SIDE
    h, w = img.shape[:2]
    scale = min(scale, MAX_SIDE / max(h, w))
    if scale <= 1.0:
        return img
    import numpy as np
    from PIL import Image
    size = max(1, round(w * scale)), max(1, round(h * scale))
    return np.asarray(Image.fromarray(np.ascontiguousarray(img)).resize(size, Image.Resampling.BICUBIC))


def stack_parts(parts, max_side: int | None = None, want: float = 1.0):
    """Pictures of the same width as one picture: in order top to bottom (``SEAM`` dark rows between them),
    spread over as many columns (``SEAM`` dark columns between them) as gives the largest scale under
    ``max_side``, up to ``want`` – no part is dropped or cut."""
    import numpy as np
    from .translate import MAX_SIDE
    max_side = max_side or MAX_SIDE
    w = parts[0].shape[1]
    best = None
    for cols in range(1, len(parts) + 1):
        per = -(-len(parts) // cols)                          # parts per column, columns filled in order
        columns = [parts[i:i + per] for i in range(0, len(parts), per)]
        height = max(sum(p.shape[0] for p in c) + SEAM * (len(c) - 1) for c in columns)
        width = len(columns) * w + SEAM * (len(columns) - 1)
        scale = min(want, max_side / max(height, width))
        if best is None or scale > best[0] + 1e-9:
            best = (scale, columns, height)
    _scale, columns, height = best
    out = np.zeros((height, len(columns) * w + SEAM * (len(columns) - 1), 3), parts[0].dtype)
    for n, column in enumerate(columns):
        x, y = n * (w + SEAM), 0
        for part in column:
            out[y:y + part.shape[0], x:x + w] = part
            y += part.shape[0] + SEAM
    return out
