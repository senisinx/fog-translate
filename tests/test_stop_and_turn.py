"""FTR-0024: what happens right before a picture goes out – "Stop", the turn after a test, a model that is on this PC – and an
area marked before there was a settings file. Every service here is a dummy, and so is the time."""
import json
import queue
import threading
from types import SimpleNamespace

import pytest

from fogtranslate import http, looper, ollama, services
from fogtranslate.config import Settings
from fogtranslate.translate import Result, TranslateError, Worker
import test_limits_and_counts
import test_own_click as oc
from test_field import GAME, Play
from test_requests_costs import chat
from test_unanswered import PICTURE

google, _a_cipher = test_limits_and_counts.google, oc._a_cipher
LIMIT = 10
AREA = [0.1, 0.5, 0.2, 0.3]
READ = {"message": {"content": json.dumps({"lines": []})}}


# ------------------------------------------------------------- the area
def test_the_first_area_of_all_is_kept():
    s = Settings()                                   # no file yet
    s["region"] = AREA
    assert s["region_space"] == "window"             # 1.0 keeps it as well
    assert s.save() and Settings()["region"] == AREA


def test_the_first_area_marked_in_the_window_is_kept():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication
    from fogtranslate.app import MainWindow
    app = QApplication.instance() or QApplication([])
    win = MainWindow(Settings())
    win.settings.save()
    win.picker = SimpleNamespace()
    win._picked(AREA)
    assert Settings()["region"] == AREA and app
    win.close()


@pytest.mark.parametrize("space,kept", [({"region_space": "window"}, True), ({"region_space": ""}, True), ({}, False),
                                        ({"region_space": 5}, False), ({"region_space": "game"}, False)], ids=repr)
def test_only_an_area_from_before_the_whole_window_counted_is_dropped(space, kept):
    """1.0 wrote an empty value when it had started without a file; the versions before 0.7.1 wrote none at all."""
    s = Settings()
    s.save()
    with open(s.path, encoding="utf-8") as fh:
        data = json.load(fh)
    del data["region_space"]
    with open(s.path, "w", encoding="utf-8") as fh:
        json.dump({**data, "region": AREA, **space}, fh)
    s = Settings()
    assert s["region"] == (AREA if kept else None)
    assert s.save() and Settings()["region"] == s["region"]


# ------------------------------------------------------------- the turn after a test
def a_test_meanwhile(g, seconds=2):
    def test():
        g.t += seconds
        services.test_request(g.s, None, "gemini")
        g.t += 1
    g.during = test


def test_the_picture_goes_out_when_the_distance_is_over(google):
    """… the very same one: with every line that had waited for it."""
    a_test_meanwhile(google)
    google.busy = False
    google.translate()
    assert google.posts[0] == 102.0 and google.posts[1] == pytest.approx(108.5)
    assert google.bodies[1] != google.bodies[0] and google.bodies[1] == google.picture(PICTURE)
    assert google.made.sent_at >= 108.5


def test_a_second_test_in_the_meantime_moves_the_turn(google):
    a_test_meanwhile(google)
    google.waiting = lambda: services.test_request(google.s, None, "gemini")
    google.translate()
    assert google.posts[:2] == [102.0, 104.0] and google.posts[2] == pytest.approx(110.5)


@pytest.mark.parametrize("what,kind", [("service", "changed"), ("confirmation", "notice"), ("key", "key"), ("stop", "changed")])
def test_everything_is_looked_at_again_after_the_wait(google, what, kind):
    a_test_meanwhile(google)

    def waiting():
        if what == "service":
            google.s["service"] = "claude"
        elif what == "confirmation":
            google.s.set_accepted("gemini", False)
        elif what == "key":
            google.s.set_api_key("gemini", "made-up-other")
        else:
            google.stop()
    google.waiting = waiting
    e = google.translate()
    assert e.kind == kind and google.posts == [102.0] and not e.unanswered


@pytest.mark.parametrize("when", ["waiting", "searching"])
@pytest.mark.parametrize("area", [[0.1, 0.6, 0.1, 0.1], AREA], ids=["smaller", "the same"])
def test_a_picture_of_the_area_before_stays_here_after_the_wait(google, when, area):
    """The whole way: marked again while its turn is not yet there. The new area is read as ever."""
    p = Play()
    p.e.settings = google.s
    p.s, google.s["region"] = google.s, AREA
    google.made.stopped = google
    p.worker.translator = google.made
    a_test_meanwhile(google)
    test = google.during
    if when == "searching":
        google.during = lambda: (test(), p.e.new_area(area))
    else:
        google.waiting = lambda: p.e.new_area(area)
    p.e._waits, p.e._open = True, 1                  # this request
    e = google.translate()
    assert google.posts == [102.0] and e.kind == "changed" and not e.unanswered
    pause = p.e._not_before
    p.e.answer(e)
    assert p.e.open_requests() == 0 and sum(google.s["requests"].values()) == 0
    assert p.e._not_before == pause and p.e.error == "" and google.s["region"] == area
    n = google.t = google.t + 100
    google.translate()                               # a picture of the new area
    assert google.posts[1] == n


