import json
from http.client import HTTPException, IncompleteRead

import numpy as np
import pytest

from fogtranslate import gemini, http, models, ollama, services
from fogtranslate.config import Settings
from fogtranslate.translate import SCHEMA, TranslateError

ANSWER = {"lines": [{"sender": "Ana", "text": "oi", "language": "pt", "translation": "hallo", "translate": True}]}


def _img():
    img = np.zeros((120, 400, 3), np.uint8)
    img[::10] = 200
    return img


class FakePost:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append((method, url, headers, body, timeout))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def _gemini_ok(answer=ANSWER):
    return 200, {"candidates": [{"finishReason": "STOP",
                                 "content": {"parts": [{"text": json.dumps(answer)}]}}]}


# ---------------------------------------------------------------- Gemini
def test_gemini_sends_the_key_in_a_header_and_the_picture_inline():
    post = FakePost(_gemini_ok())
    res = gemini.Translator("AIza-test", "gemini-flash-latest", "de", post=post).request(_img())
    assert [ln.translation for ln in res.lines] == ["hallo"]
    method, url, headers, body, _ = post.calls[0]
    assert url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent"
    assert "AIza-test" not in url and headers == {"x-goog-api-key": "AIza-test"}
    parts = body["contents"][0]["parts"]
    assert parts[0]["inlineData"]["mimeType"] == "image/png" and parts[1]["text"] == "Target language: German."
    assert body["generationConfig"]["responseJsonSchema"] == SCHEMA


def test_gemini_falls_back_to_the_older_schema_field_once():
    refused = (400, {"error": {"message": "Unknown name \"responseJsonSchema\" at 'generation_config'"}})
    post = FakePost(refused, _gemini_ok())
    gemini.Translator("k", post=post).request(_img())
    second = post.calls[1][3]["generationConfig"]
    assert "responseJsonSchema" not in second
    assert "additionalProperties" not in json.dumps(second["responseSchema"])


def test_gemini_never_sends_without_store_false():
    """FTR-0011: in the bytes, beside ``contents`` – for every model and in every second try."""
    schema = (400, {"error": {"message": "Unknown name \"responseJsonSchema\" at 'generation_config'"}})
    thinking = (400, {"error": {"message": "Thinking level is not supported for this model."}})
    names = [gemini.DEFAULT_MODEL, *gemini.CHOICES, "gemini-3.8-flash", "gemini-2.5-flash", "gemini-4-carbon"]
    for model in names:
        for first in ([], [schema], [(503, {})], [http.NetError("TimeoutError")]):
            post = FakePost(*first, _gemini_ok())
            gemini.Translator("k", model, post=post, sleep=lambda s: None).request(_img())
            assert len(post.calls) == len(first) + 1
            for call in post.calls:
                sent = json.loads(json.dumps(call[3]).encode())
                assert sent["store"] is False and "contents" in sent and "store" not in sent["generationConfig"]
    post = FakePost(thinking, schema, _gemini_ok())
    gemini.Translator("k", post=post).request(_img())
    assert [c[3]["store"] for c in post.calls] == [False] * 3


@pytest.mark.parametrize("error", [
    {"message": "Invalid JSON payload received. Unknown name \"store\": Cannot find field."},
    {"message": "Unknown name \"store\": Cannot find field.\nUnknown name \"responseJsonSchema\" at 'generation_config'"},
    {"message": "store is not supported for this model. Thinking level is not supported."},
    {"message": "Invalid value", "details": [{"fieldViolations": [{"field": "store"}]}]},
])
def test_gemini_stops_when_google_refuses_store_false(error):
    """No second request without the field and no other model that might take it."""
    post = FakePost((400, {"error": error}))
    with pytest.raises(TranslateError) as e:
        gemini.Translator("k", post=post).request(_img())
    assert (e.value.kind, len(post.calls)) == ("store", 1) and "store" in services.ERRORS
    asked = []

    def build(model):
        asked.append(model)
        return gemini.Translator("k", model, post=FakePost((400, {"error": error})))
    found = [{"id": "gemini-3.8-flash", "family": "flash", "version": (3, 8), "stable": True, "label": ""},
             {"id": "gemini-3.5-flash-lite", "family": "flash-lite", "version": (3, 5), "stable": True, "label": ""}]
    chooser = models.Chooser(models.AUTO, build, lambda: found, gemini.rank, gemini.offline, gemini.STAND_IN)
    with pytest.raises(TranslateError) as e:
        chooser.request(_img())
    assert e.value.kind == "store" and len(asked) == 1


def test_an_error_about_something_else_is_not_taken_for_store():
    for message in ("Request contains an invalid argument.", "The restored storage is stored elsewhere."):
        with pytest.raises(TranslateError) as e:
            gemini.Translator("k", post=FakePost((400, {"error": {"message": message}}))).request(_img())
        assert e.value.kind == "other"


