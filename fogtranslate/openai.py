"""ChatGPT's models over the OpenAI REST API (``api.openai.com``) – standard library only, through ``http.py``.

``POST /v1/responses`` with the picture, our fixed instruction and the answer format; ``store`` is off, so OpenAI
keeps no conversation. The key goes only in the ``Authorization`` header. A ChatGPT subscription does not include
the API – it needs its own key and credit.
"""
from __future__ import annotations

import base64
import re
import time
from datetime import date

from . import http
from .i18n import N_
from .translate import (MORE_TOKENS, Result, TranslateError, answer_lines, answered, instruction, png_bytes, schema,
                        system)

NAME = "openai"
HOST = "https://api.openai.com"
URL = HOST + "/v1/responses"
GET = POST = http.request         # ``services`` puts its check "key deleted?" before them
CHOICES = {                      # besides "Automatic", which is the newest Luna (fast and cheap)
    "gpt-terra-latest": N_("GPT Terra (better, dearer)"),
    "gpt-sol-latest": N_("GPT Sol (high quality, dearest)"),
}
LINES = ("luna", "nano", "mini", "terra", "sol", "astra")      # by price
NONE_LEFT = "dearer"                    # none of ``rank`` is left: the window stops and warns, as for Gemini
OFFLINE = {"luna": "gpt-6-luna", "terra": "gpt-6.1-terra", "sol": "gpt-6.2-sol", "astra": "gpt-6.3-astra"}
PRICES = {                       # $ per 1M input, $ per 1M output – by line, for the estimate
    "luna": (0.10, 0.50), "nano": (0.20, 1.25), "mini": (0.75, 4.50), "terra": (1.00, 5.00), "sol": (2.00, 10.00),
    "astra": (8.00, 40.00),
}
CACHED_SHARE = 0.1                      # what cached input costs of the full price (at most)
MAX_TOKENS = 8192                       # the model's thinking counts as output too
TIMEOUT_S = 30.0
LIST_TIMEOUT_S = 10.0
STAND_IN: dict = {}                      # overloaded: only another model of the same line steps in
RETRY_WAIT_S = 1.0                      # before the one retry (no answer, or the service is overloaded)
_MODEL_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-.")
_NAME = re.compile(r"gpt-(\d+(?:\.\d+)?)-(%s)(-\d{4}-\d\d-\d\d)?" % "|".join(LINES))


def valid_model(name: str) -> bool:
    return bool(name) and len(name) <= 64 and set(name) <= _MODEL_CHARS


def _line(name: str) -> str:
    return next((w for w in name.split("-") if w in LINES), "")


def available(api_key: str, get=http.request, today: date | None = None) -> list[dict]:
    """The GPT models this key can use, newest first; TranslateError. The list does not say what a model can do, so
    only the lines known to read pictures are taken; one with a shutdown date comes after the others."""
    try:
        status, data = get("GET", HOST + "/v1/models", {"Authorization": "Bearer " + api_key}, None, LIST_TIMEOUT_S)
    except http.NetError as e:
        raise TranslateError("net", str(e)) from None
    if status != 200:
        raise _error(status, data)
    now, found = (today or date.today()).isoformat(), []
    for m in data.get("data") if isinstance(data.get("data"), list) else []:
        name = str(m.get("id", "")) if isinstance(m, dict) else ""
        hit = _NAME.fullmatch(name)
        ends = str(m.get("shutdown_date") or "")[:10] if hit else ""
        if not hit or (ends and ends <= now):
            continue
        found.append({"id": name, "label": name, "line": hit[2], "stays": not ends,
                      "version": tuple(int(x) for x in hit[1].split("."))})
    return sorted(found, key=lambda m: (m["version"], -len(m["id"])), reverse=True)


def rank(found: list[dict], wanted: str) -> list[tuple[str, str]]:
    """Best first: the wanted line ("Automatic": Luna), then cheaper ones – never a dearer one (Saru, 26.12.2026)."""
    lines = tuple(reversed(LINES[:LINES.index(_line(wanted) or LINES[0]) + 1]))
    return [(x, m["id"]) for x in lines for stays in (True, False) for m in found
            if m["line"] == x and m["stays"] is stays]


