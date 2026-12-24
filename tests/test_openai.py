"""ChatGPT's models over the OpenAI API (0.14)."""
import json

import numpy as np
import pytest

from fogtranslate import http, openai, services
from fogtranslate.config import Settings
from fogtranslate.translate import SCHEMA, TranslateError

LINES = {"lines": [{"sender": "Ana", "text": "oi", "language": "pt", "translation": "hallo", "translate": True}]}
IMG = np.zeros((40, 80, 3), np.uint8)


def _ok(*content, **more):
    content = content or ({"type": "output_text", "text": json.dumps(LINES)},)
    return 200, {"status": "completed", "output": [{"type": "reasoning"}, {"type": "message", "content": list(content)}],
                 **more}


class Post:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, *call):
        self.calls.append(call)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def _ask(post, model="gpt-6-luna"):
    return openai.Translator("sk-test", model, "de", post=post, sleep=lambda s: None).request(IMG)


def test_the_request_and_its_cost():
    post = Post(_ok(usage={"input_tokens": 1_000_000, "input_tokens_details": {"cached_tokens": 500_000},
                           "output_tokens": 1_000_000}))
    res = _ask(post)
    assert res.lines[0].translation == "hallo" and res.cost_usd == pytest.approx(0.055 + 0.5)
    method, url, headers, body, _ = post.calls[0]
    assert (method, url) == ("POST", "https://api.openai.com/v1/responses")
    assert headers == {"Authorization": "Bearer sk-test"} and "sk-test" not in json.dumps(body)
    assert body["store"] is False and body["text"]["format"]["schema"] == SCHEMA and body["text"]["format"]["strict"]
    image, text = body["input"][0]["content"]
    assert image["image_url"].startswith("data:image/png;base64,") and text["text"] == "Target language: German."


@pytest.mark.parametrize("answer,kind", [
    ((401, {}), "key"), ((429, {"error": {"code": "credit_balance_exhausted"}}), "credit"),
    ((429, {"error": {"code": "rate_limit_exceeded"}}), "quota"),
    ((401, {"error": {"message": "You have insufficient permissions for this operation. Missing scopes: x"}}), "scope"),
    ((404, {"error": {"code": "model_not_found"}}), "model"), ((400, {"error": {"code": "model_not_found"}}), "model"),
    ((400, {}), "other"), ((503, {}), "busy"), (http.NetError("TimeoutError"), "net"),
    (_ok({"type": "refusal", "refusal": "no"}), "refused"),
    (_ok({"type": "output_text", "text": "{"}, incomplete_details={"reason": "max_output_tokens"}), "answer"),
    (_ok({"type": "output_text", "text": ""}, incomplete_details={"reason": "content_filter"}), "refused"),
    ((200, {"output": None}), "answer")])
def test_errors_become_kinds(answer, kind):
    with pytest.raises(TranslateError) as e:
        _ask(Post(answer, answer))
    assert e.value.kind == kind


def test_one_retry_when_overloaded_or_silent_but_not_at_a_limit():
    for first in ((503, {}), http.NetError("TimeoutError")):
        post = Post(first, _ok())
        assert _ask(post).lines and len(post.calls) == 2
    post = Post((429, {}))
    with pytest.raises(TranslateError):
        _ask(post)
    assert len(post.calls) == 1


def test_it_is_a_service_like_the_others(monkeypatch):
    s = Settings()
    s["service"] = "openai"
    assert services.is_cloud("openai") and not s.accepted("openai")
    with pytest.raises(TranslateError):
        services.make(s)
    monkeypatch.setenv("OPENAI_API_KEY", "from-env")
    assert s.api_key("openai") == "from-env" and services.make(s).wanted == "auto"
