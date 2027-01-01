"""Anthropic Claude over its REST API (``api.anthropic.com``) – standard library only, through ``http.py``.

Until 0.12 this went through the official SDK (``anthropic``), which pulled in pydantic, httpx and more, took
seconds to import on Windows and needed an import lock – for a single POST. The request is the one the SDK 2.7.0
sent (same path, body and API headers, checked against the SDK); its one retry is kept (``_retry_wait``). The key
goes only in the ``Authorization`` header, as the SDK sent it.
"""
from __future__ import annotations

import base64
import random
import re
import time

from . import http
from .i18n import N_
from .translate import (MAX_TOKENS_DEFAULT, MORE_TOKENS, Result, TranslateError, answer_lines, answered, instruction,
                        png_bytes, schema, system)

NAME = "claude"
HOST = "https://api.anthropic.com"
URL = HOST + "/v1/messages"
GET, POST = http.request, http.exchange   # ``services`` puts its check "key deleted?" before them
API_VERSION = "2026-10-21"              # the ``anthropic-version`` header the SDK 2.7.0 sent
CHOICES = {                      # besides "Automatic", which is the newest Haiku: fast and cheap (Saru, 10.11.2026)
    "claude-sonnet-latest": N_("Claude Sonnet (better, dearer)"),
    "claude-opus-latest": N_("Claude Opus (best quality)"),
}
LINES = ("haiku", "sonnet", "opus")     # by price; dearer lines are used only when picked by name
NONE_LEFT = "dearer"                    # none of ``rank`` is left: the window stops and warns, as for Gemini
OFFLINE = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-6", "opus": "claude-opus-5-6"}   # no list to be had
PRICES = {                       # $ per 1M input, $ per 1M output – by line, for the estimate (exceptions by id)
    "haiku": (0.10, 0.50), "sonnet": (2.00, 10.00), "opus": (4.00, 20.00), "fable": (8.00, 40.00),
    "claude-haiku-4-5": (1.00, 5.00), "claude-sonnet-4-6": (3.00, 15.00),
    "claude-sonnet-5-6": (2.00, 10.00), "claude-sonnet-5-5": (2.00, 10.00), "claude-sonnet-5": (2.00, 10.00),
    "claude-opus-5-6": (4.00, 20.00), "claude-opus-5-5": (4.00, 20.00), "claude-opus-5": (5.00, 25.00),
    "claude-opus-4-8": (5.00, 25.00), "claude-opus-4-7": (5.00, 25.00), "claude-opus-4-6": (5.00, 25.00),
    "claude-opus-4-5": (5.00, 25.00), "claude-fable-5-1": (10.00, 50.00), "claude-fable-5": (10.00, 50.00),
}
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# When the safety filter declines a picture, Anthropic itself asks one of these models (docs: "Permitted fallback models").
# Only where none of them is dearer: Opus is not here, its older models cost 25 % more (Saru, 26.12.2026: switched off).
FALLBACK_MODELS = {"claude-sonnet-5-6": ("claude-sonnet-5-5", "claude-sonnet-5"), "claude-sonnet-5-5": ("claude-sonnet-5",)}
TIMEOUT_S = 60.0
LIST_TIMEOUT_S = 10.0
STAND_IN: dict = {}                      # overloaded: only another model of the same line steps in
_MODEL_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-.")
RETRY_STATUS = (408, 409, 429)          # … and every 5xx – what the SDK retried
RETRY_WAIT_S = 0.5                      # the SDK's first back-off (with up to 25 % jitter)
MAX_RETRY_AFTER_S = 8.0                 # a longer "retry-after" is not waited for: the engine pauses instead


def valid_model(name: str) -> bool:
    return name.startswith("claude-") and len(name) <= 64 and set(name) <= _MODEL_CHARS


def _line(name: str) -> str:
    """The line in a name – only for a model that is in no list any more (the list has the field ``line``)."""
    return next((w for w in (*LINES, "fable") if w in name), "")


def available(api_key: str, get=http.request) -> list[dict]:
    """The models this key can use that read pictures and answer in our form (newest first); TranslateError."""
    try:
        status, data = get("GET", HOST + "/v1/models?limit=1000",
                           {"Authorization": "Bearer " + api_key, "anthropic-version": API_VERSION}, None,
                           LIST_TIMEOUT_S)
    except http.NetError as e:
        raise TranslateError("net", str(e)) from None
    if status != 200:
        raise _error(status, data)

    def can(caps, *path):
        for name in path:
            caps = caps.get(name) if isinstance(caps, dict) else None
        return isinstance(caps, dict) and caps.get("supported") is True
    found = []
    for m in data.get("data") if isinstance(data.get("data"), list) else []:
        caps = m.get("capabilities") if isinstance(m, dict) else None
        if (caps and valid_model(str(m.get("id", ""))) and m.get("lifecycle", "active") != "retired"
                and can(caps, "image_input") and can(caps, "structured_outputs") and can(caps, "effort", "low")):
            found.append({"id": m["id"], "label": str(m.get("display_name") or m["id"])[:60], "line": m.get("line") or "",
                          "active": m.get("lifecycle", "active") == "active", "created": str(m.get("created_at", ""))})
    return sorted(found, key=lambda m: m["created"], reverse=True)


def price(model: str, line: str = "") -> tuple[float, float]:
    """By id (without its date), else by line; an unknown line counts as the dearest."""
    return PRICES.get(re.sub(r"-\d{8}$", "", model)) or PRICES.get(line or _line(model), PRICES["fable"])


