"""API keys as they are pasted, requests that cannot be built, and what the log says about an exception."""
import json
import logging
import os
import re
import sys
import threading
import urllib.error
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fogtranslate import http, looper, secret, services, translate  # noqa: E402
from fogtranslate.config import Settings, clean_key  # noqa: E402
from fogtranslate.engine import BILLED_ERRORS  # noqa: E402
from fogtranslate.translate import TranslateError  # noqa: E402

CLOUD = {"claude": "Authorization", "gemini": "X-goog-api-key", "openai": "Authorization"}
KEY = "made-up-key-for-tests"
PASTED = {"line break": "made-up-key\n-for-tests", "windows line break": " made-up-key\r\n-for-tests\r\n",
          "spaces": "  made-up -key-for\t-tests ", "no-break space": "made-up\u00a0-key-for\u202f-tests",
          "zero width": "\ufeffmade-up\u200b-key\u2060-for-tests\u200d", "soft hyphen": "made-up-\u00adkey-for-tests",
          "line separator": "made-up-key\u2028-for-tests\u2029", "fillers": "made\u3164-up-key\u2800-for-tests\ufe0f"}
MARK = "words-of-the-exception"
MODEL = {"claude": "claude-haiku-5-5", "gemini": "gemini-3.5-flash", "openai": "gpt-6-luna"}


@pytest.fixture(autouse=True)
def _alone(monkeypatch):
    monkeypatch.setattr(secret, "CIPHER", lambda data, enc: bytes(b ^ 0x5A for b in data))
    for name in Settings.ENV_KEYS.values():
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def sent(monkeypatch):
    """The requests that go out, with their headers as http.client takes them; the answer: 401."""
    out = []

    def do_open(_self, _http_class, req, **_k):
        import http.client
        con = http.client.HTTPConnection("example.invalid")
        con.putrequest("POST", "/")
        for name, value in {**req.unredirected_hdrs, **req.headers}.items():
            con.putheader(name, value)                               # refuses what has no place in a header
        out.append(dict(req.header_items()))
        raise urllib.error.HTTPError(req.full_url, 401, "no", {}, None)
    monkeypatch.setattr("urllib.request.AbstractHTTPHandler.do_open", do_open)
    monkeypatch.setattr("http.client._create_https_context", lambda *a: None)      # reads every certificate, each time
    return out


def _settings(service):
    s = Settings()
    s["service"] = service
    s[services.MODEL_SETTING[service]] = MODEL[service]
    s.set_accepted(service, True)
    return s


def _all_sent_with(sent, service):
    return sent and all(h[CLOUD[service]].removeprefix("Bearer ") == KEY for h in sent)


@pytest.mark.parametrize("service", CLOUD)
@pytest.mark.parametrize("how", PASTED)
def test_a_pasted_key_is_sent_as_it_is_meant(sent, service, how):
    s = _settings(service)
    assert s.set_api_key(service, PASTED[how]) and s.api_key(service) == KEY
    for ask in (lambda: services.make(s).request(translate.sample_picture()), lambda: services.list_models(s, service)):
        sent.clear()
        try:
            outcome = ask()
        except TranslateError as e:
            outcome = e
        assert outcome.kind == "key" and _all_sent_with(sent, service)


@pytest.mark.parametrize("service", CLOUD)
def test_a_key_from_before_and_one_of_the_environment_are_read_the_same_way(sent, monkeypatch, service):
    s = _settings(service)
    s.values[services.KEY_SETTING[service]] = secret.protect(PASTED["line break"])            # saved as it was
    assert s.api_key(service) == KEY and s.has_key(service)
    services.list_models(s, service)
    assert _all_sent_with(sent, service)
    s = _settings(service)
    monkeypatch.setenv(s.ENV_KEYS[service], PASTED["zero width"] + "\n")
    assert s.api_key(service) == KEY and s.has_key(service)
    monkeypatch.setenv(s.ENV_KEYS[service], " \u200b\n")
    assert s.api_key(service) == "" and not s.has_key(service)


def test_without_encryption_the_key_of_the_session_is_the_same(monkeypatch):
    monkeypatch.setattr(secret, "CIPHER", None)
    s = _settings("claude")
    assert not s.set_api_key("claude", PASTED["windows line break"]) and s.api_key("claude") == KEY


def test_signs_that_show_stay():
    key = "".join(map(chr, range(33, 127)))
    assert clean_key(key) == key and clean_key("\u201eab\u201c") == "\u201eab\u201c" and clean_key(" \u200b\r\n") == ""


# ------------------------------------------------------------------ a request that cannot be built
@pytest.mark.parametrize("value", ["made-up\nkey", "\u201emade-up\u201c"], ids=["line break", "quotes"])
def test_a_request_that_cannot_be_built_says_only_its_kind(value):
    with pytest.raises(http.NotSent) as e:
        http.exchange("GET", "https://example.invalid/", {"Authorization": value}, timeout=1)
    assert str(e.value) in ("ValueError", "UnicodeEncodeError") \
        and e.value.__cause__ is None and e.value.__suppress_context__