def test_a_picture_that_does_not_wait_goes_out_as_ever(google):
    google.s["region"] = AREA
    google.during = lambda: google.s.__setitem__("region", list(AREA))
    google.translate()
    assert google.posts[0] == 100.0


def test_a_stop_ends_the_wait_at_once(monkeypatch):
    """With the real clock: the wait is for hours."""
    s = oc.ready(Settings(), "gemini")
    s["service"] = "gemini"
    monkeypatch.setitem(services.SERVICE_GAP_S, "gemini", 9999.0)
    monkeypatch.setattr(services.gemini, "GET", lambda *a, **k: (500, {}))
    monkeypatch.setattr(services.gemini, "POST", lambda *a, **k: posts.append(1) or (400, {}))
    posts, got, waits = [], queue.Queue(), threading.Event()
    made = services.make(s)
    s.went_out["gemini"] = services.time.monotonic()

    class Stopped(threading.Event):
        def wait(self, timeout=None):
            waits.set()
            return super().wait(timeout)
    made.stopped = Stopped()
    worker = Worker(made, got.put)
    assert worker.submit(PICTURE) and waits.wait(LIMIT) and got.empty()
    made.stopped.set()
    assert got.get(timeout=LIMIT).kind == "changed" and posts == []


# ------------------------------------------------------------- "Stop"
def exchange(monkeypatch, service, get, post):
    """The program's own translator; ``get`` answers for the models, ``post`` for a picture."""
    s = Settings()
    s["service"] = service
    if service == "ollama":
        monkeypatch.setattr(ollama.http, "request", lambda method, url, *a: (post if url.endswith("/api/chat") else get)())
        monkeypatch.setattr(ollama, "available", lambda port: get()[1]["models"])
    else:
        oc.ready(s, service)
        module = services.MODULES[service]
        full = service == "claude"
        monkeypatch.setattr(module, "POST", lambda *a, **k: (*post(), {}) if full else post())
        monkeypatch.setattr(module, "GET", lambda *a, **k: get())
    monkeypatch.setattr("time.sleep", lambda t: None)
    return services.make(s)


def models(service):
    return (200, {"models": [{"name": ollama.SUGGESTED[0], "id": ollama.SUGGESTED[0]}]}) if service == "ollama" else (500, {})


@pytest.mark.parametrize("service", ["claude", "gemini", "openai", "ollama"])
def test_nothing_goes_out_when_stop_came_during_the_search_for_the_model(monkeypatch, service):
    posts = []

    def get():
        made.stopped.set()
        return models(service)
    made = exchange(monkeypatch, service, get, lambda: posts.append(1) or (500, {}))
    with pytest.raises(TranslateError) as e:
        made.request(PICTURE)
    assert posts == [] and e.value.kind == "changed" and not e.value.unanswered


@pytest.mark.parametrize("silent", [False, True], ids=["answered", "no answer"])
@pytest.mark.parametrize("service", ["claude", "gemini", "openai"])
def test_no_second_try_after_a_stop_and_the_first_counts_as_ever(monkeypatch, service, silent):
    posts = []

    def post():
        posts.append(1)
        made.stopped.set()
        if silent:
            raise http.NoAnswer("x")
        return 503, {}
    made = exchange(monkeypatch, service, lambda: models(service), post)
    with pytest.raises(TranslateError) as e:
        made.request(PICTURE)
    assert len(posts) == 1 and e.value.unanswered is silent


def test_a_test_goes_out_although_the_translation_is_stopped(monkeypatch):
    posts = []
    made = exchange(monkeypatch, "claude", lambda: (500, {}), lambda: posts.append(1) or (400, {}))
    made.stopped.set()
    s = oc.ready(Settings(), "claude")
    s["service"] = "claude"
    services.test_request(s, None, "claude")
    assert posts


def test_the_stop_of_the_look_thread_is_the_one_of_its_translator(monkeypatch):
    """The whole way: a look asks, the models are looked for, "Stop", nothing goes out."""
    p, posts, said, searching, go = Play(), [], queue.Queue(), threading.Event(), threading.Event()

    def get():
        searching.set()
        assert go.wait(LIMIT)
        return 500, {}
    made = exchange(monkeypatch, "claude", get, lambda: posts.append(1) or (400, {}))
    picture = chat(3)
    grabber = SimpleNamespace(grab=lambda box: picture, close=lambda: None)
    loop = looper.Looper(p.e, lambda: made, said.put, 0.2, grabber_factory=lambda: grabber, find_game=lambda: GAME,
                         in_front=lambda g: True, region_free=lambda *a: True)
    p.e.clock = looper.time.monotonic
    loop.start()
    try:
        assert searching.wait(LIMIT)
    finally:
        loop.stop()
        go.set()
        loop.join(LIMIT)
    while True:
        kind, value = said.get(timeout=LIMIT)
        if kind == "answer":
            break
    assert value.kind == "changed" and posts == []
    p.e.answer(value)
    assert p.e.open_requests() == 0 and sum(p.s["requests"].values()) == 0


