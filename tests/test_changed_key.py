"""FTR-0024: a key belongs to what was built with it. With another key saved, everything built before is over – and the same
key saved once more changes nothing. All keys are made up, every service is a dummy."""
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6.QtWidgets")

import test_own_click as oc  # noqa: E402
import test_switching  # noqa: E402
from fogtranslate import http, services  # noqa: E402
from fogtranslate.config import Settings  # noqa: E402
from fogtranslate.translate import TranslateError  # noqa: E402

win, _a_cipher = test_switching.win, oc._a_cipher
NEW = "made-up-new"


@pytest.fixture
def sent(monkeypatch):
    """The key of every request; ``during`` runs while one is under way."""
    n = SimpleNamespace(keys=[], during=lambda: None)

    def exchange(method, url, headers=None, *a, **kw):
        n.keys.append(next(v for k, v in headers.items() if k.lower() in ("x-api-key", "x-goog-api-key", "authorization"))
                      .replace("Bearer ", ""))
        n.during()
        return 503, {}, {}
    monkeypatch.setattr(http, "exchange", exchange)
    monkeypatch.setattr(services.MODULES["claude"], "POST", exchange)
    monkeypatch.setattr("time.sleep", lambda t: None)
    return n


def kind(translator):
    with pytest.raises(TranslateError) as e:
        translator.request(oc.PICTURE)
    return e.value.kind


@pytest.mark.parametrize("service", oc.CLOUD)
def test_another_key_ends_what_was_built_before(sent, service):
    s = oc.ready(Settings(), service)
    built = services.make(s)
    s.set_api_key(service, NEW)
    assert kind(built) == "key" and sent.keys == []
    assert services.test_request(s).kind != "key"               # a test right after it goes out with the new one
    assert sent.keys and set(sent.keys) == {NEW}


@pytest.mark.parametrize("service", oc.CLOUD)
def test_no_second_try_goes_out_with_the_key_before(sent, service):
    s = oc.ready(Settings(), service)
    built = services.make(s)
    sent.during = lambda: s.set_api_key(service, NEW)
    kind(built)
    assert sent.keys == [oc.KEY % service]


@pytest.mark.parametrize("service", oc.CLOUD)
def test_the_same_key_or_one_of_another_service_ends_nothing(sent, service):
    s = oc.ready(Settings(), service)
    built = services.make(s)
    s.set_api_key(service, " %s\n" % (oc.KEY % service))
    s.set_api_key(next(x for x in oc.CLOUD if x != service), NEW)
    assert kind(built) != "key" and set(sent.keys) == {oc.KEY % service}


def test_a_key_kept_for_this_run_only_counts_as_well(sent, monkeypatch):
    from fogtranslate import secret
    s = oc.ready(Settings(), "claude")
    built = services.make(s)

    def cannot(key):
        raise secret.CannotProtect()
    monkeypatch.setattr(secret, "protect", cannot)
    assert not s.set_api_key("claude", NEW) and kind(built) == "key"
    built = services.make(s)
    s.set_api_key("claude", NEW)
    assert kind(built) != "key" and set(sent.keys) == {NEW}


@pytest.mark.parametrize("key", [NEW, ""], ids=["another", "none"])
@pytest.mark.parametrize("service", oc.CLOUD)
def test_a_stored_key_that_cannot_be_read_is_never_the_same(sent, monkeypatch, service, key):
    from fogtranslate import secret
    s = oc.ready(Settings(), service)
    built = services.make(s)
    monkeypatch.setenv(Settings.ENV_KEYS[service], NEW)
    read = secret.unprotect
    monkeypatch.setattr(secret, "unprotect", lambda text: "")   # for a moment
    s.set_api_key(service, key)
    monkeypatch.setattr(secret, "unprotect", read)
    assert kind(built) == "key" and sent.keys == []


def test_no_key_where_there_was_none_changes_nothing():
    s = Settings()
    s.set_api_key("claude", "")
    assert not s.key_changes.get("claude")


def test_the_key_of_the_environment_saved_as_well_is_the_same(sent, monkeypatch):
    s = Settings()
    s["service"] = "claude"
    s.set_accepted("claude", True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", NEW)
    built = services.make(s)
    s.set_api_key("claude", NEW)
    assert kind(built) != "key" and set(sent.keys) == {NEW}


# ------------------------------------------------------------- the window
@pytest.fixture
def running(win, monkeypatch):
    """The window while it translates with Claude; ``starts``: how often the translator was built anew."""
    starts = []
    oc.ready(win.settings, "claude")
    win._setup_done()

    def started():
        starts.append(win.settings.api_key(win.settings["service"]))
        win._asked = win._asks()
    monkeypatch.setattr(win, "_start_looper", started)
    win.running = True
    win._start_worker()
    starts.clear()
    return SimpleNamespace(win=win, starts=starts)


@pytest.mark.parametrize("typed,starts", [(NEW, [NEW]), (oc.KEY % "claude", [])], ids=["another", "the same"])
def test_a_key_saved_in_the_window(running, typed, starts):
    running.win.key.setText(typed)
    running.win._save_key()
    running.win._pump()
    assert running.starts == starts and running.win.running


@pytest.mark.parametrize("typed,starts", [(NEW, [NEW]), (oc.KEY % "claude", [])], ids=["another", "the same"])
def test_a_key_saved_in_the_assistant_while_the_window_translates(running, typed, starts):
    win = running.win
    win.open_setup()                                            # stops it; started again beside the assistant
    win.running = True
    win._start_worker()
    running.starts.clear()
    wiz = win.wizard
    wiz.next()
    wiz.key.setText(typed)
    wiz.next()
    win._pump()                                                 # at once, not only when the assistant is closed
    assert running.starts == starts
    wiz.skip()
    win._pump()
    assert running.starts == starts and win.running


def test_a_key_of_another_service_saved_in_the_assistant_starts_nothing_anew(running):
    win = running.win
    win.open_setup()
    win.running = True
    win._start_worker()
    running.starts.clear()
    win.settings.set_api_key("openai", NEW)
    win._pump()
    win.wizard.skip()
    assert running.starts == [] and win.running
