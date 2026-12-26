"""FTR-0008 (1.0): deleting a stored API key – only that one, really gone, and nothing is sent with it any more."""
import json
import logging
import threading
import types

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from fogtranslate import http, secret, services, translate  # noqa: E402
from fogtranslate.app import MainWindow  # noqa: E402
from fogtranslate.config import Settings  # noqa: E402

CLOUD = ("claude", "gemini", "openai")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _cipher(monkeypatch):
    monkeypatch.setattr(secret, "CIPHER", lambda data, enc: bytes(b ^ 0x5A for b in data))
    monkeypatch.setattr(http, "_opener", lambda *_a: pytest.fail("the real network"))      # whatever a test forgets


def _settings(service="claude"):
    s = Settings()
    for x in CLOUD:
        assert s.set_api_key(x, "made-up-%s-key" % x)
        s.set_accepted(x, True)
    s["service"] = service
    s.save()
    return s


def _network(monkeypatch, service, send):
    """A dummy in place of the connection: nothing goes out."""
    monkeypatch.setattr(services.MODULES[service], "GET", send)
    monkeypatch.setattr(services.MODULES[service], "POST", send)


def _click(win, text):
    """Press the button and answer the question."""
    win.key_delete.click()
    box = win._delete_box
    assert isinstance(box, QMessageBox)
    assert box.defaultButton().text() == "Cancel" and box.escapeButton().text() == "Cancel"
    next(b for b in box.buttons() if b.text() == text).click()
    assert win._delete_box is None
    return box


@pytest.mark.parametrize("service", CLOUD)
def test_only_the_key_of_the_chosen_service_is_deleted(app, service, caplog):
    caplog.set_level(logging.INFO)
    win = MainWindow(_settings(service))
    win.key_delete.click()
    assert services.SERVICES[service][0] in win._delete_box.text() and "made-up" not in win._delete_box.text()
    win._delete_box.reject()                                          # Esc
    assert win.settings.has_key(service)
    _click(win, "Delete")
    again = Settings()
    for x in CLOUD:
        assert again.has_stored_key(x) is (x != service) and again.has_key(x) is (x != service)
        assert again.accepted(x)
    assert win.key_delete.isHidden() and "deleted" in win.status.text()
    assert "made-up" not in caplog.text + win.status.text()
    win.close()


def test_cancel_changes_nothing(app):
    win = MainWindow(_settings())
    with open(win.settings.path, encoding="utf-8") as fh:
        before = fh.read()
    _click(win, "Cancel")
    with open(win.settings.path, encoding="utf-8") as fh:
        assert fh.read() == before
    assert win.settings.api_key("claude") == "made-up-claude-key" and not win.key_delete.isHidden()
    win.close()


def test_the_button_is_there_only_with_a_key(app):
    win = MainWindow(Settings())
    assert win.key_delete.isHidden()
    win.settings.session_keys["claude"] = "made-up"                   # kept for this session only
    win._service_ui()
    assert not win.key_delete.isHidden()
    _click(win, "Delete")
    assert win.settings.session_keys == {} and not win.settings.has_key("claude")
    win.key.setText("made-up-new")
    win._save_key()
    assert not win.key_delete.isHidden()
    win.service.setCurrentIndex(win.service.findData("ollama"))
    assert win.key_delete.isHidden()
    win.close()


def test_a_running_translation_stops_first(app, monkeypatch):
    sent = []
    _network(monkeypatch, "claude", lambda *a, **k: sent.append(a) or (200, {}, {}))
    win = MainWindow(_settings())
    built = services.make(win.settings)                               # what the look thread uses
    win.running, win.looper = True, types.SimpleNamespace(stop=lambda: stopped.append(win.settings.has_key("claude")))
    stopped = []
    _click(win, "Delete")
    assert stopped == [True] and not win.running and win.looper is None     # stopped while the key was still there
    with pytest.raises(translate.TranslateError) as e:
        built.request(translate.sample_picture())
    assert e.value.kind == "key" and sent == []
    win.close()


@pytest.mark.parametrize("service", CLOUD)
def test_a_request_under_way_is_not_tried_again_with_the_deleted_key(service, monkeypatch):
    """A test or a list of models in a thread: the answer comes after the key was deleted – no second try."""
    s = _settings(service)
    sent = []

    def send(*a, **k):
        sent.append(a[1])
        s.delete_api_key(service)
        raise http.NetError("ConnectionResetError")
    _network(monkeypatch, service, send)
    out = []
    t = threading.Thread(target=lambda: out.append(services.test_request(s)))
    t.start()
    t.join(20)
    assert len(sent) == 1 and out[0].kind == "key"                    # the list was asked; no picture followed
    assert services.list_models(s, service).kind == "key" and len(sent) == 1
    s.set_api_key(service, "made-up-second")                          # a new key works at once …
    _network(monkeypatch, service, lambda *a, **k: sent.append(a[2]) or (200, {}))
    services.list_models(s, service)
    assert "made-up-second" in json.dumps(sent[-1])


def test_a_picture_under_way_is_not_sent_twice(monkeypatch):
    s = _settings("openai")
    s["openai_model"] = "gpt-6-luna"
    sent = []

    def send(*a, **k):
        sent.append(a[0])
        s.delete_api_key("openai")
        return 503, {}
    _network(monkeypatch, "openai", send)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    assert services.test_request(s).kind == "key" and sent == ["POST"]


def test_the_key_of_the_environment_stays_and_is_named(app, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up-env")
    win = MainWindow(_settings())
    _click(win, "Delete")
    assert "ANTHROPIC_API_KEY" in win.status.text() and "made-up-env" not in win.status.text()
    assert win.settings.api_key("claude") == "made-up-env" and win.key_delete.isHidden()
    win.close()


@pytest.mark.parametrize("locked", [True, False])
def test_a_file_that_cannot_be_written_is_said(app, monkeypatch, locked):
    _network(monkeypatch, "claude", lambda *a, **k: pytest.fail("sent"))
    win = MainWindow(_settings())
    built = services.make(win.settings)

    def full():
        raise PermissionError(13, "in use")
    win.settings.locked = locked
    monkeypatch.setattr(win.settings, "_write", full)
    _click(win, "Delete")
    assert "could not be deleted" in win.status.text()
    assert not win.key_delete.isHidden() and win.settings.has_key("claude")   # still there, and shown as such
    with pytest.raises(translate.TranslateError):
        built.request(translate.sample_picture())
    monkeypatch.undo()
    win.close()


def test_every_request_with_a_key_goes_through_the_gate():
    import inspect
    text = inspect.getsource(services)
    assert text.count(".api_key(service)") == 2 == text.count("# before the key is read")
