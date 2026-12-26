"""The network lock of ``conftest.py`` holds (FTR-0008, TASK-002). Addresses from the ranges for documentation only."""
import os
import shutil
import socket
import subprocess
import sys
import threading

import conftest
import pytest

from fogtranslate import http

HERE = os.path.dirname(os.path.abspath(__file__))


def _taken() -> list[str]:
    tried = conftest.NET_ATTEMPTS[:]
    conftest.NET_ATTEMPTS.clear()                          # meant to be tried: not a failure of this test
    return tried


@pytest.mark.parametrize("host", ["192.0.2.1", "2001:db8::1"])
def test_no_connection_leaves_this_pc(host):
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as s:
        with pytest.raises(OSError):
            s.connect((host, 443))
        with pytest.raises(OSError):
            s.connect_ex((host, 443))
    with socket.socket(family, socket.SOCK_DGRAM) as s, pytest.raises(OSError):
        s.sendto(b"x", (host, 53))
    assert [x.split()[0] for x in _taken()] == ["connect", "connect_ex", "sendto"]


def test_no_name_is_looked_up():
    for ask in (lambda: socket.getaddrinfo("example.invalid", 443), lambda: socket.gethostbyname("example.invalid"),
                lambda: socket.create_connection(("example.invalid", 443), 1)):
        with pytest.raises(OSError):
            ask()
    assert len(_taken()) == 3


def test_the_programs_own_requests_are_stopped_also_in_a_thread(monkeypatch):
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:9")            # not around it through a proxy on this PC
    seen = []

    def work():
        try:
            http.request("GET", "https://example.invalid/", timeout=2)
        except http.NetError as e:
            seen.append(str(e))
    t = threading.Thread(target=work, name="forgotten")
    t.start()
    t.join(10)
    tried = _taken()
    assert seen == ["NoNetwork"] and len(tried) == 1 and "example.invalid" in tried[0] and "forgotten" in tried[0]


def test_this_pc_itself_is_allowed():
    with socket.create_server(("127.0.0.1", 0)) as server:
        with socket.create_connection(("localhost", server.getsockname()[1]), 5):
            pass
    assert _taken() == []


def test_a_try_fails_the_test_even_when_the_error_is_caught(tmp_path):
    shutil.copy(os.path.join(HERE, "conftest.py"), tmp_path)
    (tmp_path / "test_caught.py").write_text(
        "import socket\n\n\ndef test_caught():\n    try:\n        socket.create_connection(('192.0.2.1', 443), 1)\n"
        "    except OSError:\n        pass\n", encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": os.path.dirname(HERE)}
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tmp_path)], cwd=tmp_path,
                         env=env, capture_output=True, text=True, timeout=120)
    assert run.returncode == 1 and "tried to reach the network" in run.stdout, run.stdout + run.stderr
