"""FTR-0020: what the user confirmed and typed holds for the service it was said for, and only until it is taken back.
All keys are made up, every service is a dummy."""
import threading
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWidgets")

import test_switching  # noqa: E402
from fogtranslate import app, claude, http, secret, services, wizard  # noqa: E402
from fogtranslate.config import Settings  # noqa: E402
from fogtranslate.translate import TranslateError  # noqa: E402
from test_window import _pick  # noqa: E402

win = test_switching.win                             # the window of these tests
CLOUD = ("claude", "gemini", "openai")
KEY = "made-up-%s"
PICTURE = np.zeros((40, 80, 3), np.uint8)


@pytest.fixture(autouse=True)
def _a_cipher(monkeypatch):
    monkeypatch.setattr(secret, "CIPHER", lambda data, enc: bytes(b ^ 0x5A for b in data))


@pytest.fixture
def net(monkeypatch):
    """Every request of the program: ``net.asked`` = (method, service); ``net.during`` runs while one is under way."""
    n = SimpleNamespace(asked=[], during=lambda method: None, status=500)

    def exchange(method, url, *a, **kw):
        n.asked.append((method, next(s for s, word in zip(CLOUD, ("anthropic", "google", "openai")) if word in url)))
        n.during(method)
        return n.status, {}, {}
    monkeypatch.setattr(http, "exchange", exchange)
    monkeypatch.setattr(claude, "POST", exchange)
    monkeypatch.setattr("time.sleep", lambda t: None)
    return n


def chooses(win, service):
    """In the assistant, open beside the window."""
    win.open_setup()
    win.wizard.radios[service].setChecked(True)
    win.wizard.next()
    return win.wizard


def ready(s, service):
    s["service"] = service
    s.set_accepted(service, True)
    s.set_api_key(service, KEY % service)
    return s


def ends(win):
    """The threads of the buttons are through and what they found is looked at."""
    for thread in threading.enumerate():
        if thread.name in ("test", "setup-test", "models"):
            thread.join(10)
    win._pump()
    if win.wizard is not None:
        win.wizard._pump()


# ------------------------------------------------------------- the window beside the assistant
@pytest.mark.parametrize("click", ["show_all", "background", "to_tray", "hide_caps"])
@pytest.mark.parametrize("shown,to", [("ollama", s) for s in CLOUD] + [("claude", "gemini"), ("claude", "openai")])
def test_a_click_in_the_window_confirms_nothing_for_the_service_of_the_assistant(win, shown, to, click):
    _pick(win, shown)
    if shown == "claude":
        win.accept.setChecked(True)
    before = {s: win.settings.accepted(s) for s in CLOUD}
    chooses(win, to)
    box = getattr(win, click)
    box.setChecked(not box.isChecked())
    assert {s: win.settings.accepted(s) for s in CLOUD} == before and not Settings().accepted(to)


def test_the_window_takes_back_nothing_that_was_confirmed_in_the_assistant(win):
    _pick(win, "claude")
    wiz = chooses(win, "gemini")
    wiz.accept.setChecked(True)
    wiz.key.setText(KEY % "gemini")
    wiz.next()
    win.show_all.setChecked(True)
    assert Settings().accepted("gemini") and not Settings().accepted("claude")


def test_the_box_and_the_model_of_the_window_are_those_of_the_service_it_shows(win):
    _pick(win, "openai")
    chooses(win, "gemini")
    win.accept.setChecked(True)                      # an own click, for what is shown
    win.model.setCurrentIndex(1)
    win._settings_changed()
    s = Settings()
    assert s.accepted("openai") and not s.accepted("gemini")
    assert s["openai_model"] == win.model.itemData(1) and s["gemini_model"] == "auto"


def test_after_the_assistant_the_window_shows_its_service_and_a_click_confirms_it(win):
    _pick(win, "ollama")
    chooses(win, "gemini")
    win.wizard.skip()
    assert win.service.currentData() == "gemini" and not win.accept.isChecked()
    win.accept.setChecked(True)
    assert Settings().accepted("gemini")