@pytest.mark.parametrize("service", CLOUD)
def test_a_request_that_cannot_be_built_is_not_counted_and_not_tried_again(sent, monkeypatch, caplog, service):
    s, tried, real = _settings(service), [], http.exchange
    s.set_api_key(service, "\u201e" + KEY + "\u201c")

    def exchange(*a, **k):
        tried.append(a[0])
        return real(*a, **k)
    monkeypatch.setattr(http, "exchange", exchange)
    outcome = services.test_request(s)
    assert (outcome.kind, outcome.detail) == ("other", "UnicodeEncodeError") and "other" not in BILLED_ERRORS
    services.count_test(s, outcome)
    assert not s["requests"] and sent == [] and tried.count("POST") <= 1
    assert services.list_models(s, service).kind == "other" and KEY not in caplog.text


# ------------------------------------------------------------------ the log
def _boom(*_a, **_k):
    try:
        raise KeyError(MARK)
    except KeyError as e:
        raise ValueError(MARK + " " + str(e)) from e


def _said(caplog):
    """The one line about an exception: both kinds, file and line, no word of the exception's own."""
    text = "\n".join(logging.Formatter("%(message)s").format(r) for r in caplog.records)         # also an exc_info
    assert MARK not in text and "Traceback" not in text and "\\" not in text
    assert re.search(r"ValueError at .*test_clean_keys\.py:\d+, after KeyError at test_clean_keys\.py:\d+", text), text


def test_the_log_names_kind_and_place_of_a_translation_that_failed(caplog):
    out, done = [], threading.Event()
    w = translate.Worker(SimpleNamespace(request=_boom), lambda o: (out.append(o), done.set()))
    assert w.submit(None) and done.wait(10)
    assert (out[0].kind, out[0].detail) == ("other", "ValueError")
    _said(caplog)


@pytest.mark.parametrize("which", ["test", "models"])
def test_the_log_names_kind_and_place_for_a_test_and_the_list_of_models(caplog, monkeypatch, which):
    s = _settings("openai")
    s.set_api_key("openai", KEY)
    if which == "test":
        outcome = services.test_request(s, _boom)
    else:
        monkeypatch.setattr(services.MODULES["openai"], "available", _boom)
        outcome = services.list_models(s, "openai")
    assert outcome.kind == "other"
    _said(caplog)


@pytest.mark.parametrize("which", ["translator", "grabber", "look"])
def test_the_log_names_kind_and_place_in_the_looking_thread(caplog, monkeypatch, which):
    posts = []
    engine = SimpleNamespace(install=lambda *a: True, look=_boom)
    lo = looper.Looper.__new__(looper.Looper)
    lo.make_translator = _boom if which == "translator" else lambda: SimpleNamespace()
    lo.engine, lo.stop_event, lo.interval = engine, threading.Event(), 0
    lo.post = lambda m: (posts.append(m), lo.stop_event.set() if m[0] == "tick" else None)
    lo._failed = lambda e: posts.append(("failed", e))
    lo._grabber_factory = _boom if which == "grabber" else lambda: SimpleNamespace(close=lambda: None)
    lo._find_game, lo._in_front, lo._region_free = lambda: None, lambda g: False, lambda *a: True
    lo._own_rects = lambda: []
    lo.run()
    assert posts
    _said(caplog)


@pytest.mark.parametrize("thread", [False, True])
def test_the_log_names_kind_and_place_of_any_other_error(tmp_path, monkeypatch, caplog, thread):
    from fogtranslate import __main__ as start
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    monkeypatch.setattr("faulthandler.enable", lambda *a, **k: None)
    monkeypatch.setattr(logging, "basicConfig", lambda **k: None)
    monkeypatch.setenv("FOGTRANSLATE_DATA_DIR", str(tmp_path))
    start._log_setup()
    if thread:
        t = threading.Thread(target=_boom)
        t.start()
        t.join()
    else:
        try:
            _boom()
        except ValueError:
            sys.excepthook(*sys.exc_info())
    start._CRASH.close()
    _said(caplog)


def test_no_place_in_the_program_logs_an_exception_with_its_text():
    """Guard: a new ``log.exception`` or ``exc_info`` would put the text back; ``errlog.where`` is the way."""
    root = os.path.join(os.path.dirname(__file__), "..", "fogtranslate")
    found = []
    for name in sorted(os.listdir(root)):
        if name.endswith(".py"):
            with open(os.path.join(root, name), encoding="utf-8") as f:
                found += [name for line in f if re.search(r"\.exception\(|exc_info|print_exc|format_exc", line)]
    assert found == []


def test_the_window_and_the_assistant_take_nothing_for_a_key_that_shows_nothing(monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication
    from fogtranslate.app import MainWindow
    app = QApplication.instance() or QApplication([])
    assert app is not None
    win = MainWindow(_settings("claude"))
    win.key.setText("\u200b \u2060")
    before = win.key.placeholderText()
    win._save_key()
    assert not win.settings.has_stored_key("claude") and win.key.placeholderText() == before        # not "saved"
    win.key.setText(PASTED["line break"])
    win._save_key()
    assert win.settings.api_key("claude") == KEY and win.key.text() == ""
    assert KEY not in json.dumps(win.settings.values)
    win.close()