@pytest.mark.parametrize("answer,kind", [
    ((400, {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}), "key"),
    ((403, {}), "key"),
    ((429, {}), "quota"),
    ((404, {}), "model"),
    ((200, {"promptFeedback": {"blockReason": "SAFETY"}}), "refused"),
    ((200, {"candidates": [{"finishReason": "SAFETY"}]}), "refused"),
    ((200, {"candidates": [{"content": {"parts": [{"text": "kein json"}]}}]}), "answer"),
    (http.NetError("timeout"), "net"),
])
def test_gemini_errors_become_kinds(answer, kind):
    with pytest.raises(TranslateError) as e:
        gemini.Translator("k", post=FakePost(answer, answer), sleep=lambda s: None).request(_img())
    assert e.value.kind == kind


def test_gemini_tries_once_more_when_it_is_overloaded_or_silent():
    for first in ((503, {}), http.NetError("TimeoutError")):
        post, waits = FakePost(first, _gemini_ok()), []
        assert len(gemini.Translator("k", post=post, sleep=waits.append).request(_img()).lines) == 1
        assert len(post.calls) == 2 and waits == [gemini.RETRY_WAIT_S]
        assert post.calls[0][4] == gemini.TIMEOUT_S <= 15               # a hanging answer does not hold up the chat
    post = FakePost((503, {}), (503, {}))
    with pytest.raises(TranslateError) as e:
        gemini.Translator("k", post=post, sleep=lambda s: None).request(_img())
    assert (e.value.kind, e.value.detail) == ("busy", "503") and e.value.kind in services.ERRORS
    post = FakePost((429, {}))                                          # a limit is never asked again at once
    with pytest.raises(TranslateError):
        gemini.Translator("k", post=post, sleep=lambda s: None).request(_img())
    assert len(post.calls) == 1
    assert gemini.Translator("k", "gemini-pro-latest", post=post).timeout == gemini.TIMEOUT_PRO_S


def test_gemini_flash_thinks_less_and_older_models_go_without():
    def config(call):
        return call[3]["generationConfig"]
    post = FakePost(_gemini_ok(), _gemini_ok(), _gemini_ok())
    for model in ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-pro-preview"):
        gemini.Translator("k", model, post=post).request(_img())
    assert [config(c).get("thinkingConfig") for c in post.calls] == [{"thinkingLevel": "low"}, None, None]
    assert "temperature" not in config(post.calls[0])
    refused = (400, {"error": {"message": "Thinking level is not supported for this model."}})
    post = FakePost(refused, _gemini_ok())
    gemini.Translator("k", "gemini-2.5-flash", post=post).request(_img())
    assert "thinkingConfig" not in config(post.calls[1])


def test_gemini_does_not_ask_twice_when_another_model_can_step_in():
    post = FakePost((503, {}))
    t = gemini.Translator("k", post=post)
    t.retry = False
    with pytest.raises(TranslateError):
        t.request(_img())
    assert len(post.calls) == 1


def test_gemini_ignores_thought_parts_and_rejects_odd_model_names():
    ok = (200, {"candidates": [{"content": {"parts": [{"text": "…", "thought": True},
                                                      {"text": json.dumps(ANSWER)}]}}]})
    assert len(gemini.Translator("k", post=FakePost(ok)).request(_img()).lines) == 1
    assert gemini.Translator("k", "../evil?key=x", post=FakePost()).model == gemini.DEFAULT_MODEL
    with pytest.raises(TranslateError):
        gemini.Translator("")


# ---------------------------------------------------------------- Ollama
def test_ollama_talks_only_to_the_local_port_and_asks_for_the_schema():
    post = FakePost((200, {"message": {"content": json.dumps(ANSWER)}}))
    res = ollama.Translator("qwen2.5vl:7b", "de", 11434, post=post).request(_img())
    assert res.cost_usd == 0 and res.lines[0].translation == "hallo"
    method, url, headers, body, _ = post.calls[0]
    assert url == "http://127.0.0.1:11434/api/chat" and headers is None
    assert body["format"] == SCHEMA and body["stream"] is False
    assert body["messages"][1]["images"] and body["model"] == "qwen2.5vl:7b"


@pytest.mark.parametrize("answer,kind", [((404, {}), "model"), (http.NetError("refused"), "server"),
                                         ((500, {}), "other"), ((200, {"message": {"content": "x"}}), "answer")])
def test_ollama_errors_become_kinds(answer, kind):
    with pytest.raises(TranslateError) as e:
        ollama.Translator(post=FakePost(answer)).request(_img())
    assert e.value.kind == kind