def offline(wanted: str) -> list[tuple[str, str]]:
    line = _line(wanted)
    line = line if line in OFFLINE else "luna"
    return [(line, OFFLINE[line])]


def cost_usd(model: str, usage) -> float:
    p_in, p_out = PRICES.get(_line(model), PRICES["astra"])
    u = usage if isinstance(usage, dict) else {}
    details = u.get("input_tokens_details")
    n_in, cached = u.get("input_tokens") or 0, (details.get("cached_tokens") or 0) if isinstance(details, dict) else 0
    return ((n_in - cached * (1 - CACHED_SHARE)) * p_in + (u.get("output_tokens") or 0) * p_out) / 1_000_000


class Translator:
    """``post`` (like ``http.request``) and ``sleep`` are injectable for tests."""

    def __init__(self, api_key: str, model: str = OFFLINE["luna"], target: str = "de", post=http.request,
                 sleep=time.sleep, replies: bool = False):
        if not api_key:
            raise TranslateError("key")
        self._key = api_key
        self.model = model if valid_model(model) else OFFLINE["luna"]
        self.target = target
        self.replies = replies               # also ask for suggested answers
        self._post = post
        self._sleep = sleep

    def body(self, picture: str) -> dict:
        return {
            "model": self.model,
            "instructions": system(self.replies),
            "input": [{"role": "user", "content": [
                {"type": "input_image", "image_url": "data:image/png;base64," + picture, "detail": "auto"},
                {"type": "input_text", "text": instruction(self.target)},
            ]}],
            "text": {"format": {"type": "json_schema", "name": "chat_lines", "strict": True,
                                "schema": schema(self.replies)}},
            "reasoning": {"effort": "low"},                 # the lowest that every line takes
            "max_output_tokens": MAX_TOKENS + (MORE_TOKENS if self.replies else 0),
            "store": False,
        }

    def request(self, img) -> Result:
        body = self.body(base64.standard_b64encode(png_bytes(img)).decode("ascii"))
        for attempt in range(2):
            try:
                status, data = self._post("POST", URL, {"Authorization": "Bearer " + self._key}, body, TIMEOUT_S)
            except http.Unread as e:
                raise TranslateError("answer", str(e)) from None
            except http.NetError as e:
                if attempt:
                    raise TranslateError("net", str(e)) from None
                status, data = 0, {}
            if attempt == 0 and (status == 0 or status >= 500):
                self._sleep(RETRY_WAIT_S)
                continue
            break
        if status != 200:
            raise _error(status, data)
        with answered(lambda: cost_usd(self.model, data.get("usage"))):
            output = data.get("output") if isinstance(data.get("output"), list) else []
            parts = [p for item in output if isinstance(item, dict) and item.get("type") == "message"
                     for p in (item.get("content") or []) if isinstance(p, dict)]
            why = data.get("incomplete_details")
            if (any(p.get("type") == "refusal" for p in parts)
                    or (isinstance(why, dict) and why.get("reason") == "content_filter")):
                raise TranslateError("refused")
            text = "".join(str(p.get("text", "")) for p in parts if p.get("type") == "output_text")
            return Result(answer_lines(text, self.replies), cost_usd(self.model, data.get("usage")))


def _error(status: int, data: dict) -> TranslateError:
    err = data.get("error") if isinstance(data.get("error"), dict) else {}
    code = str(err.get("code") or "")
    if status in (401, 403):                                # a key can be limited to certain permissions
        scope = re.search(r"insufficient permissions|missing scopes", str(err.get("message", "")), re.I)
        return TranslateError("scope" if scope else "key", str(status))
    if status == 429:                                       # too many requests, a spend limit, or no credit
        kind = "credit" if code in ("credit_balance_exhausted", "insufficient_quota") else "quota"
        return TranslateError(kind, "429 " + re.sub(r"[^a-z_]", "", code)[:40])
    if status == 404 or code == "model_not_found":
        return TranslateError("model", str(status))
    return TranslateError("busy" if status >= 500 else "other", str(status))
