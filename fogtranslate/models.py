"""Which model of a service is used – found out from the service, never a name fixed in the program (0.14).

Models come and go: a name built into the program stops working one day, and then a fresh installation does not
work at all. So the setting is ``AUTO`` or a family ("…-latest", e.g. the newest Gemini Pro); a ``Chooser`` asks the
service for its models and takes the best one. If a model is refused – also one the user picked by name, or one the
list still shows but new accounts no longer get – the next one is tried in the same request. The same for every
service; what differs is in each service module: ``available()``, ``rank()``, ``offline()``, ``STAND_IN``.

A model can also be there and not answer (0.15.1: the newest Gemini Flash was overloaded or took over 15 s). With an
open setting another one steps in for ``REST_S`` – of the same line, or of one named in ``STAND_IN``, never a dearer one.
"""
from __future__ import annotations

import logging
import threading
import time

from .translate import Result, TranslateError

log = logging.getLogger(__name__)
AUTO = "auto"
FAMILY_END = "-latest"
MAX_TRIES = 4                    # models tried for one picture
MAX_SLOW = 3                     # of them overloaded or silent: each can cost the whole timeout
REST_S = 600.0                   # so long an overloaded model is left alone


def is_open(wanted: str) -> bool:
    """Automatic or a family – not one certain model."""
    return wanted == AUTO or wanted.endswith(FAMILY_END)


def _slow(e: TranslateError) -> bool:
    """The service is reached, but this model does not answer. (No connection at all is no reason to switch.)"""
    return e.kind == "busy" or (e.kind == "net" and e.detail == "TimeoutError")


class Chooser:
    """A translator that finds its model itself. ``build(model)`` → the service's translator, ``available()`` → its
    models (raises TranslateError), ``rank(models, wanted)`` → [(family, id)], best first, ``offline(wanted)`` → the
    same without a list (the service did not give one). ``stand_in``: family → families that may step in for it.
    ``none_left``: the kind of error when every one of them was refused."""

    def __init__(self, wanted: str, build, available, rank, offline, stand_in=None, clock=time.monotonic,
                 none_left: str = "model"):
        self.wanted = wanted
        self.model = "" if is_open(wanted) else wanted       # the model in use ("" = not known yet)
        self.replaced = ""                                   # the user's model, if another one had to step in
        self._build, self._available, self._rank, self._offline = build, available, rank, offline
        self._inner = None
        self._none_left = none_left
        self._stand_in, self._clock = stand_in or {}, clock
        self._ranked: list[tuple[str, str]] = []             # the last list
        self._resting: dict[str, float] = {}                 # overloaded model → when it may be asked again
        self.test = False                                    # of "Test service": it does not wait for others (``services.make``)
        self.stopped = threading.Event()                     # set: no picture goes out any more (``Looper``: "Stop")
        self.area = lambda: None                             # the chat area the pictures are of (``services.make``)
        self.unanswered = False                              # no answer came to a picture of this request (``services.make``)
        self.answerer: Answerer | None = None                # for the suggested answers, None while they are off

    def _candidates(self) -> list[tuple[str, str]]:
        try:
            found = self._rank(self._available(), self.wanted)
        except TranslateError as e:
            if e.kind == "server":                           # Ollama is not running: nothing to try
                raise
            log.info("No model list: %s (%s)", e.kind, e.detail or "-")
            found = self._offline(self.wanted)
        self._ranked = found
        return found

    def _others(self, tried=()) -> list[tuple[str, str]]:
        """Who may step in for the best model of the list: not resting, and not dearer."""
        if not is_open(self.wanted) or not self._ranked:
            return []
        first = self._ranked[0][0]
        allowed = self._stand_in.get(first, (first,))
        return [(f, m) for f, m in self._ranked if f in allowed and m not in self._resting and m not in tried]

    def request(self, img) -> Result:
        self.unanswered, self.first = False, True            # ``first``: nothing of this request went out yet
        self.pictured = self.area()
        try:
            return self._request(img)
        except TranslateError as e:
            e.unanswered = self.unanswered                   # whatever the last try ended with
            raise

    def _request(self, img) -> Result:
        now = self._clock()
        if any(t <= now for t in self._resting.values()):
            self._resting = {m: t for m, t in self._resting.items() if t > now}
            self._inner = None                               # back to the best one
        if self._inner is not None:
            queue = [(next((f for f, m in self._ranked if m == self.model), ""), self.model)]
        elif self._resting:
            queue = self._others() or self._ranked           # all of them overloaded: from the best again
        elif is_open(self.wanted):
            queue = self._candidates()
        else:
            queue = [("", self.wanted)]
        choosing = self._inner is None and is_open(self.wanted)
        listed = choosing
        refused, tried, family_only, slow = TranslateError("model"), set(), None, []
        while len(tried) < MAX_TRIES:
            queue = [(f, m) for f, m in queue if m not in tried and family_only in (None, f)]
            if not queue:
                if listed:
                    break
                queue, listed = self._candidates(), True
                continue
            family, model = queue[0]
            tried.add(model)
            translator = self._build(model)
            # with others to step in, asking the same overloaded model twice only costs time
            translator.retry = not slow and not [m for _, m in self._others() if m != model]
            try:
                result = translator.request(img)
            except TranslateError as e:
                if _slow(e) and is_open(self.wanted):
                    log.info("Model %s does not answer: %s (%s)", model, e.kind, e.detail or "-")
                    slow.append(family)
                    self._resting[model] = self._clock() + REST_S
                    self._inner = None
                    rest = self._others(tried)
                    if slow.count(family) > 1:               # its whole line may be overloaded: another one first
                        rest.sort(key=lambda x: x[0] == family)
                    if not rest or len(slow) >= MAX_SLOW:
                        raise
                    queue, listed, choosing, family_only = rest, True, True, None
                    continue
                # a 400 can mean that a new model takes no such request: only its own family is tried then
                odd = e.kind == "other" and e.detail == "400" and choosing
                if e.kind != "model" and not odd:
                    if e.kind not in ("key", "net", "server", "changed", "notice"):
                        self._use(model, translator)         # the model is there, only this request failed
                    raise
                log.info("Model %s refused: %s (%s)", model, e.kind, e.detail or "-")
                refused, self._inner = e, None
                if odd and family:
                    family_only = family
                continue
            self._use(model, translator)
            return result
        raise TranslateError(self._none_left, refused.detail) if refused.kind == "model" else refused

    def _use(self, model: str, translator):
        if self._inner is None:
            log.info("Model in use: %s (setting: %s)", model, self.wanted)
        self.model, self._inner = model, translator
        self.replaced = self.wanted if not is_open(self.wanted) and model != self.wanted else ""


class Answerer:
    """The request for suggested answers (``translate.ToAnswer``): to the model the translation has just used and to no
    other – it never looks for one, so what goes wrong here changes nothing for the translation."""
    test = False

    def __init__(self, chooser: Chooser, build):
        self._chooser, self._build = chooser, build
        self.unanswered, self.first = False, True
        self.sent_at = -1e9
        self.pictured = None

    @property
    def stopped(self) -> threading.Event:
        return self._chooser.stopped

    def request(self, what) -> Result:
        self.unanswered, self.first = False, True
        self.pictured = self._chooser.area()
        if not self._chooser.model:
            raise TranslateError("changed")                  # nothing was translated yet: not sent, so not counted
        translator = self._build(self._chooser.model)
        try:
            return translator.request(what)
        except TranslateError as e:
            e.unanswered = self.unanswered
            raise