def rank(found: list[dict], wanted: str) -> list[tuple[str, str]]:
    """Best first: the wanted line ("Automatic": Haiku), then cheaper ones. Never a dearer model (Saru, 26.12.2026) –
    not of the same line either: Haiku 4.5 costs ten times as much as Haiku 5.5."""
    line = next((m["line"] for m in found if m["id"] == wanted), "") or _line(wanted) or LINES[0]
    known, most = (*LINES, "fable"), price(wanted, line)
    lines = tuple(reversed(known[:known.index(line) + 1])) if line in known else (line, LINES[0])
    return [(x, m["id"]) for x in lines for on in (True, False) for m in found
            if m["line"] == x and m["active"] is on and price(m["id"], x) <= most]


def offline(wanted: str) -> list[tuple[str, str]]:
    line = _line(wanted) or LINES[0]
    return [(line, OFFLINE.get(line, OFFLINE["opus"]))]


def cost_usd(model: str, usage) -> float:
    p_in, p_out = price(model)
    u = usage if isinstance(usage, dict) else {}
    n_in = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) * 1.25
    n_in += (u.get("cache_read_input_tokens") or 0) * 0.1
    return (n_in * p_in + (u.get("output_tokens") or 0) * p_out) / 1_000_000


class Translator:
    """``post`` (like ``http.exchange``) and ``sleep`` are injectable for tests."""

    def __init__(self, api_key: str, model: str = OFFLINE["haiku"], target: str = "de", post=None, sleep=time.sleep,
                 replies: bool = False):
        if not api_key:
            raise TranslateError("key")
        self._key = api_key
        self.model = model if valid_model(model) else OFFLINE["haiku"]
        self.target = target
        self.replies = replies               # also ask for suggested answers
        self._post = post or http.exchange
        self._sleep = sleep

    def body(self, picture: str) -> dict:
        body = {
            "max_tokens": MAX_TOKENS_DEFAULT + (MORE_TOKENS if self.replies else 0),
            "messages": [{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": picture}},
                {"type": "text", "text": instruction(self.target)},
            ]}],
            "model": self.model,
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": schema(self.replies)}},
            "system": [{"type": "text", "text": system(self.replies), "cache_control": {"type": "ephemeral"}}],
        }
        if self.model in FALLBACK_MODELS:
            body["fallbacks"] = "default"
        return body

    def headers(self) -> dict:
        headers = {"Authorization": "Bearer " + self._key, "anthropic-version": API_VERSION, "Accept": "application/json"}
        if self.model in FALLBACK_MODELS:
            headers["anthropic-beta"] = FALLBACK_BETA
        return headers

    def request(self, img) -> Result:
        picture = base64.standard_b64encode(png_bytes(img)).decode("ascii")
        body, headers = self.body(picture), self.headers()
        for attempt in range(2):                     # one retry, like the SDK with max_retries=1
            try:
                status, data, answer_headers = self._post("POST", URL, headers, body, TIMEOUT_S)
            except http.Unread as e:
                raise TranslateError("answer", str(e)) from None
            except http.NetError as e:
                if attempt == 0:
                    self._sleep(_retry_wait({}))
                    continue
                raise TranslateError("net", str(e)) from None
            if status != 200 and attempt == 0:
                wait = _retry_wait(answer_headers) if _should_retry(status, answer_headers) else None
                if wait is not None:
                    self._sleep(wait)
                    continue
            break
        if status != 200:
            raise _error(status, data)
        with answered(lambda: cost_usd(self.model, data.get("usage"))):
            if data.get("stop_reason") == "refusal":
                raise TranslateError("refused")
            if data.get("stop_reason") == "schema_enforcement_failed":     # the 5.6 models say so themselves
                raise TranslateError("answer", "schema")
            content = data.get("content") if isinstance(data.get("content"), list) else []
            text = next((b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"), "")
            return Result(answer_lines(text if isinstance(text, str) else "", self.replies), cost_usd(self.model, data.get("usage")))


def _should_retry(status: int, headers: dict) -> bool:
    flag = headers.get("x-should-retry")
    if flag in ("true", "false"):                   # the server says so – obeyed, as by the SDK
        return flag == "true"
    return status in RETRY_STATUS or status >= 500


def _retry_wait(headers: dict) -> float | None:
    """Seconds before the retry: the server's ``retry-after-ms``/``retry-after`` (None = longer than
    ``MAX_RETRY_AFTER_S``, no retry), else the SDK's first back-off."""
    for name, scale in (("retry-after-ms", 0.001), ("retry-after", 1.0)):
        try:
            wait = float(headers[name]) * scale
        except (KeyError, TypeError, ValueError):
            continue
        if wait > 0:
            return wait if wait <= MAX_RETRY_AFTER_S else None
    return RETRY_WAIT_S * (1 - 0.25 * random.random())


def _message(data: dict) -> str:
    err = data.get("error") if isinstance(data, dict) else None
    return str(err.get("message", "")) if isinstance(err, dict) else ""


def _error(status: int, data: dict) -> TranslateError:
    """HTTP status → kind, as the SDK's exception classes were mapped; the key never reaches the log."""
    if status == 401:
        return TranslateError("key", str(status))
    if status == 403:                                # the key is right but may not do this
        return TranslateError("scope", str(status))
    if status == 429:
        return TranslateError("quota", str(status))
    if status == 404:
        return TranslateError("model", str(status))
    if status == 400 and "credit" in _message(data).lower():
        return TranslateError("credit", str(status))
    return TranslateError("busy" if status >= 500 else "other", str(status))
