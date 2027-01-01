"""Google Gemini over its REST API (``generativelanguage.googleapis.com``) – standard library only.

The key goes in the ``x-goog-api-key`` header (never in the URL, so it is in no log or proxy line). Only for keys of a
project with active billing and users of 18 or older (FTR-0004): ``services`` asks Google nothing before that is confirmed.

``store`` is off in every request (FTR-0011): for projects created since 26.10.2026 Google otherwise keeps pictures and
answers in the project for up to 55 days. It goes before the project's own setting. Never sent without it: if Google
refuses the field, the translation stops (error "store").
"""
from __future__ import annotations

import base64
import re
import time

from . import http
from .i18n import N_
from .translate import Result, TranslateError, answer_lines, answered, instruction, png_bytes, schema, system

NAME = "gemini"
HOST = "https://generativelanguage.googleapis.com"
GET = POST = http.request         # ``services`` puts its check "key deleted?" before them
CHOICES = {                      # besides "Automatic", which is the newest Flash
    "gemini-flash-lite-latest": N_("Gemini Flash-Lite (fastest, weaker)"),
    "gemini-pro-latest": N_("Gemini Pro (best quality, dearer)"),
}
DEFAULT_MODEL = "gemini-flash-latest"      # Google's own alias – used only when there is no list to be had
FAMILIES = ("flash", "flash-lite", "pro")
_NAME = re.compile(r"gemini-(\d+(?:\.\d+)?)-(flash-lite|flash|pro)(-\d{3})?(-preview(?:-[\d-]+)?)?")
_NOT_CHAT = ("image", "tts", "live", "audio", "embedding", "robotics", "computer", "customtools", "pro", "video",
             "latest", "thinking", "exp")      # words in the names of models for something else (or of no use here)
PRICES = {                       # $ per 1M input, output (with thinking) – by family, for the estimate (26.12.2026; Flash
    "flash": (1.50, 7.50), "flash-lite": (0.30, 2.50), "pro": (2.00, 12.00),   # as from 1.1.2027, half of it before)
    "other": (4.00, 20.00)}      # a new kind of name: the dearest there is
CACHED_SHARE = 0.1               # what cached input costs of the full price
LIST_TIMEOUT_S = 10.0
NONE_LEFT = "dearer"             # the error when none of ``rank`` is left: the window stops and warns (services.ERRORS)
STAND_IN = {"flash": ("flash", "flash-lite"), "pro": ("pro", "flash", "flash-lite")}   # overloaded: never a dearer one
TIMEOUT_S = 15.0                 # an answer takes about 2 s; one took 56 s and held up the whole chat (0.12)
TIMEOUT_PRO_S = 45.0             # the Pro models think longer
RETRY_WAIT_S = 1.0               # before the one retry (no answer, or the service is overloaded)
_MODEL_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-.")


def valid_model(name: str) -> bool:
    return bool(name) and len(name) <= 64 and set(name) <= _MODEL_CHARS


def available(api_key: str, get=http.request) -> list[dict]:
    """The models that answer ``generateContent`` and read pictures as far as the name tells (the list does not
    say), newest first; TranslateError."""
    try:
        status, data = get("GET", HOST + "/v1beta/models?pageSize=1000", {"x-goog-api-key": api_key}, None,
                           LIST_TIMEOUT_S)
    except http.NetError as e:
        raise TranslateError("net", str(e)) from None
    if status != 200:
        raise _error(status, data)
    found = []
    for m in data.get("models") if isinstance(data.get("models"), list) else []:
        if not isinstance(m, dict) or "generateContent" not in (m.get("supportedGenerationMethods") or []):
            continue
        name = str(m.get("name", "")).removeprefix("models/")
        hit = _NAME.fullmatch(name)
        if hit:
            family, version, stable = hit[2], tuple(int(x) for x in hit[1].split(".")), not hit[4]
        elif valid_model(name) and name.startswith("gemini-") and not any(w in name for w in _NOT_CHAT + FAMILIES):
            family, version, stable = "other", (0,), "preview" not in name      # a new kind of name
        else:
            continue
        found.append({"id": name, "label": str(m.get("displayName") or name)[:60], "family": family,
                      "version": version, "stable": stable})
    return sorted(found, key=lambda m: (m["version"], m["stable"], -len(m["id"])), reverse=True)


def _family(wanted: str) -> str:
    return next((f for f in ("flash-lite", "flash", "pro") if "-" + f in wanted), "flash")


def rank(found: list[dict], wanted: str) -> list[tuple[str, str]]:
    """Best first: the wanted family (finished models before previews), then cheaper ones. Never a dearer one – not Pro,
    not a new kind of name (Carbon …), not Flash for Flash-Lite: every request costs money (Saru, 26.12.2026)."""
    first = _family(wanted)
    families = (first, *STAND_IN.get(first, ())[1:])
    return [(f, m["id"]) for f in families for stable in (True, False) for m in found
            if m["family"] == f and m["stable"] is stable]


def offline(wanted: str) -> list[tuple[str, str]]:
    family = _family(wanted)
    return [(f, "gemini-" + f + "-latest") for f in (family, *STAND_IN.get(family, ())[1:])]


