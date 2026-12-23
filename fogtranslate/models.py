"""Which model of a service is used – found out from the service, never a name fixed in the program (0.14).

Models come and go: a name built into the program stops working one day, and then a fresh installation does not
work at all. So the setting is ``AUTO`` or a family ("…-latest", e.g. the newest Gemini Pro); a ``Chooser`` asks the
service for its models and takes the best one. If a model is refused – also one the user picked by name, or one the
list still shows but new accounts no longer get – the next one is tried in the same request. The same for every
service; what differs is in each service module: ``available()``, ``rank()``, ``offline()``.
"""
from __future__ import annotations

import logging

from .translate import Result, TranslateError

log = logging.getLogger(__name__)
AUTO = "auto"
FAMILY_END = "-latest"
MAX_TRIES = 4                    # models tried for one picture


def is_open(wanted: str) -> bool:
    """Automatic or a family – not one certain model."""
    return wanted == AUTO or wanted.endswith(FAMILY_END)


class Chooser:
    """A translator that finds its model itself. ``build(model)`` → the service's translator, ``available()`` → its
    models (raises TranslateError), ``rank(models, wanted)`` → [(family, id)], best first, ``offline(wanted)`` → the
    same without a list (the service did not give one)."""

    def __init__(self, wanted: str, build, available, rank, offline):
        self.wanted = wanted
        self.model = "" if is_open(wanted) else wanted       # the model in use ("" = not known yet)
        self.replaced = ""                                   # the user's model, if another one had to step in
        self._build, self._available, self._rank, self._offline = build, available, rank, offline
        self._inner = None

    def _candidates(self) -> list[tuple[str, str]]:
        try:
            found = self._rank(self._available(), self.wanted)
        except TranslateError as e:
            if e.kind == "server":                           # Ollama is not running: nothing to try
                raise
            log.info("No model list: %s (%s)", e.kind, e.detail or "-")
            return self._offline(self.wanted)
        return found

    def request(self, img) -> Result:
        if self._inner is not None:
            queue = [("", self.model)]
        elif is_open(self.wanted):
            queue = self._candidates()
        else:
            queue = [("", self.wanted)]
        choosing = self._inner is None and is_open(self.wanted)
        listed = choosing
        refused, tried, family_only = TranslateError("model"), set(), None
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
            try:
                result = translator.request(img)
            except TranslateError as e:
                # a 400 can mean that a new model takes no such request: only its own family is tried then
                odd = e.kind == "other" and e.detail == "400" and choosing
                if e.kind != "model" and not odd:
                    if e.kind not in ("key", "net", "server"):
                        self._use(model, translator)         # the model is there, only this request failed
                    raise
                log.info("Model %s refused: %s (%s)", model, e.kind, e.detail or "-")
                refused, self._inner = e, None
                if odd and family:
                    family_only = family
                continue
            self._use(model, translator)
            return result
        raise refused

    def _use(self, model: str, translator):
        if self._inner is None:
            log.info("Model in use: %s (setting: %s)", model, self.wanted)
        self.model, self._inner = model, translator
        self.replaced = self.wanted if not is_open(self.wanted) and model != self.wanted else ""