@pytest.mark.parametrize("click", ["save", "start", "test", "models"])
@pytest.mark.parametrize("to", ["gemini", "openai", "ollama"])
def test_a_key_typed_in_the_window_is_the_one_of_the_service_it_shows(win, net, monkeypatch, to, click):
    _pick(win, "claude")
    win.accept.setChecked(True)
    win.settings["region"] = [0.1, 0.5, 0.3, 0.3]
    monkeypatch.setattr(win, "_start_looper", lambda: None)
    win.key.setText(KEY % "claude")
    chooses(win, to)
    {"save": win._save_key, "start": win.toggle, "test": win.test_service, "models": win._load_models}[click]()
    if click == "start":                             # the assistant comes first: nothing started, nothing taken
        assert not win.running and win.key.text() == KEY % "claude" and not win.settings.has_key("claude")
        win._save_key()
    for thread in threading.enumerate():
        if thread.name in ("test", "models"):
            thread.join(10)
    assert win.settings.api_key("claude") == KEY % "claude" and win.key.text() == ""
    assert not [s for s in CLOUD[1:] if win.settings.has_key(s)] and net.asked == []


@pytest.mark.parametrize("click", ["save", "start", "test", "models"])
@pytest.mark.parametrize("after", ["the list of models", "a deleted key"])
@pytest.mark.parametrize("to", ["gemini", "openai"])
def test_the_page_stays_the_one_of_the_marked_service(win, net, monkeypatch, to, after, click):
    """The assistant has chosen another one, and something about that one arrives in the window."""
    _pick(win, "claude")
    win.accept.setChecked(True)
    win.settings["region"] = [0.1, 0.5, 0.3, 0.3]
    monkeypatch.setattr(win, "_start_looper", lambda: None)
    ready(win.settings, to)
    chooses(win, to)
    if after == "a deleted key":
        win._delete_key(to)
    else:
        monkeypatch.setattr(services, "list_models", lambda settings, service: [("made-up-model", "Made up")])
        win._load_models()
        ends(win)
        assert win._listed == {to: [("made-up-model", "Made up")]} and win.model.findData("made-up-model") < 0
    kept = win.settings.api_key(to)
    assert win._shown_service == win.service.currentData() == "claude" and "Anthropic" in win.notice.text()
    win.key.setText(KEY % "claude")
    {"save": win._save_key, "start": win.toggle, "test": win.test_service, "models": win._load_models}[click]()
    if click == "start":                             # the assistant comes first
        assert not win.running and win.key.text() == KEY % "claude"
        win._save_key()
    ends(win)
    assert win.settings.api_key("claude") == KEY % "claude" and win.settings.api_key(to) == kept
    assert ("POST", "claude") not in net.asked


def test_a_list_of_models_belongs_to_the_page_of_its_service(win):
    """… whatever the assistant has chosen when it arrives; what is being typed for another one stays."""
    _pick(win, "openai")
    chooses(win, "gemini")
    win.key.setText(KEY % "openai")
    win._models_loaded("gemini", [("gemini-made-up", "Made up")])
    assert win.key.text() == KEY % "openai" and win.model.findData("gemini-made-up") < 0
    win._models_loaded("openai", [("gpt-made-up", "Made up")])
    assert win.model.findData("gpt-made-up") > 0


# ------------------------------------------------------------- one confirmation, two boxes
def both(win, service):
    """The window and the assistant show the same confirmed service."""
    ready(win.settings, service)
    win._setup_done()
    wiz = chooses(win, service)
    assert win.accept.isChecked() and wiz.accept.isChecked()
    return wiz


@pytest.mark.parametrize("click", ["test", "next"])
@pytest.mark.parametrize("service", CLOUD)
def test_what_was_taken_back_in_the_window_stays_so_in_the_assistant(win, net, service, click):
    wiz = both(win, service)
    win.accept.setChecked(False)
    assert not wiz.accept.isChecked() and not wiz.test_btn.isEnabled() and not wiz.next_btn.isEnabled()
    getattr(wiz, click)()
    ends(win)
    assert net.asked == [] and not win.settings.accepted(service) and service in win.settings.withdrawn
    wiz.skip()
    assert not Settings().accepted(service) and not win.accept.isChecked()