def cost_usd(model: str, usage) -> float:
    u = usage if isinstance(usage, dict) else {}

    def n(name):
        v = u.get(name)
        return v if isinstance(v, int) and v > 0 else 0
    hit = next((f for f in ("flash-lite", "flash", "pro") if "-" + f in model), "other")
    p_in, p_out = PRICES[hit]
    cached = min(n("cachedContentTokenCount"), n("promptTokenCount"))            # part of the prompt; thoughts are extra
    return ((n("promptTokenCount") - cached * (1 - CACHED_SHARE)) * p_in
            + (n("candidatesTokenCount") + n("thoughtsTokenCount")) * p_out) / 1_000_000


def _openapi(schema):
    """JSON Schema → the OpenAPI subset of the older ``responseSchema`` field (no additionalProperties)."""
    if isinstance(schema, dict):
        return {k: _openapi(v) for k, v in schema.items() if k != "additionalProperties"}
    if isinstance(schema, list):
        return [_openapi(v) for v in schema]
    return schema


class Translator:
    def __init__(self, api_key: str, model: str = DEFAULT_MODEL, target: str = "de", post=http.request,
                 sleep=time.sleep, replies: bool = False):
        if not api_key:
            raise TranslateError("key")
        self._key = api_key
        self.model = model if valid_model(model) else DEFAULT_MODEL
        self.target = target
        self.replies = replies               # also ask for suggested answers
        self._post = post
        self._sleep = sleep
        self.timeout = TIMEOUT_PRO_S if "-pro" in self.model else TIMEOUT_S
        self.retry = True                 # once more when overloaded (off when another model steps in instead)
        # Flash thinks at "medium" by default, which takes too long for a chat; Flash-Lite hardly thinks as it is
        self._think_less = "-flash" in self.model and "-lite" not in self.model
        self._json_schema = True          # newer field; falls back once to responseSchema if refused

    def _body(self, picture: str) -> dict:
        config = {"responseMimeType": "application/json"}
        if self._think_less:
            config["thinkingConfig"] = {"thinkingLevel": "low"}
        if self._json_schema:
            config["responseJsonSchema"] = schema(self.replies)
        else:
            config["responseSchema"] = _openapi(schema(self.replies))
        return {
            "systemInstruction": {"parts": [{"text": system(self.replies)}]},
            "contents": [{"role": "user", "parts": [
                {"inlineData": {"mimeType": "image/png", "data": picture}},
                {"text": instruction(self.target)},
            ]}],
            "generationConfig": config,
            "store": False,
        }

    def request(self, img) -> Result:
        picture = base64.standard_b64encode(png_bytes(img)).decode("ascii")
        url = HOST + "/v1beta/models/" + self.model + ":generateContent"
        retried = not self.retry
        while True:
            try:
                status, data = self._post("POST", url, {"x-goog-api-key": self._key}, self._body(picture),
                                          self.timeout)
            except http.Unread as e:
                raise TranslateError("answer", str(e)) from None
            except http.NetError as e:
                if retried:
                    raise TranslateError("net", str(e)) from None
                status, data = 0, {}
            if (status == 0 or status >= 500) and not retried:
                retried = True
                self._sleep(RETRY_WAIT_S)
                continue
            if status == 400 and _store_refused(data):
                raise TranslateError("store", "400")         # before the fallbacks: never again without the field
            if status == 400 and self._think_less and re.search("thinking", _message(data), re.I):
                self._think_less = False                     # an older model without levels
                continue
            if status == 400 and self._json_schema and "responseJsonSchema" in _message(data):
                self._json_schema = False
                continue
            break
        if status != 200:
            raise _error(status, data)
        with answered(lambda: cost_usd(self.model, data.get("usageMetadata"))):
            feedback = data.get("promptFeedback") or {}
            if feedback.get("blockReason"):
                raise TranslateError("refused")
            candidates = data.get("candidates") or []
            if not candidates:
                raise TranslateError("answer")
            cand = candidates[0] if isinstance(candidates[0], dict) else {}
            if cand.get("finishReason") in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"):
                raise TranslateError("refused")
            parts = (cand.get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought"))
            return Result(answer_lines(text, self.replies), cost_usd(self.model, data.get("usageMetadata")))


def _message(data: dict) -> str:
    err = data.get("error") if isinstance(data, dict) else None
    return str(err.get("message", "")) if isinstance(err, dict) else ""


def _store_refused(data: dict) -> bool:
    err = data.get("error") if isinstance(data, dict) else None
    details = err.get("details") if isinstance(err, dict) else None
    fields = [v.get("field") for d in (details if isinstance(details, list) else []) if isinstance(d, dict)
              for v in (d.get("fieldViolations") if isinstance(d.get("fieldViolations"), list) else [])
              if isinstance(v, dict)]
    return "store" in fields or bool(re.search(r"\bstore\b", _message(data)))


def _error(status: int, data: dict) -> TranslateError:
    err = data.get("error") if isinstance(data.get("error"), dict) else {}
    reasons = {str(d.get("reason", "")) for d in err.get("details", []) if isinstance(d, dict)}
    if status in (401, 403) or "API_KEY_INVALID" in reasons:
        return TranslateError("key", str(status))
    if status == 429:
        return TranslateError("quota", str(status))
    gone = re.search(r"\bmodel", _message(data), re.I) and re.search(r"not found|no longer|not supported|deprecated",
                                                                      _message(data), re.I)
    if status == 404 or (status == 400 and gone and "response" not in _message(data)):
        return TranslateError("model", str(status))
    return TranslateError("busy" if status >= 500 else "other", str(status))
