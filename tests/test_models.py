"""The model is found out from the service – the same way for Claude, Gemini and Ollama (0.14)."""
import json

import pytest

from fogtranslate import claude, gemini, http, models, ollama, openai, services
from fogtranslate.config import Settings
from fogtranslate.translate import Result, TranslateError


def _yes(**more):
    return {"image_input": {"supported": True}, "structured_outputs": {"supported": True},
            "effort": {"supported": True, "low": {"supported": True}}, **more}


def _claude(mid, line, created, lifecycle="active", **caps):
    return {"id": mid, "line": line, "created_at": created, "lifecycle": lifecycle, "display_name": mid.title(),
            "capabilities": _yes(**caps)}


CLAUDE = {"data": [
    _claude("claude-opus-6", "opus", "2027-05-01"), _claude("claude-fable-6", "fable", "2027-04-01"),
    _claude("claude-haiku-7", "haiku", "2027-03-01", image_input={"supported": False}),
    _claude("claude-haiku-6", "haiku", "2027-02-01"), _claude("claude-sonnet-6", "sonnet", "2027-01-01"),
    _claude("claude-haiku-5-5", "haiku", "2026-10-07", "deprecated"),
    _claude("claude-haiku-4-5", "haiku", "2025-10-01", "retired")]}
GEMINI = {"models": [
    {"name": "models/" + n, "displayName": n, "supportedGenerationMethods": ["generateContent"]} for n in (
        "gemini-2.5-flash", "gemini-3.10-flash", "gemini-3.8-flash", "gemini-4-flash-preview", "gemini-3.5-flash-lite",
        "gemini-3.1-pro-preview", "gemini-3.1-pro-preview-customtools", "gemini-9-flash-image", "gemini-9-flash-tts",
        "gemini-4-live", "gemini-helium", "gemini-flash-latest", "gemma-3-27b-it")]
    + [{"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]}]}
OLLAMA = {"models": [
    {"name": "llama3:8b", "capabilities": ["completion"]}, {"name": "llava:34b", "capabilities": ["vision"]},
    {"name": "big-vision:cloud", "capabilities": ["vision"]},
    {"name": "far:1b", "capabilities": ["vision"], "remote_host": "https://ollama.com"},
    {"name": "gemma3:4b", "capabilities": ["completion", "vision"]}]}
OPENAI = {"data": [
    {"id": "gpt-6-luna"}, {"id": "gpt-6.10-luna", "shutdown_date": None}, {"id": "gpt-7-luna", "shutdown_date": "2099-01-01"},
    {"id": "gpt-8-luna", "shutdown_date": "2026-12-11"}, {"id": "gpt-6.1-terra"}, {"id": "gpt-6.2-sol"},
    {"id": "gpt-6.3-astra"}, {"id": "gpt-5.4-nano-2026-03-17"}, {"id": "gpt-9-luna-audio"}, {"id": "whisper-1"}]}
SERVICES = {"claude": (claude, CLAUDE, "claude-haiku-6"), "gemini": (gemini, GEMINI, "gemini-3.10-flash"),
            "openai": (openai, OPENAI, "gpt-6.10-luna"), "ollama": (ollama, OLLAMA, "gemma3:4b")}


def _found(service):
    module, answer, _ = SERVICES[service]
    return module.available("k" if service != "ollama" else 11434, lambda *a: (200, answer))


class Service:
    """Answers for the models in ``there``; every other one gets ``error``."""

    def __init__(self, service, there, wanted=models.AUTO, error=("model", "404"), found=None):
        module = SERVICES[service][0]
        self.there, self.error, self.asked, self.lists = set(there), error, [], 0
        self.found = _found(service) if found is None else found
        self.chooser = models.Chooser(wanted, self.build, self.available, module.rank, module.offline, module.STAND_IN,
                                      lambda: self.now, getattr(module, "NONE_LEFT", "model"))
        self.now, self.retries = 0.0, []

    def build(self, model):
        outer = self

        class T:
            def request(self, img):
                outer.asked.append(model)
                outer.retries.append(self.retry)
                if model not in outer.there:
                    raise TranslateError(*outer.error)
                return Result([], 0.0)
        return T()

    def available(self):
        self.lists += 1
        if isinstance(self.found, Exception):
            raise self.found
        return self.found


@pytest.mark.parametrize("service", SERVICES)
def test_automatic_takes_the_best_model_the_service_offers(service):
    best = SERVICES[service][2]
    s = Service(service, [best])
    s.chooser.request(None)
    s.chooser.request(None)
    assert s.asked == [best, best] and s.lists == 1 and s.chooser.model == best and not s.chooser.replaced


@pytest.mark.parametrize("service,gone,then", [
    ("claude", "claude-haiku-5-1", "claude-haiku-6"), ("gemini", "gemini-1.5-flash", "gemini-3.10-flash"),
    ("gemini", "gemini-2.0-flash-lite", "gemini-3.5-flash-lite"), ("claude", "claude-opus-4-1", "claude-opus-6"),
    ("openai", "gpt-5-nano", "gpt-5.4-nano-2026-03-17"), ("openai", "gpt-4o", "gpt-6.10-luna"),
    ("ollama", "removed:7b", "gemma3:4b")])
def test_a_model_the_user_picked_that_is_gone_is_replaced_by_its_like(service, gone, then):
    s = Service(service, [then], gone)
    s.chooser.request(None)
    assert s.asked == [gone, then] and s.chooser.model == then and s.chooser.replaced == gone
    s.chooser.request(None)
    assert s.asked == [gone, then, then]


@pytest.mark.parametrize("service,second", [("claude", "claude-haiku-5-5"), ("gemini", "gemini-3.8-flash"),
                                            ("openai", "gpt-6-luna"), ("ollama", "llava:34b")])
def test_a_listed_model_that_is_refused_makes_way_for_the_next(service, second):
    s = Service(service, [second])                    # e.g. "no longer available to new users", but still listed
    s.chooser.request(None)
    assert s.asked == [SERVICES[service][2], second]


@pytest.mark.parametrize("service", SERVICES)
def test_a_model_that_goes_away_while_running_is_replaced(service):
    best = SERVICES[service][2]
    s = Service(service, [best])
    s.chooser.request(None)
    s.there = {x["id"] for x in s.found} - {best}
    s.chooser.request(None)
    assert s.chooser.model != best and s.lists == 2


@pytest.mark.parametrize("service", SERVICES)
def test_when_nothing_works_the_error_says_so_after_a_few_tries(service):
    s = Service(service, [])
    with pytest.raises(TranslateError) as e:
        s.chooser.request(None)
    assert e.value.kind == ("model" if service == "ollama" else "dearer") and 1 <= len(s.asked) <= models.MAX_TRIES


@pytest.mark.parametrize("kind", ["key", "scope", "quota", "credit", "net", "refused", "answer"])
def test_other_errors_never_change_the_model(kind):
    s = Service("claude", [], error=(kind, ""))
    with pytest.raises(TranslateError) as e:
        s.chooser.request(None)
    assert e.value.kind == kind and s.asked == ["claude-haiku-6"]


BUSY, SILENT = ("busy", "503"), ("net", "TimeoutError")


@pytest.mark.parametrize("error", [BUSY, SILENT])
@pytest.mark.parametrize("service,second", [("claude", "claude-haiku-5-5"), ("gemini", "gemini-3.8-flash"),
                                            ("openai", "gpt-6-luna")])
def test_an_overloaded_model_makes_way_for_a_while(service, second, error):
    best = SERVICES[service][2]
    s = Service(service, [second], error=error)
    s.chooser.request(None)
    s.chooser.request(None)
    assert s.asked == [best, second, second] and s.lists == 1 and s.retries[0] is False
    s.there.add(best)
    s.now = models.REST_S
    s.chooser.request(None)
    assert s.asked[3:] == [best] and s.chooser.model == best and not s.chooser.replaced


def test_a_whole_overloaded_line_makes_way_for_the_lighter_one():
    s = Service("gemini", ["gemini-3.5-flash-lite"], error=SILENT)
    s.chooser.request(None)
    assert s.asked == ["gemini-3.10-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]


def test_overload_never_leads_to_a_dearer_line_and_ends_after_a_few_models():
    s = Service("claude", ["claude-sonnet-6"], error=BUSY)
    for _ in range(3):
        with pytest.raises(TranslateError) as e:
            s.chooser.request(None)
        assert e.value.kind == "busy"
    assert "claude-sonnet-6" not in s.asked
    s = Service("gemini", [], error=BUSY)
    with pytest.raises(TranslateError):
        s.chooser.request(None)
    assert len(s.asked) == models.MAX_SLOW


def test_a_model_picked_by_name_stays_when_it_is_overloaded_and_is_asked_twice():
    s = Service("gemini", [], "gemini-3.8-flash", error=BUSY)
    with pytest.raises(TranslateError):
        s.chooser.request(None)
    assert s.asked == ["gemini-3.8-flash"] and s.retries == [True]


def test_a_new_model_that_does_not_take_our_request_stays_in_its_family():
    s = Service("claude", ["claude-sonnet-6"], error=("other", "400"))
    with pytest.raises(TranslateError):
        s.chooser.request(None)
    assert s.asked == ["claude-haiku-6", "claude-haiku-5-5"]          # not on to a dearer line
    s = Service("claude", ["claude-haiku-6"], error=("other", "400"))
    s.chooser.request(None)
    s.there = set()
    with pytest.raises(TranslateError):                               # it worked before: an odd picture, not the model
        s.chooser.request(None)
    assert s.asked == ["claude-haiku-6"] * 2


def test_without_a_list_a_known_name_is_tried_and_without_ollama_nothing():
    for service, name in (("claude", "claude-haiku-5-5"), ("gemini", "gemini-flash-latest"),
                          ("openai", "gpt-6-luna")):
        s = Service(service, [name], found=TranslateError("busy", "503"))
        s.chooser.request(None)
        assert s.asked == [name]
    s = Service("ollama", [], found=TranslateError("server"))
    with pytest.raises(TranslateError) as e:
        s.chooser.request(None)
    assert e.value.kind == "server" and s.asked == []


def test_ranking():
    o = _found("openai")
    assert [m for _, m in openai.rank(o, "auto")] == ["gpt-6.10-luna", "gpt-6-luna", "gpt-7-luna"]
    assert [m for _, m in openai.rank(o, "gpt-sol-latest")][:2] == ["gpt-6.2-sol", "gpt-6.1-terra"]
    c, g = _found("claude"), _found("gemini")
    assert [m for _, m in claude.rank(c, "auto")] == ["claude-haiku-6", "claude-haiku-5-5"]
    assert [m for _, m in claude.rank(c, "claude-opus-latest")][:2] == ["claude-opus-6", "claude-sonnet-6"]
    assert [m for _, m in gemini.rank(g, "auto")] == [
        "gemini-3.10-flash", "gemini-3.8-flash", "gemini-2.5-flash", "gemini-4-flash-preview",
        "gemini-3.5-flash-lite"]                     # never Pro or a new kind of name (both dearer) unasked
    assert gemini.rank(g, "gemini-pro-latest")[0][1] == "gemini-3.1-pro-preview"
    assert gemini.rank(g, "gemini-flash-lite-latest")[0][1] == "gemini-3.5-flash-lite"


def test_a_model_ollama_runs_elsewhere_is_never_offered():
    assert [m["id"] for m in _found("ollama")] == ["llava:34b", "gemma3:4b"]
    assert ollama.installed_models(get=lambda *a: (200, OLLAMA)) == ["gemma3:4b", "llama3:8b", "llava:34b"]


def test_an_older_ollama_is_asked_model_by_model():
    def ask(method, url, headers, body, timeout):
        if url.endswith("/api/tags"):
            return 200, {"models": [{"name": "a:1"}, {"name": "b:1"}, {"name": "qwen2.5vl:3b"}]}
        return 200, {"a:1": {"capabilities": ["vision"]}, "b:1": {"capabilities": ["completion"]}}.get(body["model"], {})
    assert [m["id"] for m in ollama.available(11434, ask)] == ["a:1", "qwen2.5vl:3b"]


@pytest.mark.parametrize("module", [claude, gemini, openai])
def test_the_list_costs_no_picture_and_keeps_the_key_in_the_header(module):
    calls = []

    def get(method, url, headers, body, timeout):
        calls.append((method, url, headers, body))
        return 401, {}
    with pytest.raises(TranslateError) as e:
        module.available("sk-secret", get)
    method, url, headers, body = calls[0]
    assert e.value.kind == "key" and method == "GET" and body is None and url.startswith(module.HOST + "/")
    assert "sk-secret" not in url and "sk-secret" in json.dumps(headers)

    def silent(*a):
        raise http.NetError("TimeoutError")
    with pytest.raises(TranslateError) as e:
        module.available("k", silent)
    assert e.value.kind == "net"
    for junk in ({}, {"data": None, "models": None}, {"data": [1, {}], "models": [1, {}]}):
        assert module.available("k", lambda *a: (200, junk)) == []


def test_gemini_says_in_words_that_a_model_is_gone():
    for status, text, kind in ((404, "", "model"), (400, "This model is no longer available to new users.", "model"),
                               (400, "Invalid argument", "other")):
        assert gemini._error(status, {"error": {"message": text}}).kind == kind


def test_old_settings_become_automatic_once(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"claude_model": "claude-opus-5-5", "gemini_model": "gemini-flash-latest",
                                "ollama_model": "gemma3:12b"}), encoding="utf-8")
    s = Settings(str(tmp_path))
    assert (s["claude_model"], s["gemini_model"], s["ollama_model"]) == ("claude-opus-latest", "auto", "gemma3:12b")
    s["claude_model"] = "claude-haiku-5-5"            # picked by name from the list now: stays
    s.save()
    assert Settings(str(tmp_path))["claude_model"] == "claude-haiku-5-5"


def test_a_fresh_installation_names_no_version():
    s = Settings()
    assert all(s[key] == models.AUTO for key in services.MODEL_SETTING.values())
    for service in services.SERVICES:
        assert services.model_choices(service)[0][0] == models.AUTO
    assert all(models.is_open(m) for x in ("claude", "gemini", "openai") for m, _ in services.model_choices(x))


def test_the_list_in_the_window(monkeypatch):
    s = Settings()
    assert services.list_models(s, "claude").kind == "key"
    s.session_keys["claude"] = "k"
    monkeypatch.setattr(claude, "available", lambda key, get: [{"id": "claude-x", "label": "Claude X"}])
    assert services.list_models(s, "claude") == [("claude-x", "Claude X")]


def test_costs_of_unknown_models_are_estimated_by_their_line():
    usage = {"input_tokens": 1_000_000}
    assert claude.cost_usd("claude-haiku-9", usage) == 0.10 and claude.cost_usd("claude-opus-9", usage) == 4.0
    assert claude.cost_usd("claude-haiku-4-5-20251001", usage) == 1.0


# ---------------------------------------------------------------- Gemini: never a dearer model, stop instead (1.0)
MORE = [{"name": "models/gemini-4-carbon", "displayName": "x", "supportedGenerationMethods": ["generateContent"]}]


def _gemini(wanted, there, **kw):
    return Service("gemini", there, wanted, found=gemini.available("k", lambda *a: (200, {"models": GEMINI["models"] + MORE})),
                   **kw)


@pytest.mark.parametrize("wanted, family", [("auto", "-flash"), ("gemini-flash-latest", "-flash"),
                                            ("gemini-flash-lite-latest", "-flash-lite"), ("gemini-3.0-flash", "-flash"),
                                            ("gemini-3.0-flash-lite", "-flash-lite")])
def test_without_a_cheap_gemini_model_it_stops_instead_of_taking_a_dearer_one(wanted, family):
    s = _gemini(wanted, ["gemini-helium", "gemini-4-carbon", "gemini-3.1-pro-preview"])
    for _ in range(2):
        with pytest.raises(TranslateError) as e:
            s.chooser.request(None)
        assert e.value.kind == "dearer"
    assert s.asked and all(family in m for m in s.asked)


def test_a_dearer_gemini_model_is_used_when_the_user_picked_it():
    s = _gemini("gemini-4-carbon", ["gemini-4-carbon"])
    s.chooser.request(None)
    assert s.asked == ["gemini-4-carbon"]
    s = _gemini("gemini-pro-latest", ["gemini-3.10-flash"])           # Pro gone: a cheaper one may step in, as before
    s.chooser.request(None)
    assert s.chooser.model == "gemini-3.10-flash"


def test_overloaded_cheap_gemini_models_are_no_reason_for_a_dearer_one():
    s = _gemini("auto", ["gemini-helium", "gemini-4-carbon"], error=("busy", "503"))
    for _ in range(3):
        with pytest.raises(TranslateError) as e:
            s.chooser.request(None)
        assert e.value.kind == "busy"
    assert all("-flash" in m for m in s.asked)


def test_the_services_pass_on_what_none_left_means():
    s = Settings()
    for cloud in ("gemini", "claude", "openai"):
        s.set_accepted(cloud, True)
    s.session_keys.update(gemini="k", claude="k", openai="k")
    for service, kind in (("gemini", "dearer"), ("claude", "dearer"), ("openai", "dearer"), ("ollama", "model")):
        s["service"] = service
        chooser = services.make(s)
        chooser._available, chooser._rank = lambda: [], lambda found, wanted: []
        with pytest.raises(TranslateError) as e:
            chooser.request(None)
        assert e.value.kind == kind and kind in services.ERRORS


# ---------------------------------------------------------------- the same for ChatGPT and Claude (FTR-0007)
def _cost(service, model):
    return openai.PRICES[openai._line(model)] if service == "openai" else claude.price(model)


def _every_line(service):
    """One model of every line in PRICES – a line added there is checked by itself – and an unknown one."""
    if service == "openai":
        return [{"id": "gpt-9-" + x, "label": x, "line": x, "stays": True, "version": (9,)} for x in openai.PRICES]
    ids = [("claude-%s-9" % x, x) for x in claude.PRICES if "-" not in x] + [("claude-nova-9", "nova")]
    ids += [(x, claude._line(x)) for x in claude.PRICES if "-" in x]
    return [{"id": m, "label": m, "line": x, "active": True} for m, x in ids]


WANTED = [("openai", w) for w in ("auto", *("gpt-%s-latest" % x for x in openai.PRICES), *("gpt-5-" + x for x in openai.PRICES))]
WANTED += [("claude", w) for w in ("auto", *("claude-%s-latest" % x for x in ("haiku", *claude.LINES[1:], "fable")),
                                   "claude-haiku-5-5", "claude-sonnet-5-6", "claude-haiku-4-5-20251001", "claude-opus-5-6")]


@pytest.mark.parametrize("error", [("model", "404"), BUSY, SILENT, ("other", "400")])
@pytest.mark.parametrize("listed", [True, False])
@pytest.mark.parametrize("service, wanted", WANTED)
def test_no_request_ever_goes_to_a_dearer_model(service, wanted, listed, error, monkeypatch):
    monkeypatch.setattr(models, "MAX_TRIES", 99)                      # the whole order, not only its first models
    monkeypatch.setattr(models, "MAX_SLOW", 99)
    cheapest = {"openai": "gpt-6-luna", "claude": "claude-haiku-5-5"}[service]
    most = _cost(service, cheapest if wanted == "auto" else wanted)
    s = Service(service, [], wanted, error=error, found=_every_line(service) if listed else TranslateError("busy", "503"))
    for _ in range(3):
        with pytest.raises(TranslateError) as e:
            s.chooser.request(None)
        assert error[0] != "model" or e.value.kind == "dearer"
        s.now += models.REST_S / 2
    assert s.asked and all(_cost(service, m) <= most for m in s.asked), s.asked


def test_the_lines_are_in_the_order_of_their_prices():
    assert list(openai.LINES) == sorted(openai.PRICES, key=openai.PRICES.get)
    lines = [x for x in claude.PRICES if "-" not in x]
    assert [*claude.LINES, "fable"] == sorted(lines, key=claude.PRICES.get)


def test_an_older_haiku_that_costs_more_does_not_step_in():
    found = [{"id": m, "label": m, "line": "haiku", "active": True} for m in ("claude-haiku-5-5", "claude-haiku-4-5-20251001")]
    s = Service("claude", ["claude-haiku-4-5-20251001"], error=BUSY, found=found)
    with pytest.raises(TranslateError):
        s.chooser.request(None)
    assert s.asked == ["claude-haiku-5-5"]
    s = Service("claude", ["claude-haiku-4-5-20251001"], "claude-haiku-4-5-20251001", found=found)
    s.chooser.request(None)                                           # picked by the user: used
    assert s.asked == ["claude-haiku-4-5-20251001"]


@pytest.mark.parametrize("service, wanted, used", [
    ("openai", "gpt-astra-latest", "gpt-6.3-astra"), ("openai", "gpt-6.1-terra", "gpt-6.1-terra"),
    ("claude", "claude-opus-latest", "claude-opus-6"), ("claude", "claude-fable-6", "claude-fable-6")])
def test_a_dearer_model_the_user_picked_is_used(service, wanted, used):
    s = Service(service, [used], wanted)
    s.chooser.request(None)
    assert s.asked == [used] and not s.chooser.replaced