@pytest.mark.parametrize("click", ["show_all", "background", "to_tray", "hide_caps", "target"])
@pytest.mark.parametrize("service", CLOUD)
def test_what_was_taken_back_in_the_assistant_stays_so_in_the_window(win, service, click):
    wiz = both(win, service)
    wiz.accept.setChecked(False)
    if click == "target":
        win.target.setCurrentIndex(win.target.findData("fr"))
    else:
        getattr(win, click).setChecked(not getattr(win, click).isChecked())
    assert not Settings().accepted(service) and service in win.settings.withdrawn
    assert not win.accept.isChecked() and not wiz.accept.isChecked()


@pytest.mark.parametrize("service", CLOUD)
def test_a_click_on_either_box_is_seen_in_the_other(win, service):
    """… and the box alone changes: what else was chosen in the assistant stays."""
    wiz = both(win, service)
    wiz.back()
    wiz.target.setCurrentIndex(wiz.target.findData("fr"))
    wiz.next()
    wiz._store()
    for yes in (False, True):
        wiz.accept.setChecked(yes)
        win._pump()
        assert win.accept.isChecked() == yes == Settings().accepted(service) and Settings()["target"] == "fr"
    for yes in (False, True):
        win.accept.setChecked(yes)
        assert wiz.accept.isChecked() == wiz.test_btn.isEnabled() == yes == Settings().accepted(service)


def test_looking_at_a_service_in_the_assistant_confirms_and_takes_back_nothing(win):
    wiz = both(win, "claude")
    for service in ("gemini", "ollama", "openai", "claude"):
        wiz.back()
        wiz.radios[service].setChecked(True)
        wiz.next()
        win._pump()
        assert wiz.accept.isChecked() == (service in ("claude", "ollama"))
    assert win.settings["accepted"] == ["claude"] and not win.settings.withdrawn


# ------------------------------------------------------------- the key in the assistant
@pytest.mark.parametrize("before,after", [(a, b) for a in CLOUD for b in CLOUD if a != b])
def test_a_key_typed_for_one_service_is_gone_when_another_is_chosen(win, before, after):
    s, sent = win.settings, []

    class Service:
        def request(self, img):
            raise TranslateError("net")
    wiz = wizard.SetupWizard(s, make=lambda settings: sent.append(settings.api_key(settings["service"])) or Service())
    wiz.radios[before].setChecked(True)
    wiz.next()
    wiz.key.setText(KEY % before)
    wiz.back()
    wiz.radios[after].setChecked(True)
    wiz.next()
    assert wiz.key.text() == ""
    wiz.key.undo()
    assert wiz.key.text() == ""
    wiz.accept.setChecked(True)
    wiz.test()
    assert sent == [] and not s.has_key(before) and not s.has_key(after) and "paste an API key" in wiz.result.text()
    wiz.close()


def test_a_typed_key_stays_while_the_service_does(win):
    wiz = wizard.SetupWizard(win.settings)
    wiz.radios["claude"].setChecked(True)
    wiz.next()
    wiz.key.setText(KEY % "claude")
    wiz.back()
    wiz.next()
    assert wiz.key.text() == KEY % "claude"
    wiz.accept.setChecked(True)
    wiz.next()
    assert win.settings.api_key("claude") == KEY % "claude" and wiz.key.text() == ""
    wiz.close()


# ------------------------------------------------------------- taken back
@pytest.mark.parametrize("while_", ["GET", "POST"])
@pytest.mark.parametrize("service", CLOUD)
def test_no_picture_goes_out_once_the_confirmation_is_taken_back(net, service, while_):
    """While the list of models is asked for, or before the second try."""
    s = ready(Settings(), service)
    net.during = lambda method: s.set_accepted(service, False) if method == while_ else None
    built = services.make(s)
    with pytest.raises(TranslateError) as e:
        built.request(PICTURE)
    assert e.value.kind == "notice" and [m for m, _s in net.asked if m == "POST"] == (["POST"] if while_ == "POST" else [])
    assert built.model == ""                         # nothing was found out about a model
    asked = len(net.asked)
    assert services.test_request(s).kind == "notice"
    assert not [m for m, _s in net.asked[asked:] if m == "POST" or service == "gemini"]
    net.during = lambda method: None
    s.set_accepted(service, True)                    # confirmed again
    assert services.test_request(s).kind == "busy" and net.asked[-1] == ("POST", service)


