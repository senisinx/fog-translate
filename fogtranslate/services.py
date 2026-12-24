"""The translation services the user can choose, and building the chosen one from the settings."""
from __future__ import annotations

from . import claude, gemini, models, ollama, openai
from .i18n import N_
from .translate import TranslateError

SERVICES = {                     # id → (label, sends to the internet)
    "claude": ("Claude (Anthropic)", True),
    "gemini": (N_("Gemini (Google, free tier available)"), True),
    "openai": ("ChatGPT (OpenAI)", True),
    "ollama": (N_("Ollama (local, offline)"), False),
}
DEFAULT = "claude"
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


ERRORS = {
    "key": N_("API key missing or invalid."),
    "quota": N_("Rate limit, quota or credit of the service reached."),
    "credit": N_("No API credit at the service – add credit there (a ChatGPT or Claude subscription is separate)."),
    "scope": N_("This API key may not send requests – give it full permissions at the service (not \"Read only\")."),
    "net": N_("No connection to the service."),
    "refused": N_("The service declined this request."),
    "answer": N_("Could not read the service's answer."),
    "model": N_("No usable model found (Ollama: \"ollama pull <model>\")."),
    "server": N_("Ollama is not running (or a different port is set)."),
    "busy": N_("The service is overloaded or has a problem – trying again soon."),
    "other": N_("Unexpected error (see log)."),
}
NOTICES = {
    "claude": N_("The picture of the marked area (it can show player names and other players' messages) is sent to "
               "Anthropic for translation – with your own API key, at your own cost."),
    "gemini": N_("The picture of the marked area (it can show player names and other players' messages) is sent to "
               "Google for translation. On the free tier Google may use the data to improve its products, and "
               "humans may read it."),
    "openai": N_("The picture of the marked area (it can show player names and other players' messages) is sent to "
               "OpenAI for translation – with your own API key, at your own cost."),
    "ollama": N_("Ollama runs on your PC – the picture never leaves it. Install Ollama (ollama.com) and pull a vision "
               "model, e.g. \"ollama pull qwen2.5vl:7b\" (about 6 GB, needs a GPU with 8 GB or more) or "
               "\"gemma3:4b\" for smaller cards."),
}


def is_cloud(service: str) -> bool:
    return SERVICES.get(service, SERVICES[DEFAULT])[1]


def model_choices(service: str) -> list[tuple[str, str]]:
    """(id, label) always offered in the model list; the window adds what ``list_models`` finds."""
    rest = [(m, m) for m in ollama.SUGGESTED] if service == "ollama" else list(MODULES[service].CHOICES.items())
    return [(models.AUTO, N_("Automatic (recommended)"))] + rest


def list_models(settings, service: str):
    """[(id, label)] the service offers now, or TranslateError. Blocking – call it from a thread. Sends the key
    only, never a picture."""
    try:
        if service == "ollama":
            return [(n, n) for n in ollama.installed_models(int(settings["ollama_port"]))]
        key = settings.api_key(service)
        if not key:
            return TranslateError("key")
        return [(m["id"], m["label"]) for m in MODULES[service].available(key)]
    except TranslateError as e:
        return e
    except Exception as e:
        import logging
        logging.getLogger(__name__).exception("Model list failed")
        return TranslateError("other", type(e).__name__)


def valid_model(service: str, model: str) -> bool:
    return model == models.AUTO or MODULES[service].valid_model(model)


def make(settings):
    """The translator for the chosen service (raises TranslateError("key") without a key); it finds its model
    itself, the same way for every service (``models.Chooser``)."""
    service = settings["service"]
    model = settings[MODEL_SETTING[service]]
    target = settings["target"]
    module = MODULES[service]
    if service == "ollama":
        port = int(settings["ollama_port"])
        return models.Chooser(model, lambda m: ollama.Translator(m, target, port), lambda: ollama.available(port),
                              ollama.rank, ollama.offline, ollama.STAND_IN)
    key = settings.api_key(service)
    if not key:
        raise TranslateError("key")
    return models.Chooser(model, lambda m: module.Translator(key, m, target), lambda: module.available(key),
                          module.rank, module.offline, module.STAND_IN)


def test_request(settings, make_translator=None):
    """"Test service": one request with the made-up ``translate.sample_picture`` (never the screen) → ``Result``
    with ``seconds`` set, or ``TranslateError``. Blocking – call it from a thread. One implementation for the
    window and the setup assistant (0.12: the assistant's copy did not count the request)."""
    import logging
    import time
    from . import translate
    t0 = time.monotonic()
    try:
        result = (make_translator or make)(settings).request(translate.sample_picture())
        result.seconds = time.monotonic() - t0
        return result
    except translate.TranslateError as e:
        return e
    except Exception as e:
        logging.getLogger(__name__).exception("Test failed")
        return translate.TranslateError("other", type(e).__name__)


def count_test(settings, outcome, now=None) -> None:
    """A test is a request (CLAUDE.md): counted like one – an answer with its cost, and an error the service
    charged for (``engine.BILLED_ERRORS``) – and saved."""
    from datetime import datetime
    from .engine import BILLED_ERRORS
    from .translate import TranslateError
    if isinstance(outcome, TranslateError):
        if outcome.kind not in BILLED_ERRORS:
            return
        usd = 0.0
    else:
        usd = outcome.cost_usd
    now = now or datetime.now()
    settings.count_request(now.strftime("%Y-%m-%d"), now.strftime("%Y-%m"), usd)
    settings.save()
