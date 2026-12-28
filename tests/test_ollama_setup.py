"""FTR-0010: the setup assistant says how far Ollama is and what is next. Ollama is a dummy: nothing is asked for real."""
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from fogtranslate import http, i18n, ollama, secret, services, wizard  # noqa: E402
from fogtranslate.app import MainWindow  # noqa: E402
from fogtranslate.config import Settings  # noqa: E402

VISION = {"name": "gemma3:4b", "capabilities": ["completion", "vision"]}
TEXT = {"name": "llama3:8b", "capabilities": ["completion"]}
CLOUD = [{"name": "qwen3-vl:cloud", "capabilities": ["vision"]},
         {"name": "far:1b", "capabilities": ["vision"], "remote_host": "https://ollama.com"}]
NOTHING, NO_MODEL, READY = "does not answer", "no model yet", "Ready."


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _a_cipher(monkeypatch):
    monkeypatch.setattr(secret, "CIPHER", lambda data, enc: bytes(b ^ 0x5A for b in data))


@pytest.fixture
def pc(monkeypatch):
    """This PC: ``models`` in its Ollama (None = no answer), ``shows`` = what /api/show says; ``asked`` = every request,
    ``go`` holds the answers back until it is set."""
    p = SimpleNamespace(models=None, shows={}, asked=[], threads=[], port=11434, status=200, go=threading.Event())
    p.go.set()

    def exchange(method, url, headers=None, body=None, *a, **kw):
        p.asked.append((method, url.split("127.0.0.1")[1], body))
        p.threads.append(threading.current_thread().name)
        models = p.models                                      # as it was when it was asked
        assert p.go.wait(10)
        if models is None or not url.startswith("http://127.0.0.1:%d/" % p.port):
            raise http.NetError("ConnectionRefusedError")
        if url.endswith("/api/show"):
            return 200, p.shows.get(body["model"], {}), {}
        return p.status, models if isinstance(models, dict) else {"models": models}, {}
    monkeypatch.setattr(http, "exchange", exchange)
    yield p
    p.go.set()
    through()


def through():
    for thread in threading.enumerate():
        if thread.name in ("ollama", "setup-test", "models"):
            thread.join(10)


def opened(settings=None, service="ollama"):
    wiz = wizard.SetupWizard(settings or Settings())
    wiz.radios[service].setChecked(True)
    wiz.next()
    return wiz


def found(wiz):
    through()
    wiz._pump()
    return wiz.key_help.text()


def steps(wiz):
    """What can be clicked next."""
    return [name for name, w in (("pull", wiz.pull), ("again", wiz.again_btn), ("auto", wiz.auto_btn), ("test", wiz.test_btn))
            if w.isVisibleTo(wiz)]


# ------------------------------------------------------------- what is there
@pytest.mark.parametrize("models,want", [
    (None, ("server", "")),
    ([], ("model", "")),
    ({"models": None}, ("model", "")),                         # an Ollama that has none yet can say it like this
    ([TEXT], ("model", "")),
    (CLOUD, ("model", "")),
    ([TEXT, *CLOUD, VISION], ("ready", "gemma3:4b")),
    ([VISION, {"name": "qwen2.5vl:7b", "capabilities": ["vision"]}], ("ready", "qwen2.5vl:7b")),       # our order
    ({}, ("server", "")),                                      # another program answers on this port
])
def test_how_far_ollama_is(pc, models, want):
    pc.models = models
    assert ollama.look(11434, "auto") == want
    assert all(url in (":11434/api/tags", ":11434/api/show") for _, url, _ in pc.asked)


def test_an_answer_that_is_none_is_no_ollama(pc):
    pc.models, pc.status = [VISION], 500
    assert ollama.look(11434, "auto").kind == "server"


def test_an_older_ollama_is_asked_model_by_model(pc):
    pc.models = [{"name": "minicpm-v:8b"}, {"name": "llama3:8b"}]
    assert ollama.look(11434, "auto").kind == "model"          # it does not say what they can
    pc.shows = {"minicpm-v:8b": {"capabilities": ["vision"]}, "llama3:8b": {"capabilities": ["completion"]}}
    assert ollama.look(11434, "auto") == ("ready", "minicpm-v:8b")
    pc.models, pc.shows = [{"name": "llama3:8b"}, {"name": "qwen2.5vl:3b"}], {}
    assert ollama.look(11434, "auto") == ("ready", "qwen2.5vl:3b")         # one we suggest is known to read pictures


def test_the_model_set_in_the_program_counts(pc):
    pc.models = [TEXT, VISION, {"name": "llava:34b", "capabilities": ["vision"]}]
    assert ollama.look(11434, "llava:34b") == ("ready", "llava:34b")
    assert ollama.look(11434, "gone:1b") == ("ready", "gemma3:4b")         # the program takes another one then, too
    assert ollama.look(11434, "llama3:8b") == ("text", "llama3:8b")        # it is asked first, and reads no picture


