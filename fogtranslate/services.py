"""The translation services the user can choose, and building the chosen one from the settings."""
from __future__ import annotations

import functools
import threading
import time

from . import claude, gemini, i18n, models, ollama, openai
from .engine import BILLED_ERRORS, SERVICE_GAP_S
from .errlog import where
from .i18n import N_, tr
from .translate import NotSent, TranslateError

SERVICES = {                     # id → (label, sends to the internet)
    "claude": ("Claude (Anthropic)", True),
    "gemini": (N_("Gemini (Google, paid key only)"), True),
    "openai": ("ChatGPT (OpenAI)", True),
    "ollama": (N_("Ollama (local, offline)"), False),
}
DEFAULT = "claude"
_SENDING = threading.Lock()
KEY_SETTING = {"claude": "claude_key", "gemini": "gemini_key", "openai": "openai_key"}
MODEL_SETTING = {"claude": "claude_model", "gemini": "gemini_model", "openai": "openai_model",
                 "ollama": "ollama_model"}
MODULES = {"claude": claude, "gemini": gemini, "openai": openai, "ollama": ollama}
# before 0.14 the settings held names of models – the former defaults and choices become what they stood for
OLD_MODELS = {"claude-haiku-5-5": models.AUTO, "claude-sonnet-5-5": "claude-sonnet-latest",
              "claude-opus-5-5": "claude-opus-latest", "gemini-flash-latest": models.AUTO,
              ollama.DEFAULT_MODEL: models.AUTO}
KEY_URL = {"claude": "https://console.anthropic.com/settings/keys", "gemini": "https://aistudio.google.com/apikey",
           "openai": "https://platform.openai.com/api-keys"}
# FTR-0004 (Google's Gemini API terms of 23.03.2026: only the paid service for users in the EEA, Switzerland and the UK,
# 18 or older – asked of everybody, the program does not know the country): what a confirmation is stored as. Another
# name than the service's, so the confirmation of 0.1 to 0.16, which said nothing of it, does not count any more.
CONFIRMED_AS = {"gemini": "gemini-billing-18"}
BILLING_URL = {"gemini": "https://aistudio.google.com/billing"}
PRIVACY_URL = "https://github.com/senisinx/fog-translate/blob/main/PRIVACY.md"
ACCEPT = {"gemini": N_("Billing is active and I am 18 or older")}      # the box to tick; "I understand" for the others


ERRORS = {
    "notice": N_("Please confirm the notice for this service first."),
    "key": N_("API key missing or invalid."),
    "quota": N_("Rate limit, quota or credit of the service reached."),
    "credit": N_("No API credit at the service – add credit there (a ChatGPT or Claude subscription is separate)."),
    "scope": N_("This API key may not send requests – check its permissions at the service."),
    "net": N_("No connection to the service."),
    "refused": N_("The service declined this request."),
    "answer": N_("Could not read the service's answer."),
    "model": N_("No usable model found (Ollama: \"ollama pull <model>\")."),
    "dearer": N_("No equally cheap model is available – stopped, so that no dearer one is used."),
    "store": N_("Google did not accept “do not store” – stopped, so that nothing of the chat is stored there."),
    "server": N_("Ollama is not running (or a different port is set)."),
    "busy": N_("The service is overloaded or has a problem – trying again soon."),
    "other": N_("Unexpected error (see log)."),
}
NOTICES = {
    "claude": N_("The picture of the marked area (it can show player names and other players' messages) is sent to "
               "Anthropic for translation – with your own API key, at your own cost."),
    "gemini": N_("Only with a paid API key: it must belong to a Google project with active billing, and you must be at "
               "least 18 years old. Fog Translate cannot check whether billing is active. The picture of the marked "
               "area (it can show player names and other players' messages) is sent to Google for translation – with "
               "your own API key, at your own cost."),
    "openai": N_("The picture of the marked area (it can show player names and other players' messages) is sent to "
               "OpenAI for translation – with your own API key, at your own cost."),
    "ollama": N_("Ollama runs on your PC – the picture never leaves it. Install Ollama (ollama.com) and pull a vision "
               "model, e.g. \"ollama pull qwen2.5vl:7b\" (6.0 GB download, needs a GPU with 8 GB or more) or "
               "\"gemma3:4b\" (3.4 GB download) for smaller cards."),
}


def is_cloud(service: str) -> bool:
    return SERVICES.get(service, SERVICES[DEFAULT])[1]


def confirmation(service: str) -> str:
    return CONFIRMED_AS.get(service, service)


def _confirmed(settings, service: str):
    """Not one request to Google – not even for its list of models, the test or ``--test`` – before the notice about
    billing and age is confirmed. (For the others the window asks before the first picture, as before.)"""
    if service in CONFIRMED_AS and not settings.accepted(service):
        raise TranslateError("notice")


