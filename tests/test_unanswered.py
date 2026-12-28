"""FTR-0024: a request that went out and got no answer counts and is not repeated for ever; one that did not go out does not
count. ``--test`` keeps the rules of "Test service". Everything here is a dummy, or a server of this test on 127.0.0.1."""
import socket
import threading
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from fogtranslate import __main__ as program, claude, engine as en, gemini, http, ollama, openai, services, single
from fogtranslate.config import Settings
from fogtranslate.translate import Result, TranslateError
from test_field import Play, chat
from test_requests_costs import DAY, end, held
from test_waiting import message

PICTURE = np.zeros((40, 80, 3), np.uint8)
ALL = ("claude", "gemini", "openai", "ollama")


@pytest.fixture(autouse=True)
def _quick(monkeypatch):
    from fogtranslate import secret
    monkeypatch.setattr(secret, "CIPHER", lambda data, enc: bytes(b ^ 0x5A for b in data))
    monkeypatch.setattr("time.sleep", lambda t: None)


def today(settings=None):
    return (settings or Settings()).requests_today(datetime.now().strftime("%Y-%m-%d"))


# ------------------------------------------------------------- what the connection says
@pytest.fixture
def server():
    """A server of this PC that reads the whole request and then does what ``how`` says."""
    made = []

    def start(how):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        over = threading.Event()

        def run():
            c, _ = s.accept()
            c.settimeout(5)
            got = b""
            while b"THE END" not in got:
                more = c.recv(65536)
                if not more:                     # the other side has gone: nothing to wait for
                    break
                got += more
            if how == "half an answer":
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{")
            if how in ("silent", "half an answer"):
                over.wait(5)
            elif how == "an error":
                c.sendall(b"HTTP/1.1 503 Busy\r\nContent-Length: 2\r\n\r\n{}")
            c.close()
        t = threading.Thread(target=run, daemon=True)
        t.start()
        made.append((s, t, over))
        return "http://127.0.0.1:%d/" % s.getsockname()[1]
    yield start
    for s, t, over in made:
        over.set()
        t.join(5)
        s.close()


def ask(url, timeout=5.0):
    return http.exchange("POST", url, {}, {"picture": "x" * 50_000, "last": "THE END"}, timeout)


@pytest.mark.parametrize("how,timeout", [("silent", 0.5), ("closed", 5.0)])
def test_a_request_that_arrived_whole_may_have_been_charged(server, how, timeout):
    with pytest.raises(http.NoAnswer):
        ask(server(how), timeout)


def test_an_answer_that_breaks_off_was_charged(server):
    with pytest.raises(http.Unread):
        ask(server("half an answer"), 0.5)
    assert ask(server("an error"))[0] == 503


def test_a_request_nobody_takes_did_not_arrive():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(http.NetError) as e:
        ask("http://127.0.0.1:%d/" % port)
    assert not isinstance(e.value, http.NoAnswer)


@pytest.mark.parametrize("error", [socket.gaierror(11001, "x"), TimeoutError("connect"), ConnectionResetError("x"), OSError("x")])
def test_an_error_before_the_last_byte_is_out_did_not_arrive(monkeypatch, error):
    """No name, no connection, or it broke off while sending: the real ``urllib``, only the connection is made up."""
    import http.client

    def connect(self):
        raise error
    monkeypatch.setattr(http.client.HTTPConnection, "connect", connect)
    from fogtranslate import http as fhttp
    with pytest.raises(fhttp.NetError) as e:
        ask("http://127.0.0.1:9/")
    assert not isinstance(e.value, fhttp.NoAnswer) and str(e.value) == type(error).__name__


# ------------------------------------------------------------- what a service makes of it
def made(monkeypatch, service, todo):
    """The program's own translator; ``todo``: what each picture sent meets, the last one again and again."""
    s, posts = Settings(), []
    s["service"], s[services.MODEL_SETTING[service]] = service, ollama.DEFAULT_MODEL if service == "ollama" else "auto"
    if service != "ollama":
        s.set_api_key(service, "made-up")
        s.set_accepted(service, True)

    def exchange(method, url, *a, **k):
        if url.endswith("/api/tags"):
            return 200, {"models": [{"name": ollama.DEFAULT_MODEL}]}, {}
        if method == "GET" or url.endswith("/api/show"):
            return 500, {}, {}
        posts.append(url)
        what = todo[min(len(posts), len(todo)) - 1]
        if isinstance(what, Exception):
            raise what
        return what, {}, {}
    monkeypatch.setattr(http, "exchange", exchange)
    for module in (claude, gemini, openai):
        for name in ("POST", "GET"):
            if hasattr(module, name):
                full = getattr(module, name) is claude.POST or module is claude and name == "POST"
                monkeypatch.setattr(module, name, exchange if full else lambda *a, **k: exchange(*a, **k)[:2])
    monkeypatch.setattr(ollama.http, "request", lambda *a, **k: exchange(*a, **k)[:2])
    return s, posts


def failed(s):
    with pytest.raises(TranslateError) as e:
        services.make(s).request(PICTURE)
    return e.value


@pytest.mark.parametrize("service", ALL)
def test_every_service_says_when_no_answer_came(monkeypatch, service):
    s, posts = made(monkeypatch, service, [http.NoAnswer("TimeoutError")])
    e = failed(s)
    assert posts and e.unanswered and e.kind == ("server" if service == "ollama" else "net")
    s, posts = made(monkeypatch, service, [http.NetError("URLError")])
    assert posts == [] and not failed(s).unanswered and posts


@pytest.mark.parametrize("service", ["claude", "gemini", "openai"])
@pytest.mark.parametrize("then", [http.NetError("URLError"), 503, 429, 400])
def test_it_holds_whatever_the_second_try_meets(monkeypatch, service, then):
    s, posts = made(monkeypatch, service, [http.NoAnswer("RemoteDisconnected"), then])
    if service == "gemini":
        s["gemini_model"] = "gemini-3.8-flash"                   # a fixed one: no other steps in, so it is asked twice
    assert failed(s).unanswered and len(posts) >= 2


def test_it_is_about_one_request_only(monkeypatch):
    s, posts = made(monkeypatch, "openai", [http.NoAnswer("x"), http.NoAnswer("x"), http.NetError("URLError")])
    translator = services.make(s)
    said = []
    for _ in range(2):
        with pytest.raises(TranslateError) as e:
            translator.request(PICTURE)
        said.append(e.value.unanswered)
    assert said == [True, False]


# ------------------------------------------------------------- counting and waiting
def silent(kind="net"):
    e = TranslateError(kind, "TimeoutError")
    e.unanswered = True
    return e


def waits(p, outcome):
    """The pause after this answer; then it is over."""
    assert p.look(chat(3), 4) == 1
    end(p, outcome)
    wait = p.e._not_before - p.t
    p.t = max(p.t, p.e._not_before) + 1
    return wait


def test_without_an_answer_it_counts_and_waits_longer_each_time():
    p = held()
    assert [waits(p, silent()) for _ in range(6)] == [10, 20, 40, 80, 120, 120]
    assert p.s.requests_today(DAY) == 6 and p.s["spent"][DAY[:7]] == 0.0 and p.e.error == "net"


def test_what_did_not_arrive_counts_nothing_and_waits_as_ever():
    p = held()
    assert [waits(p, TranslateError("net")) for _ in range(5)] == [en.ERROR_WAIT_S] * 5
    assert p.s.requests_today(DAY) == 0


@pytest.mark.parametrize("answer", [message(), Result([], 0.01), TranslateError("refused")], ids=["read", "empty", "refused"])
def test_any_answer_ends_the_row(answer):
    p = held()
    assert [waits(p, silent()), waits(p, silent())] == [10, 20]
    waits(p, answer)
    p.e._mute = False
    p.e.new_area()
    assert waits(p, silent()) == 10


def test_another_service_ends_the_row():
    p = held()
    waits(p, silent()), waits(p, silent())
    p.s["service"] = "openai"
    p.e.starting(p.worker)
    assert waits(p, silent()) == 10


def test_a_reached_limit_of_the_service_waits_no_less():
    p = held()
    assert waits(p, silent("quota")) == en.QUOTA_WAIT_S and p.s.requests_today(DAY) == 1


def test_the_text_stays_and_the_daily_limit_holds():
    p = held(daily_cap=3)
    for _ in range(3):
        waits(p, silent())
    assert p.look(chat(3), 40) == 0 and p.e.status == "cap" and p.s.requests_today(DAY) == 3


def test_counted_when_the_program_ends_it_is_not_counted_again():
    p = held()
    assert p.look(chat(3), 4) == 1
    p.e.count_open()
    end(p, silent())
    assert p.s.requests_today(DAY) == 1


def test_a_test_without_an_answer_counts():
    s = Settings()
    services.count_test(s, TranslateError("net"))
    assert today() == 0
    services.count_test(s, silent())
    assert today() == 1 and sum(Settings()["spent"].values()) == 0


def test_five_minutes_without_an_answer():
    p = Play()
    p.answer = lambda reads: p.e.answer(silent())
    n = p.look(chat(3), 600)
    assert n == p.s.requests_today(DAY) == 6                    # after 0, 10, 30, 70, 150 and 270 seconds


# ------------------------------------------------------------- --test
@pytest.fixture
def line(monkeypatch, tmp_path):
    from PIL import Image
    pic = tmp_path / "chat.png"
    Image.fromarray(PICTURE).save(pic)
    monkeypatch.setattr(program, "_log_setup", lambda: None)
    x = SimpleNamespace(asked=[], outcome=Result([], 0.02))

    def make(settings, service=""):
        def request(img):
            x.asked.append((settings["service"], service))
            if isinstance(x.outcome, BaseException):
                raise x.outcome
            return x.outcome
        return SimpleNamespace(request=request)
    monkeypatch.setattr(services, "make", make)
    x.run = lambda service="claude": program.main(["--test", str(pic)] + (["--service", service] if service else []))
    s = Settings()
    s["service"] = "ollama"
    s.set_accepted("claude", True)
    s.save()
    return x


def test_the_command_counts_and_keeps_the_service_chosen_in_the_window(line, capsys):
    assert line.run() == 0 and line.asked == [("claude", "claude")]
    s = Settings()
    assert today(s) == 1 and sum(s["spent"].values()) == pytest.approx(0.02) and s["service"] == "ollama"
    assert "Cost about" in capsys.readouterr().out
    assert line.run("") == 0 and line.asked[1] == ("ollama", "ollama")


def test_the_command_sends_nothing_without_the_confirmation(line, capsys):
    assert line.run("openai") == 1 and line.asked == [] and today() == 0
    assert "confirm the notice" in capsys.readouterr().out


def test_the_command_sends_nothing_at_the_daily_limit(line, capsys):
    s = Settings()
    s["daily_cap"] = 10
    for _ in range(9):
        services.count_test(s, Result([], 0.0))
    assert line.run() == 0 and line.run() == 1
    assert len(line.asked) == 1 and today() == 10 and "daily limit" in capsys.readouterr().out


@pytest.mark.parametrize("outcome,counts", [(TranslateError("net"), 0), (silent(), 1), (TranslateError("refused"), 1)])
def test_the_command_counts_like_the_button(line, outcome, counts):
    line.outcome = outcome
    assert line.run() == 1 and today() == counts and Settings()["service"] == "ollama"


def test_the_command_counts_what_is_broken_off(line):
    line.outcome = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        line.run()
    assert today() == 1 and Settings()["service"] == "ollama"


def test_the_command_sends_nothing_while_the_settings_cannot_be_read(line, monkeypatch):
    load = Settings._load

    def locked(self):
        load(self)
        self.locked = True
    monkeypatch.setattr(Settings, "_load", locked)
    assert line.run() == 1 and line.asked == []


def test_the_command_does_not_run_beside_the_program(line, monkeypatch, capsys):
    shown = []
    monkeypatch.setattr(single, "claim", lambda show=True, sure=False: shown.append((show, sure)) and False)
    assert line.run() == 1 and line.asked == [] and shown == [(False, True)]
    assert "is running" in capsys.readouterr().out


@pytest.mark.skipif(not hasattr(__import__("ctypes"), "WinDLL"), reason="Windows only")
def test_the_command_leaves_the_window_of_the_program_alone(line):
    """The real event of Windows, under a name of its own."""
    k32 = single._k32()
    other = k32.CreateEventW(None, False, False, single.EVENT_NAME)
    try:
        assert line.run() == 1 and line.asked == []
        assert k32.WaitForSingleObject(other, 0) != 0            # nobody asked for the window
    finally:
        k32.CloseHandle(other)
    assert line.run() == 0 and single._event is None             # and it takes the name only while it runs