# ------------------------------------------------------------- the page: one next step
def test_no_answer_leads_to_the_download_page_and_check_again(app, pc):
    wiz = opened()
    assert "Looking" in wiz.key_help.text() and steps(wiz) == ["again"] and not wiz.again_btn.isEnabled()
    text = found(wiz)
    assert NOTHING in text and 'href="https://ollama.com"' in text and "11434" in text
    assert steps(wiz) == ["again"] and wiz.again_btn.isEnabled() and wiz.next_btn.isEnabled()
    pc.models = []
    wiz.again_btn.click()
    assert NO_MODEL in found(wiz)
    wiz.close()


@pytest.mark.parametrize("models", [[], [TEXT], CLOUD], ids=["none", "text only", "cloud only"])
def test_without_a_model_there_is_the_command_to_copy(app, pc, monkeypatch, models):
    copied = []
    monkeypatch.setattr(QApplication, "clipboard", staticmethod(lambda: SimpleNamespace(setText=copied.append)))
    pc.models = models
    wiz = opened()
    assert NO_MODEL in found(wiz) and "ollama.com" not in wiz.key_help.text()
    assert steps(wiz) == ["pull", "again"] and wiz.command.text() == "ollama pull qwen2.5vl:7b" and wiz.command.isReadOnly()
    wiz.pull_model.setCurrentIndex(wiz.pull_model.findData("gemma3:4b"))
    wiz.copy_btn.click()
    assert copied == ["ollama pull gemma3:4b"] and wiz.copy_btn.text() == "Copied"
    wiz.pull_model.setCurrentIndex(0)
    assert wiz.copy_btn.text() == "Copy"
    assert wiz.settings["ollama_model"] == "auto"              # a command to copy is no choice of a model
    pc.models = [VISION]
    wiz.again_btn.click()
    assert READY in found(wiz)
    wiz.close()


def test_ready_names_the_model_and_offers_the_test(app, pc):
    pc.models = [VISION]
    wiz = opened()
    assert READY in found(wiz) and "gemma3:4b" in wiz.key_help.text()
    assert steps(wiz) == ["test"] and wiz.test_btn.isEnabled()
    wiz.close()


def test_the_command_is_for_the_model_set_in_the_program(app, pc):
    pc.models = []
    s = Settings()
    s["ollama_model"] = "llava:34b"
    wiz = opened(s)
    found(wiz)
    assert wiz.command.text() == "ollama pull llava:34b" and wiz.pull_model.count() == 1 + len(ollama.SUGGESTED)
    wiz.close()
    s["ollama_model"] = "x & del y"                            # never into a command
    wiz = opened(s)
    assert wiz.command.text() == "ollama pull qwen2.5vl:7b"
    found(wiz)
    wiz.close()


@pytest.mark.parametrize("models,says,step", [([TEXT, VISION], READY, ["test"]), ([TEXT], NO_MODEL, ["pull", "again"])])
def test_a_text_model_set_in_the_program_is_changed_only_on_a_click(app, pc, models, says, step):
    pc.models = models
    s = Settings()
    s["ollama_model"] = "llama3:8b"
    s.save()
    wiz = opened(s)
    assert "llama3:8b, cannot read pictures" in found(wiz) and steps(wiz) == ["auto"]
    assert Settings()["ollama_model"] == "llama3:8b"
    wiz.auto_btn.click()
    assert says in found(wiz) and steps(wiz) == step and Settings()["ollama_model"] == "auto"
    assert wiz.command.text() == "ollama pull qwen2.5vl:7b" and wiz.pull_model.findData("llama3:8b") < 0
    wiz.close()


def test_another_port_is_named(app, pc):
    pc.models = [VISION]
    s = Settings()
    s["ollama_port"] = 12000
    wiz = opened(s)
    assert NOTHING in found(wiz) and "12000" in wiz.key_help.text()
    pc.port = 12000
    wiz.again_btn.click()
    assert READY in found(wiz)
    wiz.close()


# ------------------------------------------------------------- when it is asked
def test_it_is_asked_once_in_a_thread_and_counts_as_no_request(app, pc):
    pc.models = [VISION]
    wiz = opened()
    found(wiz)
    for _ in range(20):
        wiz._pump()
    assert [url for _, url, _ in pc.asked] == [":11434/api/tags"] and pc.threads == ["ollama"]
    assert not wiz._timer.isActive() and sum(wiz.settings["requests"].values()) == 0
    wiz.close()


@pytest.mark.parametrize("service", ["claude", "gemini", "openai"])
def test_nobody_asks_ollama_while_another_service_is_chosen(app, pc, service):
    wiz = opened(service=service)
    assert steps(wiz) == ["test"] and "Get a key" in wiz.key_help.text()
    through()
    assert pc.asked == []
    wiz.close()


def test_the_window_waits_for_nothing(app, pc):
    pc.models = [VISION]
    pc.go.clear()
    t = time.monotonic()
    wiz = opened()
    wiz.next()
    wiz.back()                                                 # asked again: the first one says nothing any more
    assert time.monotonic() - t < 5 and "Looking" in wiz.key_help.text()
    pc.models = None
    wiz._check_again()
    pc.go.set()
    through()
    for _ in range(3):
        wiz._pump()
    assert NOTHING in wiz.key_help.text()                      # the latest look, whatever came last
    wiz.close()