def _only_while_kept(settings, service: str, send):
    """``send`` until the service's key is replaced or deleted, then TranslateError("key"). Asked before every single
    request: a test, a list of models or a second try may be under way in a thread meanwhile (FTR-0008)."""
    before = settings.key_changes.get(service, 0)

    def call(*args, **kwargs):
        if settings.key_changes.get(service, 0) != before:
            raise TranslateError("key")
        try:
            return send(*args, **kwargs)
        except NotSent as e:
            raise TranslateError("other", str(e)) from None      # never sent, so never counted
    return call


def _only_while_chosen(settings, service: str, send):
    """``send`` until the user chooses another service: finding the model or a second try can take seconds, and the
    picture must not go to the one before then."""
    def call(*args, **kwargs):
        if settings["service"] != service:
            raise TranslateError("changed")          # never sent, so never counted
        return send(*args, **kwargs)
    return call


def _only_while_confirmed(settings, service: str, send):
    """``send`` until the user takes the confirmation back: it holds for what is already under way, too."""
    def call(*args, **kwargs):
        _confirmed(settings, service)
        if service in settings.withdrawn:
            raise TranslateError("notice")           # never sent, so never counted
        return send(*args, **kwargs)
    return call


def _only_here(port: int, send):
    """``send`` to a model of Ollama that is on this PC, also when its name was typed by hand. Each is looked for until it was
    found once: a list that fails later must not keep a picture back."""
    here = set()

    def call(method, url, headers, body, *args):
        if body["model"] not in here:
            ollama.only_here(body["model"], port, lambda *a: ollama.http.request(*a))
            here.add(body["model"])
        return send(method, url, headers, body, *args)
    return call


class _NotYet(Exception):
    """Its turn comes in ``rest`` seconds."""

    def __init__(self, rest: float):
        super().__init__()
        self.rest = rest


def model_choices(service: str) -> list[tuple[str, str]]:
    """(id, label) always offered in the model list; the window adds what ``list_models`` finds."""
    rest = ([(m, ollama_label(m)) for m in ollama.SUGGESTED] if service == "ollama"
            else list(MODULES[service].CHOICES.items()))
    return [(models.AUTO, N_("Automatic (recommended)"))] + rest


def ollama_label(model: str) -> str:
    """A model to pull, with the size of its download where it is known."""
    size = ollama.DOWNLOAD_GB.get(model)
    if not size:
        return model
    number = "%.1f" % size
    return tr("%s (%s GB download)") % (model, number.replace(".", ",") if i18n.current() in ("de", "it", "ru") else number)


class Pulled(list):
    """The models in Ollama. ``pictures``: at least one of them reads pictures."""
    pictures = True


def _pulled_models(port: int) -> Pulled:
    found = Pulled((n, n) for n in ollama.installed_models(port))
    try:
        found.pictures = bool(ollama.available(port))
    except TranslateError:
        if not found:
            raise                                    # Ollama does not answer – not the same as "no model yet"
    return found


def list_models(settings, service: str):
    """[(id, label)] the service offers now, or TranslateError. Blocking – call it from a thread. Sends the key
    only, never a picture."""
    try:
        if service == "ollama":
            return _pulled_models(int(settings["ollama_port"]))
        _confirmed(settings, service)
        get = _only_while_kept(settings, service, MODULES[service].GET)     # before the key is read
        if service in CONFIRMED_AS:
            get = _only_while_confirmed(settings, service, get)
        key = settings.api_key(service)
        if not key:
            return TranslateError("key")
        return [(m["id"], m["label"]) for m in MODULES[service].available(key, get)]
    except TranslateError as e:
        return e
    except Exception as e:
        import logging
        logging.getLogger(__name__).error("Model list failed: %s", where(e))
        return TranslateError("other", type(e).__name__)


def valid_model(service: str, model: str) -> bool:
    return model == models.AUTO or MODULES[service].valid_model(model)


