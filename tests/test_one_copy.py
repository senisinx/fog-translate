"""FTR-0024: one copy at a time writes the settings, whatever Windows session it runs in. Another session is a process whose
event has another name here: the names of Windows' events hold for one session only."""
import json
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from fogtranslate import single
from fogtranslate.config import Settings, data_dir

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COPY = ("import sys; from fogtranslate import single; ok = single.claim(sys.argv[1]); print('yes' if ok else 'no', flush=True)\n"
        "if ok and sys.argv[2:]: sys.stdin.read(); single.release()")


@pytest.fixture(autouse=True)
def _none_left():
    yield
    single.release()


@pytest.fixture
def copy():
    """Starts another copy on the same settings that stays until its input ends; → (process, what it said)."""
    made = []

    def start(stays=True, name="Local\\FogTranslate.Test.other.%d" % os.getpid()):
        p = subprocess.Popen([sys.executable, "-c", COPY, name] + ["stay"] * stays, cwd=ROOT, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
        made.append(p)
        return p, p.stdout.readline().strip()
    yield start
    for p in made:
        p.kill()
        p.wait(20)
        p.stdin.close()
        p.stdout.close()


def test_a_copy_in_another_session_keeps_this_one_out(copy):
    p, said = copy()
    assert said == "yes"
    assert not single.claim() and not single.claim(show=False, sure=True)
    p.communicate(timeout=20)                                   # it ends
    assert single.claim(show=False, sure=True)
    assert copy(stays=False)[1] == "no"


def test_what_is_left_of_a_crash_keeps_nobody_out(copy):
    p, said = copy()
    assert said == "yes" and not single.claim(show=False, sure=True)
    p.kill()
    p.stdout.read()                                             # until the copy itself is gone, not only its starter
    end = time.monotonic() + 20
    while not single.claim(show=False, sure=True):
        assert time.monotonic() < end
        time.sleep(0.05)                                        # Windows takes the lock of a dead program back a little later
    assert single.LOCK_FILE in os.listdir(data_dir())


def test_the_next_copy_can_start_after_an_update(copy):
    """As ``updateflow`` does it: this copy lets go and starts the next one, or goes on when there is none."""
    assert single.claim()
    single.release()
    p, said = copy()
    assert said == "yes" and not single.claim()
    p.communicate(timeout=20)
    assert single.claim() and copy(stays=False)[1] == "no"


def test_when_nobody_can_tell_the_program_starts_and_the_command_does_not(monkeypatch):
    def denied(*a, **k):
        raise PermissionError(13, "x")
    monkeypatch.setattr(single.os, "open", denied)
    assert not single.claim(show=False, sure=True)
    assert single.claim()                                       # nothing was kept by the try before


def test_a_start_right_after_another_copy_waits_for_its_lock(copy):
    p, said = copy()
    threading.Timer(0.8, p.stdin.close).start()                 # it ends in a moment
    assert said == "yes" and single.claim()


def test_the_wait_has_an_end(copy):
    copy()
    began = time.monotonic()
    assert not single.claim()
    assert time.monotonic() - began < 6


def test_the_lock_ends_with_release_and_not_only_with_the_file(copy):
    assert single.claim()
    again = os.dup(single._lock)                                # somebody still has the file open
    single.release()
    try:
        assert copy(stays=False)[1] == "yes"
    finally:
        os.close(again)


# ------------------------------------------------------------- who has let go writes no more
def test_after_letting_go_nothing_is_written_until_the_lock_is_back(copy):
    assert single.claim()
    s = Settings()
    s["target"] = "fr"
    assert s.save()
    single.release()
    s["target"] = "it"
    assert not s.save() and Settings()["target"] == "fr"
    p, said = copy()
    assert said == "yes" and not single.claim() and not s.save()
    p.communicate(timeout=20)
    assert single.claim() and s.save() and Settings()["target"] == "it"


@pytest.mark.parametrize("started", [True, False], ids=["the next copy", "somebody else's copy"])
def test_the_window_closes_after_an_update_without_writing_again(monkeypatch, started):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication
    from fogtranslate import update
    from fogtranslate.app import MainWindow
    app = QApplication.instance() or QApplication([])
    assert single.claim()
    win = MainWindow(Settings())
    win.pump_timer.stop()

    def restart():                                              # the next copy is there and has counted a request
        with open(win.settings.path, encoding="utf-8") as fh:
            data = json.load(fh)
        data["requests"] = {"2026-12-28": 7}
        with open(win.settings.path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        return started
    monkeypatch.setattr(update, "apply", lambda *a: SimpleNamespace(state="done", reason="", detail=""))
    monkeypatch.setattr(update, "restart", restart)
    if not started:
        monkeypatch.setattr(single, "_lock_settings", lambda: False)
    win._update = SimpleNamespace(commit="x")
    win._update_apply()
    win.close()
    assert Settings().requests_today("2026-12-28") == 7 and app is not None


def test_a_folder_of_other_settings_is_another_copy(copy, monkeypatch, tmp_path):
    assert single.claim()
    monkeypatch.setenv("FOGTRANSLATE_DATA_DIR", str(tmp_path / "elsewhere"))
    assert copy(stays=False)[1] == "yes"