def test_closed_while_it_is_asked(app, pc):
    pc.go.clear()
    wiz = opened()
    wiz.close()
    pc.go.set()
    through()
    assert not wiz._timer.isActive() and Settings()["setup_done"] and wiz._looks.qsize() == 1


def test_another_service_chosen_while_it_is_asked(app, pc):
    pc.models = []
    pc.go.clear()
    wiz = opened()
    wiz.back()
    wiz.radios["claude"].setChecked(True)
    wiz.next()
    pc.go.set()
    assert "Get a key" in found(wiz) and steps(wiz) == ["test"] and not wiz._timer.isActive()
    wiz.close()


def test_an_unexpected_error_does_not_look_for_ever(app, pc, monkeypatch):
    def broken(*a):
        raise RuntimeError("x")
    monkeypatch.setattr(ollama, "look", broken)
    wiz = opened()
    assert NOTHING in found(wiz) and wiz.again_btn.isEnabled()
    wiz.close()


@pytest.mark.parametrize("now,says,step", [(None, NOTHING, ["again"]), ([], NO_MODEL, ["pull", "again"])])
def test_a_failed_test_says_what_is_next(app, pc, now, says, step):
    pc.models = [VISION]
    wiz = opened()
    found(wiz)
    pc.models = now                                            # Ollama was closed, or the model removed
    wiz.test_btn.click()
    through()
    wiz._pump()
    assert "Test failed" in wiz.result.text()
    assert says in found(wiz) and steps(wiz) == step and "Test failed" in wiz.result.text()
    wiz.again_btn.click()
    assert wiz.result.text() == ""
    found(wiz)
    wiz.close()


# ------------------------------------------------------------- sizes and the page "Service"
def test_the_size_of_the_download_is_beside_each_suggested_model():
    labels = dict(services.model_choices("ollama"))
    assert set(ollama.DOWNLOAD_GB) == set(ollama.SUGGESTED)
    assert labels["qwen2.5vl:7b"] == "qwen2.5vl:7b (6.0 GB download)" and labels["gemma3:12b"].count("8.2 GB") == 1
    i18n.set_language("de")
    assert dict(services.model_choices("ollama"))["gemma3:4b"] == "gemma3:4b (3,4 GB Download)"


@pytest.mark.parametrize("models,says,listed", [
    (None, "not running", []), ([], "No usable model", []), (CLOUD, "No usable model", []),
    ([TEXT], "No usable model", ["llama3:8b"]), ([TEXT, VISION], "2 models found", ["llama3:8b", "gemma3:4b"])])
def test_load_models_tells_no_ollama_from_no_model(app, pc, models, says, listed):
    pc.models = models
    win = MainWindow(Settings())
    win.service.setCurrentIndex(win.service.findData("ollama"))
    said = []
    win._say = lambda text, *a: said.append(text)
    win._load_models()
    through()
    kind, value = win.results.get_nowait()
    win._models_loaded(*value)
    assert kind == "models" and len(said) == 1 and says in said[0]
    assert [m for m, _ in win._listed.get("ollama", [])] == sorted(listed)
    win.close()


def test_a_model_already_there_needs_no_download(app):
    win = MainWindow(Settings())
    win.service.setCurrentIndex(win.service.findData("ollama"))
    text = lambda m: win.model.itemText(win.model.findData(m))           # noqa: E731
    assert "6.0 GB" in text("qwen2.5vl:7b")
    win._models_loaded("ollama", [("qwen2.5vl:7b", "qwen2.5vl:7b")])
    assert text("qwen2.5vl:7b") == "qwen2.5vl:7b" and "3.4 GB" in text("gemma3:4b")
    win.close()


@pytest.mark.parametrize("typed,want", [("qwen2.5vl:7b (6.0 GB download)", "qwen2.5vl:7b"), ("qwen2.5vl:32b (6.0 GB download)", "qwen2.5vl:32b"),
                                        ("llava:34b", "llava:34b")])
def test_the_size_never_gets_into_the_name_of_the_model(app, typed, want):
    win = MainWindow(Settings())
    win.service.setCurrentIndex(win.service.findData("ollama"))
    win.model.setEditText(typed)
    win._settings_changed()
    assert Settings()["ollama_model"] == want
    win.close()


def test_who_has_set_up_a_service_keeps_it(app, pc):
    s = Settings()
    s["service"], s["ollama_model"] = "ollama", "gemma3:12b"
    s.save()
    pc.models = []
    wiz = opened(Settings())
    found(wiz)
    wiz.skip()
    assert (Settings()["service"], Settings()["ollama_model"]) == ("ollama", "gemma3:12b")


def test_the_kinds_stay_apart_in_the_test_too(pc):
    s = Settings()
    s["service"] = "ollama"
    kinds = []
    for models in (None, []):
        pc.models = models
        kinds.append(services.test_request(s).kind)
    assert kinds == ["server", "model"] and services.ERRORS["server"] != services.ERRORS["model"]