def make(settings, service: str = ""):
    """The translator for the chosen service (raises TranslateError("key") without a key); it finds its model
    itself, the same way for every service (``models.Chooser``). ``service``: the one chosen at the click – a thread
    begins later, and another one may be chosen by then. A translation keeps its distance (``SERVICE_GAP_S``) also from what
    others sent meanwhile: it waits here, in its thread, with everything it has to show. A test (``Chooser.test``) goes out at
    once."""
    service = service or settings["service"]
    model = settings[MODEL_SETTING[service]]
    target = settings["target"]
    module = MODULES[service]
    asker: list = []                         # [the chooser, the one for the suggested answers]: each has its own way out

    def watched(who: int, send, *args, **kwargs):      # the last step before it goes out
        if asker[who].stopped.is_set():
            raise TranslateError("changed")  # never sent, so never counted
        try:
            return send(*args, **kwargs)
        except ollama.http.NoAnswer:
            asker[who].unanswered = True     # also when the next try is answered with an error, or does not go out
            raise

    def complete(chooser, build):            # ``build(who)``: a model's translator on the way out of that one
        chooser.area = lambda: settings["region"]
        asker.append(chooser)
        if settings["suggest_replies"]:
            chooser.answerer = models.Answerer(chooser, build(1))
            asker.append(chooser.answerer)
        return chooser
    if service == "ollama":
        port = int(settings["ollama_port"])

        def local(who: int):
            post = _only_here(port, _only_while_chosen(settings, service, lambda *a, **kw: watched(who, ollama.http.request, *a, **kw)))
            return lambda m: ollama.Translator(m, target, port, post)
        return complete(models.Chooser(model, local(0), lambda: ollama.available(port), ollama.rank, ollama.offline,
                                       ollama.STAND_IN), local)
    _confirmed(settings, service)

    def noted(who: int, *args, **kwargs):
        chooser = asker[who]
        if service in SERVICE_GAP_S and not chooser.stopped.is_set():
            with _SENDING:                   # one after the other: the second sees when the first went out
                now = time.monotonic()
                rest = settings.went_out.get(service, -1e9) + SERVICE_GAP_S[service] - now
                if chooser.first and not chooser.test and rest > 0:
                    raise _NotYet(rest)      # a test, or another translator, was faster
                chooser.first, chooser.sent_at, settings.went_out[service] = False, now, now
        return watched(who, module.POST, *args, **kwargs)

    def in_turn(who: int, send):
        """After the wait everything is looked at again: the area, service, confirmation, key, "Stop" (that also ends the
        wait)."""
        def call(*args, **kwargs):
            while True:
                try:
                    return send(*args, **kwargs)
                except _NotYet as e:
                    chooser = asker[who]
                    chooser.stopped.wait(e.rest)
                    if settings["region"] is not chooser.pictured:       # marked again (``Engine.new_area``): not this picture
                        raise TranslateError("changed") from None
        return call

    def kept(send):
        return _only_while_kept(settings, service, send)
    get, posts = kept(module.GET), [                             # before the key is read
        in_turn(who, _only_while_confirmed(settings, service, _only_while_chosen(
            settings, service, kept(functools.partial(noted, who))))) for who in (0, 1)]
    if service in CONFIRMED_AS:
        get = _only_while_confirmed(settings, service, get)
    key = settings.api_key(service)
    if not key:
        raise TranslateError("key")

    def build(who: int):
        return lambda m: module.Translator(key, m, target, post=posts[who])
    return complete(models.Chooser(model, build(0), lambda: module.available(key, get), module.rank, module.offline,
                                   module.STAND_IN, none_left=getattr(module, "NONE_LEFT", "model")), build)


def _make_for_test(settings, service: str):
    """Only while the service of the click is still the chosen one, and only with its confirmation."""
    if settings["service"] != service:
        raise TranslateError("changed")
    if not settings.accepted(service):
        raise TranslateError("notice")
    translator = make(settings, service)
    translator.test = True
    return translator


def test_request(settings, make_translator=None, service: str = ""):
    """"Test service": one request with the made-up ``translate.sample_picture`` (never the screen) → ``Result``
    with ``seconds`` set, or ``TranslateError``. Blocking – call it from a thread. One implementation for the
    window and the setup assistant (0.12: the assistant's copy did not count the request). ``service``: the one the
    test was clicked for."""
    import logging
    from . import translate
    t0, translator = time.monotonic(), None
    try:
        translator = (make_translator(settings) if make_translator
                      else _make_for_test(settings, service or settings["service"]))
        outcome = translator.request(translate.sample_picture())
        outcome.seconds = time.monotonic() - t0
    except translate.TranslateError as e:
        outcome = e
    except Exception as e:
        logging.getLogger(__name__).error("Test failed: %s", where(e))
        outcome = translate.TranslateError("other", type(e).__name__)
        outcome.unanswered = getattr(translator, "unanswered", False)
    outcome.sent_at = getattr(translator, "sent_at", -1e9)       # the next translation keeps its distance (``SERVICE_GAP_S``)
    return outcome


def count_test(settings, outcome, now=None) -> bool:
    """A test is a request (CLAUDE.md): counted like one – an answer with its cost, and an error the service
    charged for (``engine.BILLED_ERRORS``) or may have charged for (``unanswered``) – and saved. ``outcome``
    None: the window closes before the answer came; nobody will tell whether it was charged, so it counts, without a
    cost. False: counted, but not saved."""
    from datetime import datetime
    if isinstance(outcome, TranslateError) and outcome.kind not in BILLED_ERRORS and not outcome.unanswered:
        return True
    now = now or datetime.now()
    settings.count_request(now.strftime("%Y-%m-%d"), now.strftime("%Y-%m"), outcome.cost_usd if outcome else 0.0)
    return settings.save()


def settle_test(settings, engine, test, outcome=None) -> None:
    """Count a test and give its place back – in this order: nothing slips below the limit in between."""
    try:
        count_test(settings, outcome)
    finally:
        engine.give_back(test, outcome)


def at_cap(settings, under_way: int = 0) -> bool:
    """The daily limit is reached: a test is not sent either. ``under_way``: requests not counted yet."""
    from datetime import datetime
    return settings.requests_today(datetime.now().strftime("%Y-%m-%d")) + under_way >= int(settings["daily_cap"])