def test_not_even_the_list_of_models_is_asked_for_at_google(net):
    s = ready(Settings(), "gemini")
    built = services.make(s)
    s.set_accepted("gemini", False)
    with pytest.raises(TranslateError) as e:
        built.request(PICTURE)
    assert e.value.kind == "notice" and net.asked == []


def test_the_list_of_models_is_not_asked_for_when_it_is_taken_back_just_before(net, monkeypatch):
    s = ready(Settings(), "gemini")
    monkeypatch.setattr(s, "api_key", lambda service: s.set_accepted(service, False) or KEY % service)
    assert services.list_models(s, "gemini").kind == "notice" and net.asked == []


@pytest.mark.parametrize("service", ["claude", "openai"])
def test_only_taking_it_back_stops_a_request(net, service):
    """Asking first is up to the window, as before."""
    s = Settings()
    s["service"] = service
    s.set_api_key(service, KEY % service)
    s.set_accepted(service, False)                   # it never was confirmed
    with pytest.raises(TranslateError) as e:
        services.make(s).request(PICTURE)
    assert e.value.kind == "busy" and net.asked[-1] == ("POST", service)


@pytest.mark.parametrize("service", CLOUD)
def test_a_test_goes_out_only_after_the_confirmation(net, service):
    s = Settings()
    s["service"] = service
    s.set_api_key(service, KEY % service)
    assert services.test_request(s).kind == "notice" and net.asked == []
    s.set_accepted(service, True)
    assert services.test_request(s).kind == "busy" and net.asked[-1] == ("POST", service)


@pytest.mark.parametrize("service", CLOUD)
def test_the_box_of_the_window_stops_what_is_under_way(win, net, service):
    """A real worker: unticked while the list of models is asked for. It is not counted either."""
    from fogtranslate.translate import Worker
    ready(win.settings, service)
    win._setup_done()
    inside, go = threading.Event(), threading.Event()

    def wait(method):
        inside.set()
        assert go.wait(10)
    net.during = wait
    worker = win.engine.worker = Worker(services.make(win.settings), lambda o: win.results.put(("answer", o)))
    win.running, win.looper = True, SimpleNamespace(stop=lambda: None, join=lambda t: None)
    win.engine._open = 1
    assert worker.submit(PICTURE) and inside.wait(10)
    win.accept.setChecked(False)
    go.set()
    assert worker._busy.acquire(timeout=10)
    win._pump()
    assert net.asked == [("GET", service)] and not win.running and win.engine.status == "unconfirmed"
    assert win.engine.open_requests() == 0 and sum(win.settings["requests"].values()) == 0


@pytest.mark.parametrize("service", CLOUD)
def test_a_confirmation_that_stays_changes_nothing(net, service):
    s = ready(Settings(), service)
    others = [x for x in CLOUD if x != service]
    s.set_accepted(others[0], True)
    net.during = lambda method: s.set_accepted(others[0], False)        # another service's
    assert services.test_request(s).kind == "busy"
    assert [m for m, _s in net.asked].count("POST") >= 2 and net.asked[0] == ("GET", service)


@pytest.mark.parametrize("while_", ["GET", "POST"])
@pytest.mark.parametrize("service", CLOUD)
def test_the_box_of_the_assistant_stops_its_test(win, net, service, while_):
    """A real test: unticked while the list of models is asked for, or before the second try."""
    ready(win.settings, service)
    wiz = chooses(win, service)
    inside, go = threading.Event(), threading.Event()

    def wait(method):
        if method == while_:
            inside.set()
            assert go.wait(10)
    net.during = wait
    wiz.test()
    assert inside.wait(10)
    before = list(net.asked)
    wiz.accept.setChecked(False)
    assert not Settings().accepted(service)          # at once
    go.set()
    ends(win)
    assert net.asked == before and before[-1] == (while_, service)
    assert "confirm the notice" in wiz.result.text() and sum(win.settings["requests"].values()) == 0
    wiz.skip()
    assert not Settings().accepted(service) and not win.accept.isChecked()