def test_ollama_lists_installed_models_and_copes_with_no_server():
    get = FakePost((200, {"models": [{"name": "qwen2.5vl:7b"}, {"name": "gemma3:4b"}, {"name": "bad name!"}]}))
    assert ollama.installed_models(11434, get=get) == ["gemma3:4b", "qwen2.5vl:7b"]
    assert get.calls[0][1] == "http://127.0.0.1:11434/api/tags"
    assert ollama.installed_models(get=FakePost(http.NetError("x"))) == []


# ---------------------------------------------------------------- choosing + settings
def test_the_chosen_service_is_built_from_the_settings():
    s = Settings()
    s["service"] = "ollama"
    s["ollama_port"] = 12000
    t = services.make(s)
    assert isinstance(t, models.Chooser) and t._build("gemma3:4b").url == "http://127.0.0.1:12000/api/chat"
    s["service"] = "gemini"
    s.set_accepted("gemini", True)                    # 1.0: asked for before anything else (test_gemini_billing)
    with pytest.raises(TranslateError) as e:
        services.make(s)                          # no key yet
    assert e.value.kind == "key"


def test_only_cloud_services_need_the_notice():
    s = Settings()
    assert s.accepted("ollama") and not s.accepted("gemini")
    s.set_accepted("gemini", True)
    assert s.accepted("gemini") and not s.accepted("claude")


def test_settings_of_version_0_1_are_taken_over(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps(
        {"api_key": "dpapi:abc", "model": "claude-haiku-5-5", "accepted": True}), encoding="utf-8")
    s = Settings(str(tmp_path))
    assert s["claude_key"] == "dpapi:abc" and s["claude_model"] == "auto"
    assert s["accepted"] == ["claude"] and s["service"] == "claude"


def test_keys_are_kept_per_service(monkeypatch):
    s = Settings()
    monkeypatch.setenv("GEMINI_API_KEY", "from-env")
    s.set_api_key("claude", "sk-ant-1")
    assert s.api_key("claude") == "sk-ant-1"
    assert s.api_key("gemini") == "from-env" and s.api_key("ollama") == ""


def test_claude_needs_no_sdk():
    """0.12: one POST through http.py instead of the anthropic SDK (pydantic, httpx …, seconds to import)."""
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "fogtranslate", "claude.py"), encoding="utf-8") as fh:
        assert "import anthropic" not in fh.read()
    with open(os.path.join(root, "requirements.txt"), encoding="utf-8") as fh:
        assert "anthropic==" not in fh.read()


# ------------------------------------------------------------- answered, but not in the expected form
def _parts(*parts):
    return {"candidates": [{"content": {"parts": list(parts)}}]}


ODD = {
    "gemini": [_parts({"text": None}), _parts({"text": 5}), {"candidates": {"a": 1}}, {"candidates": "x"},
               {"candidates": [{"content": "x"}]}, {"candidates": [{"content": {"parts": 5}}]},
               {"promptFeedback": ["x"]}, {}, {"candidates": [None]}],
    "claude": [{"content": [{"type": "text", "text": None}]}, {"content": "x"}, {"content": [{"type": "text", "text": 5}]}, {},
               {"content": [{"type": "text", "text": "{\"lines\": []}"}], "usage": {"input_tokens": "x"}}],
    "openai": [{"output": [{"type": "message", "content": 5}]}, {"output": "x"}, {},
               {"output": [{"type": "message", "content": [{"type": "output_text", "text": None}]}]},
               {"output": [{"type": "message", "content": [{"type": "output_text", "text": "{\"lines\": []}"}]}],
                "usage": {"input_tokens": "x"}}],
    "ollama": [{"message": "x"}, {"message": ["x"]}, {"message": {"content": None}}, {"message": {"content": 5}}, {}],
}


def _translator(service, post):
    module = services.MODULES[service]
    if service == "ollama":
        return module.Translator(post=post)
    return module.Translator("made-up", post=post, sleep=lambda s: None)


@pytest.mark.parametrize("service,data", [(s, d) for s, all_ in ODD.items() for d in all_])
def test_an_answer_in_an_unexpected_form_counts_as_an_answer(service, data):
    answer = (200, data, {}) if service == "claude" else (200, data)
    with pytest.raises(TranslateError) as e:
        _translator(service, lambda *a: answer).request(_img())
    assert e.value.kind == "answer"


@pytest.mark.parametrize("service,kind", [("claude", "net"), ("gemini", "net"), ("openai", "net"), ("ollama", "server")])
def test_no_answer_is_never_taken_for_one(service, kind):
    from fogtranslate.engine import BILLED_ERRORS

    def post(*a):
        raise http.NetError("TimeoutError")
    with pytest.raises(TranslateError) as e:
        _translator(service, post).request(_img())
    assert e.value.kind == kind and kind not in BILLED_ERRORS