# ------------------------------------------------------------- a model that is on this PC
HERE = [{"name": "gemma3:4b"}, {"name": "my-eyes:latest"}, {"name": "hf.co/some/one:Q4_K_M"}, {"name": "Two:latest"}]
AWAY = [{"name": "gpt-oss:120b-cloud"}, {"name": "kimi:cloud"}, {"name": "renamed:latest", "remote_host": "https://x"},
        {"name": "other:1", "remote_model": "y"}, {"name": "two:latest", "remote_host": "https://x"}]


@pytest.fixture
def pc(monkeypatch):
    """Ollama as a dummy: ``sent`` = the models that got a picture."""
    x = SimpleNamespace(sent=[], asked=0, tags=(200, {"models": HERE + AWAY}))

    def request(method, url, headers, body, timeout):
        if url.endswith("/api/tags"):
            x.asked += 1
            if isinstance(x.tags, Exception):
                raise x.tags
            return x.tags
        assert url.endswith("/api/chat") and body["messages"][1]["images"]
        x.sent.append(body["model"])
        return 200, READ
    monkeypatch.setattr(ollama.http, "request", request)
    monkeypatch.setattr(ollama, "available", lambda port: x.found)
    x.found = []

    def ask(model):
        s = Settings()
        s["service"], s["ollama_model"] = "ollama", model
        try:
            return services.make(s).request(PICTURE)
        except TranslateError as e:
            return e
    x.ask = ask
    return x


@pytest.mark.parametrize("model", ["gpt-oss:120b-cloud", "GPT-OSS:120B-Cloud", "kimi:cloud", "never-seen:cloud", "renamed",
                                   "renamed:latest", "library/renamed", "other:1", "two", "nobody:7b"])
def test_no_picture_goes_to_a_model_that_is_not_on_this_pc(pc, model):
    e = pc.ask(model)
    assert pc.sent == [] and e.kind == "model" and services.ERRORS["model"]
    pc.found = [{"id": "gemma3:4b"}]                 # one that is here steps in, as for any model that is gone
    assert isinstance(pc.ask(model), Result) and pc.sent == ["gemma3:4b"]


@pytest.mark.parametrize("model", ["gemma3:4b", "Gemma3:4B", "my-eyes", "my-eyes:latest", "library/gemma3:4b",
                                   "registry.ollama.ai/library/gemma3:4b", "hf.co/some/one:Q4_K_M"])
def test_a_model_on_this_pc_typed_by_hand_works(pc, model):
    assert isinstance(pc.ask(model), Result) and pc.sent == [model]


@pytest.mark.parametrize("tags", [http.NetError("x"), (500, {}), (200, {})], ids=["silent", "error", "odd"])
def test_nothing_goes_out_when_ollama_does_not_say_what_is_here(pc, tags):
    pc.tags = tags
    assert pc.ask("gemma3:4b").kind == "server" and pc.sent == []


def made_for(model):
    s = Settings()
    s["service"], s["ollama_model"] = "ollama", model
    return services.make(s)


def test_a_model_is_looked_for_once_and_not_before_every_picture(pc):
    made = made_for("gemma3:4b")
    assert isinstance(made.request(PICTURE), Result)
    pc.tags = http.NetError("x")                     # the list alone fails: the pictures do not need it any more
    assert isinstance(made.request(PICTURE), Result) and isinstance(made.request(PICTURE), Result)
    assert pc.sent == ["gemma3:4b"] * 3 and pc.asked == 1
    assert pc.ask("gemma3:4b").kind == "server"      # another translator looks for itself
    assert pc.sent == ["gemma3:4b"] * 3


@pytest.mark.parametrize("model,looks", [("kimi:cloud", 0), ("renamed", 3), ("nobody:7b", 3)])
def test_a_refused_model_is_refused_before_every_picture(pc, model, looks):
    made = made_for(model)
    for _ in range(3):
        with pytest.raises(TranslateError) as e:
            made.request(PICTURE)
        assert e.value.kind == "model"
    assert pc.sent == [] and pc.asked == looks


def test_a_look_that_failed_does_not_count(pc):
    made, tags = made_for("renamed"), pc.tags
    for answer, kind in ((http.NetError("x"), "server"), ((500, {}), "server"), (tags, "model")):
        pc.tags = answer
        with pytest.raises(TranslateError) as e:
            made.request(PICTURE)
        assert e.value.kind == kind and pc.sent == []


def test_each_model_is_looked_for_itself(pc):
    made = made_for("gemma3:4b")
    assert isinstance(made.request(PICTURE), Result)
    with pytest.raises(TranslateError):
        made._build("renamed").request(PICTURE)
    assert pc.sent == ["gemma3:4b"]
