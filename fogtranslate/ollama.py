"""A local model in Ollama (https://ollama.com) – nothing leaves the PC.

Only ever ``http://127.0.0.1:<port>`` (``HOST`` fixed, never configurable; the port is a setting). The model must
read pictures (a vision model such as qwen2.5vl or gemma3); the user pulls it with ``ollama pull``.
"""
from __future__ import annotations

import base64
from typing import NamedTuple

from . import http
from .translate import Result, TranslateError, answer_lines, answered, instruction, png_bytes, schema, system

NAME = "ollama"
HOST = "127.0.0.1"
DEFAULT_PORT = 11434
DEFAULT_MODEL = "qwen2.5vl:7b"
SUGGESTED = ("qwen2.5vl:7b", "gemma3:12b", "qwen2.5vl:3b", "gemma3:4b")
DOWNLOAD_GB = {"qwen2.5vl:7b": 6.0, "qwen2.5vl:3b": 3.2, "gemma3:12b": 8.2, "gemma3:4b": 3.4}      # ollama.com, 28.12.2026
TIMEOUT_S = 180.0                 # the first request loads the model
_MODEL_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-._:/")


def valid_model(name: str) -> bool:
    return bool(name) and len(name) <= 100 and set(name.lower()) <= _MODEL_CHARS and ".." not in name


def base_url(port: int) -> str:
    port = int(port)
    if not 1 <= port <= 65535:
        port = DEFAULT_PORT
    return "http://%s:%d" % (HOST, port)


def _passed_on(m: dict) -> bool:
    """Ollama only passes this model on to a server ("…-cloud"): the picture must not leave the PC."""
    return bool(m.get("remote_host") or m.get("remote_model") or m["name"].lower().endswith("cloud"))


def _listed(port: int, get) -> list[dict]:
    """All models in the local Ollama; TranslateError("server") if it does not run."""
    try:
        status, data = get("GET", base_url(port) + "/api/tags", None, None, 5.0)
    except http.NetError as e:
        raise TranslateError("server", str(e)) from None
    if status != 200 or "models" not in data:            # … or another program answers on this port
        raise TranslateError("server", str(status))
    return [m for m in data.get("models") or [] if isinstance(m, dict) and valid_model(str(m.get("name", "")))]


def _pulled(port: int, get) -> list[dict]:
    """… without those it passes on."""
    return [m for m in _listed(port, get) if not _passed_on(m)]


def _full_name(name: str) -> str:
    """As Ollama lists it: what is typed may leave out the tag or name the library."""
    name = name.lower().removeprefix("registry.ollama.ai/").removeprefix("library/")
    return name if ":" in name.rsplit("/", 1)[-1] else name + ":latest"


def only_here(model: str, port: int, get=http.request) -> None:
    """Before a picture goes to ``model``, however it was chosen: TranslateError("model") unless it is on this PC."""
    found = [] if _passed_on({"name": model}) else [m for m in _listed(port, get) if _full_name(m["name"]) == _full_name(model)]
    if not found or any(map(_passed_on, found)):
        raise TranslateError("model", model)


def available(port: int = DEFAULT_PORT, ask=http.request) -> list[dict]:
    """The pulled models that read pictures; TranslateError("server")."""
    return _reading_pictures(_pulled(port, ask), port, ask)


def _reading_pictures(pulled: list[dict], port: int, ask) -> list[dict]:
    found = []
    for m in pulled:
        caps = m.get("capabilities")
        if not isinstance(caps, list):                   # an older Ollama says it only model by model
            try:
                caps = ask("POST", base_url(port) + "/api/show", None, {"model": m["name"]}, 5.0)[1].get("capabilities")
            except http.NetError:
                caps = None
        known = m["name"].split(":")[0] in {s.split(":")[0] for s in SUGGESTED}
        if "vision" in caps if isinstance(caps, list) else known:
            found.append({"id": m["name"], "label": m["name"]})
    return found


def rank(found: list[dict], wanted: str) -> list[tuple[str, str]]:
    """The suggested models first, in our order, then any other that reads pictures."""
    names = [m["id"] for m in found]
    return [("", n) for n in sorted(names, key=lambda n: SUGGESTED.index(n) if n in SUGGESTED else len(SUGGESTED))]


def offline(wanted: str) -> list[tuple[str, str]]:
    return []


class Look(NamedTuple):
    """How far the setup is: ``kind`` "server" (no answer), "model" (none that reads pictures), "text" (``model``, the one
    set in the program, reads none) or "ready" (``model``)."""
    kind: str
    model: str = ""


def look(port: int, wanted: str, ask=http.request) -> Look:
    """For the setup assistant: is there anything left to do before ``wanted`` (a model or automatic) can read a
    picture? Asks Ollama for its models only; blocking – call it from a thread."""
    try:
        pulled = _pulled(port, ask)
    except TranslateError:
        return Look("server")
    found = _reading_pictures(pulled, port, ask)
    names = [m["id"] for m in found]
    if wanted in names:
        return Look("ready", wanted)
    if wanted in [m["name"] for m in pulled]:                # it is asked first, whatever else is there
        return Look("text", wanted)
    if not names:
        return Look("model")
    return Look("ready", rank(found, wanted)[0][1])


def installed_models(port: int = DEFAULT_PORT, get=http.request) -> list[str]:
    """Names of the models pulled in the local Ollama; [] if it does not run."""
    try:
        return sorted(m["name"] for m in _pulled(port, get))
    except TranslateError:
        return []


STAND_IN: dict = {}              # a local model that is slow stays: loading another one takes longer still


class Translator:
    def __init__(self, model: str = DEFAULT_MODEL, target: str = "de", port: int = DEFAULT_PORT,
                 post=http.request, replies: bool = False):
        self.model = model if valid_model(model) else DEFAULT_MODEL
        self.target = target
        self.replies = replies               # also ask for suggested answers
        self.url = base_url(port) + "/api/chat"
        self._post = post

    def request(self, img) -> Result:
        picture = base64.standard_b64encode(png_bytes(img)).decode("ascii")
        body = {
            "model": self.model,
            "stream": False,
            "format": schema(self.replies),
            "options": {"temperature": 0.2},
            "messages": [
                {"role": "system", "content": system(self.replies)},
                {"role": "user", "content": instruction(self.target), "images": [picture]},
            ],
        }
        try:
            status, data = self._post("POST", self.url, None, body, TIMEOUT_S)
        except http.Unread as e:
            raise TranslateError("answer", str(e)) from None
        except http.NetError as e:
            raise TranslateError("server", str(e)) from None
        if status == 404:
            raise TranslateError("model", self.model)
        if status != 200:
            raise TranslateError("other", str(status))
        with answered():
            text = (data.get("message") or {}).get("content", "")
            return Result(answer_lines(text, self.replies), 0.0)