def test_odd_answers_reach_the_daily_limit():
    """Through the real worker and the engine: each one is counted, and at the limit it ends."""
    import threading
    from test_field import Play, chat
    from fogtranslate.translate import Worker
    p, sent = Play(), []
    p.s.values["daily_cap"] = 3
    translator = _translator("gemini", lambda *a: sent.append(1) or (200, _parts({"text": None})))
    for k in range(6):
        got = []
        done = threading.Event()
        p.e.starting(Worker(translator, lambda outcome: (got.append(outcome), done.set())))
        p.e._not_before = p.t
        before = len(sent)
        for _ in range(4):
            p.e.look(p.game, True, lambda box: chat(1 + k, seed=k), lambda *a: True)
            p.t += 10
            if p.e._waits:
                assert done.wait(10)
                p.e.answer(got[0])
                break
        assert len(sent) - before <= 1
    assert len(sent) == 3 and p.s.requests_today("2026-12-26") == 3 and p.e.status == "cap"


# ------------------------------------------------------------- the connection ends while the answer is read
class Broken:
    """An opener: status 200 comes, reading the rest fails (or, ``early``, not even the status comes)."""

    def __init__(self, error, status=200, early=False):
        self.error, self.status, self.early, self.asked, self.headers = error, status, early, 0, {}

    def open(self, _req, timeout):
        self.asked += 1
        if self.early:
            raise self.error
        return self

    def read(self, n):
        if self.error is None:
            return b"x" * n                          # more than ``MAX_BYTES``
        raise self.error

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


ENDS = [TimeoutError(), ConnectionResetError(), IncompleteRead(b"{"), HTTPException(), None]
END_IDS = ["timeout", "reset", "incomplete", "protocol", "too large"]


@pytest.fixture
def broken(monkeypatch):
    def use(*a, **k):
        opener = Broken(*a, **k)
        monkeypatch.setattr(http, "_opener", lambda url="": opener)
        monkeypatch.setattr(http, "MAX_BYTES", 100)
        monkeypatch.setattr("time.sleep", lambda s: None)
        return opener
    return use


def _made(service, monkeypatch):
    """As the window makes it; the models are known, so that others could step in."""
    s = Settings()
    s["service"] = service
    s.set_accepted(service, True)
    names = {"claude": ["claude-haiku-5-5"], "gemini": ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"],
             "openai": ["gpt-6-luna", "gpt-5.5-luna"], "ollama": ollama.SUGGESTED[:2]}[service]
    if service != "ollama":
        s.set_api_key(service, "made-up")
    monkeypatch.setattr(ollama, "_listed", lambda *a: [{"name": n} for n in ollama.SUGGESTED[:2]])
    monkeypatch.setattr(services.MODULES[service], "available", lambda *a, **k: [])
    monkeypatch.setattr(services.MODULES[service], "rank", lambda found, wanted: [("flash", n) for n in names])
    return services.make(s)


@pytest.mark.parametrize("service", list(services.SERVICES))
@pytest.mark.parametrize("error", ENDS, ids=END_IDS)
def test_an_answer_that_breaks_off_is_an_answer_and_not_asked_for_again(broken, monkeypatch, service, error):
    from fogtranslate.engine import BILLED_ERRORS
    made, opener = _made(service, monkeypatch), broken(error)
    with pytest.raises(TranslateError) as e:
        made.request(_img())
    assert e.value.kind == "answer" in BILLED_ERRORS and opener.asked == 1


@pytest.mark.parametrize("service", list(services.SERVICES))
@pytest.mark.parametrize("error", ENDS[:-1], ids=END_IDS[:-1])
def test_without_a_status_nothing_was_answered(broken, monkeypatch, service, error):
    made, opener = _made(service, monkeypatch), broken(error, early=True)
    with pytest.raises(TranslateError) as e:
        made.request(_img())
    assert e.value.kind == ("server" if service == "ollama" else "net")
    if service in ("claude", "openai"):
        assert opener.asked >= 2                     # once more or another model, as before


@pytest.mark.parametrize("service", list(services.SERVICES))
@pytest.mark.parametrize("error", ENDS, ids=END_IDS)
def test_a_list_of_models_that_breaks_off_is_no_empty_list(broken, service, error):
    broken(error)
    module = services.MODULES[service]
    with pytest.raises(TranslateError) as e:
        module.available() if service == "ollama" else module.available("made-up")
    assert e.value.kind == ("server" if service == "ollama" else "net")


def test_an_answer_that_breaks_off_counts_towards_the_daily_limit(broken, monkeypatch):
    s, opener = Settings(), broken(TimeoutError())
    outcome = services.test_request(s, lambda _s: _made("gemini", monkeypatch))
    services.count_test(s, outcome)
    assert opener.asked == 1 and sum(s["requests"].values()) == 1
