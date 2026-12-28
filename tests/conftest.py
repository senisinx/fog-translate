import ipaddress
import os
import socket
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


import pytest

# ---------------------------------------------------------------- no test reaches the internet (FTR-0008, TASK-002)
# Set once for the whole run and below everything else: a forgotten dummy, a thread and ``monkeypatch.undo()`` are
# covered too. Only this PC itself is allowed (some tests start a small server).
NET_ATTEMPTS: list[str] = []


class NoNetwork(OSError):
    """What the program sees – like a PC without a connection."""


def _this_pc(host) -> bool:
    if isinstance(host, (bytes, bytearray)):
        host = bytes(host).decode("ascii", "replace")
    if host in (None, "", "localhost"):
        return True
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


def _only_this_pc(what: str, host):
    if not _this_pc(host):
        NET_ATTEMPTS.append("%s %s (thread %s)" % (what, host, threading.current_thread().name))
        raise NoNetwork("no network in tests: %s %s" % (what, host))


def _lock_the_network():
    def method(name):
        real = getattr(socket.socket, name)

        def call(self, *args):
            address = args[-1]                             # sendto(data, [flags,] address)
            if self.family in (socket.AF_INET, socket.AF_INET6):
                _only_this_pc(name, address[0])
                if address[1] == 11434:                    # never the Ollama that may run on this PC: as if there were none
                    raise ConnectionRefusedError("no Ollama in tests")
            return real(self, *args)
        setattr(socket.socket, name, call)

    def lookup(name):
        real = getattr(socket, name)

        def call(host, *args, **kwargs):
            _only_this_pc(name, host[0] if isinstance(host, tuple) else host)
            return real(host, *args, **kwargs)
        setattr(socket, name, call)
    for name in ("connect", "connect_ex", "sendto"):
        method(name)
    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo"):
        lookup(name)
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "*"         # a proxy on this PC would be a way out


_lock_the_network()


@pytest.fixture(autouse=True)
def _no_network():
    """A try fails the test, also when the program caught the error."""
    yield
    tried = NET_ATTEMPTS[:]
    NET_ATTEMPTS.clear()
    if tried:
        pytest.fail("the test tried to reach the network: " + "; ".join(tried), pytrace=False)


def pytest_sessionfinish(session, exitstatus):
    """A thread that tried it after the last test."""
    if NET_ATTEMPTS:
        print("\nnetwork tried after the last test: " + "; ".join(NET_ATTEMPTS))
        session.exitstatus = 1


@pytest.fixture(autouse=True)
def _own_data_dir(tmp_path, monkeypatch):
    """Never the real settings folder; never a real key from the environment."""
    monkeypatch.setenv("FOGTRANSLATE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)


@pytest.fixture(autouse=True)
def _no_game(monkeypatch):
    """Dead by Daylight may be running on this PC: no test finds (or reads) the real game."""
    from fogtranslate import window
    monkeypatch.setattr(window, "find_game", lambda: None)


@pytest.fixture(autouse=True)
def _own_name(monkeypatch):
    """Fog Translate may be running on this PC: no test takes its name or calls its window."""
    from fogtranslate import single
    monkeypatch.setattr(single, "EVENT_NAME", "Local\\FogTranslate.Test.%d" % os.getpid())
    monkeypatch.setattr(single, "let_go", False)


@pytest.fixture
def windows_fonts():
    """The real fonts for this test (→ their names; a server has not all): Qt's offscreen platform finds none on Windows
    and draws boxes of one width."""
    from PySide6.QtGui import QFontDatabase
    folder = os.path.join(os.environ.get("WINDIR", ""), "Fonts")
    paths = [os.path.join(folder, name) for name in ("segoeui.ttf", "YuGothM.ttc", "YuGothR.ttc", "msyh.ttc", "malgun.ttf")]
    if not os.path.exists(paths[0]):
        pytest.skip("the fonts of Windows are not here")
    ids = [QFontDatabase.addApplicationFont(p) for p in paths if os.path.exists(p)]
    yield {name for n in ids for name in QFontDatabase.applicationFontFamilies(n)}
    for n in ids:
        QFontDatabase.removeApplicationFont(n)


@pytest.fixture(autouse=True)
def _english_window():
    """Every test starts and ends with the English texts, whatever a test before switched to."""
    from fogtranslate import i18n
    i18n.set_language("en")
    yield
    i18n.set_language("en")