# ------------------------------------------------------------- a test is one of the service it was clicked for
@pytest.fixture
def late(monkeypatch):
    """Threads get their turn only with ``late()`` – the look at Ollama (it sends no picture) never does."""
    waiting = []
    monkeypatch.setattr(threading, "Thread", lambda target, name="", **kw: SimpleNamespace(
        start=lambda: name != "ollama" and waiting.append(target)))

    def run():
        assert len(waiting) == 1
        waiting.pop()()
    return run


@pytest.mark.parametrize("confirmed", [True, False])
@pytest.mark.parametrize("before,after", [("ollama", s) for s in CLOUD] + [("claude", "openai"), ("gemini", "claude")])
@pytest.mark.parametrize("where", ["window", "assistant", "assistant, then window"])
def test_a_test_never_goes_to_a_service_chosen_after_the_click(win, net, late, where, before, after, confirmed):
    s = win.settings
    ready(s, after)
    s.set_accepted(after, confirmed)
    s.withdrawn.clear()                              # not confirmed: never was
    if before == "ollama":
        s["service"] = before
    else:
        ready(s, before)
    win._setup_done()
    if where == "window":
        win.test_service()
    else:
        wiz = chooses(win, before)
        wiz.test()
    if where == "assistant":
        wiz.back()
        wiz.radios[after].setChecked(True)
        wiz.next()
    else:
        _pick(win, after)
    assert s["service"] == after
    late()
    ends(win)
    assert net.asked == [] and sum(s["requests"].values()) == 0 and win.engine.open_requests() == 0
    assert "failed" not in (win.status.text() if where == "window" else wiz.result.text())


@pytest.mark.parametrize("where", ["window", "assistant"])
@pytest.mark.parametrize("service", CLOUD)
def test_a_test_whose_thread_starts_late_asks_the_service_it_was_clicked_for(win, net, late, service, where):
    ready(win.settings, service)
    win._setup_done()
    clicked = win.test_service if where == "window" else chooses(win, service).test
    clicked()
    late()
    ends(win)
    assert {s for _m, s in net.asked} == {service} and net.asked[-1][0] == "POST"
    clicked()
    del net.asked[:]
    (win if where == "window" else win.wizard).accept.setChecked(False)
    late()
    ends(win)
    assert net.asked == []


@pytest.mark.parametrize("before,after", [("claude", "openai"), ("gemini", "claude"), ("openai", "ollama")])
def test_the_look_thread_asks_the_service_it_was_started_for(win, net, monkeypatch, before, after):
    """Another one is chosen in the assistant before the thread runs, and then the first one again."""
    made = []
    monkeypatch.setattr(app, "Looper", lambda engine, make, *a, **kw: made.append(make) or SimpleNamespace(
        start=lambda: None, stop=lambda: None, join=lambda t: None))
    ready(win.settings, before)
    win.settings["region"] = [0.1, 0.5, 0.3, 0.3]
    win._setup_done()
    win.toggle()
    win.settings.set_api_key(after, KEY % after) if after != "ollama" else None
    chooses(win, after)                              # stops it …
    win.wizard.back()
    win.wizard.radios[before].setChecked(True)
    win.wizard.next()
    win.toggle()
    assert len(made) == 1                            # not beside the assistant
    win.wizard.skip()
    win.toggle()                                     # … and it is started again
    win.settings["service"] = after
    built = made[-1]()
    win.settings["service"] = before
    with pytest.raises(TranslateError) as e:
        built.request(PICTURE)
    assert e.value.kind == "busy" and {s for _m, s in net.asked} == {before}


@pytest.mark.parametrize("after", ["openai", "gemini"])
def test_a_test_is_built_for_the_service_it_was_clicked_for(net, monkeypatch, after):
    """Another one is chosen right after the look at the confirmation."""
    s = ready(ready(Settings(), after), "claude")
    real = s.accepted

    def accepted(service):
        yes = real(service)
        s["service"] = after
        return yes
    monkeypatch.setattr(s, "accepted", accepted)
    assert services.test_request(s, None, "claude").kind == "changed"
    assert not [x for x in net.asked if x != ("GET", "claude")]
