"""0.15: the installed .exe looks for an update after the start – pop-up (default), by itself, or not at all."""
import pytest

from fogtranslate import relupdate, updateflow, window
from fogtranslate.app import MainWindow
from fogtranslate.config import Settings

from test_extras import _wait


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _rel(version="9.9"):
    return relupdate.Release(version, "v" + version, "FogTranslate-Setup-%s.exe" % version, "u", 10, "s", sha256="a" * 64)


@pytest.fixture
def win(app, monkeypatch):
    """An installed program with an open window; downloads and installations are only noted."""
    monkeypatch.setattr(MainWindow, "_self_updating", lambda self: True)
    w = MainWindow(Settings())
    w.loads, w.installs, w.game_runs = [], [], False
    monkeypatch.setattr(window, "find_game", lambda: object() if w.game_runs else None)

    def load():
        w.loads.append(w._release.version)
        w._downloading = True
    monkeypatch.setattr(w, "_release_download", load)
    monkeypatch.setattr(w, "_release_install", lambda: w.installs.append(w._setup_file))
    w.show()
    yield w
    if w._offer_box is not None:
        w._offer_box.reject()
    w.close()


def _found(w, version="9.9"):
    w._release = None
    w._offer_found(("available", _rel(version), version))


def _ready(w):
    w._release_downloaded(("setup.exe", "a" * 64))


def _click(w, text):
    next(b for b in w._offer_box.buttons() if b.text() == text).click()


def test_the_pop_up_is_the_default_and_one_click_installs(win):
    assert win.settings["update_mode"] == "ask"
    _found(win)
    assert "9.9" in win._offer_box.text() and win.loads == []
    _click(win, "Install")
    assert win.loads == ["9.9"] and win.installs == []
    _ready(win)
    assert win.installs == [("setup.exe", "a" * 64)] and win._offer_box is None


def test_later_asks_no_more_in_this_run_but_the_button_stays(win):
    _found(win)
    _click(win, "Later")
    win._offer_due()
    assert win._offer_box is None and win.loads == [] and win.update_btn.text() == "Download update"
    win.update_clicked()
    _ready(win)
    assert win.loads == ["9.9"] and win.installs == [] and win.update_btn.text() == "Install and restart"


def test_automatic_needs_no_click_but_tries_a_version_only_once(win):
    win.settings["update_mode"] = "auto"
    _found(win)
    assert win.loads == ["9.9"] and win._offer_box is None
    _ready(win)
    assert len(win.installs) == 1 and Settings()["update_tried"] == "9.9"       # on disk before the setup starts
    win._setup_file = None
    _found(win)                                       # the setup failed and started the old version again
    assert win.loads == ["9.9"] and "did not finish" in win._offer_box.text()
    _click(win, "Later")
    _found(win, "9.10")
    assert win.loads == ["9.9", "9.10"]


def test_automatic_asks_when_the_try_cannot_be_noted_on_disk(win, monkeypatch):
    win.settings["update_mode"] = "auto"
    _found(win)

    def full():
        raise OSError("disk full")
    monkeypatch.setattr(win.settings, "_write", full)
    _ready(win)
    assert win.installs == [] and win._offer_box is not None


@pytest.mark.parametrize("mode", ["ask", "auto"])
def test_nothing_happens_while_dbd_runs_and_it_follows_after_two_quiet_looks(win, mode):
    win.settings["update_mode"] = mode
    win.game_runs = True
    _found(win)
    win._offer_due()
    assert win._offer_box is None and win.loads == [] and win._offer_timer.isActive()
    win.game_runs = False
    win._offer_due()
    assert win._offer_box is None and win.loads == []            # DBD may only be starting again
    win._offer_due()
    assert (win._offer_box is not None, win.loads) == ((True, []) if mode == "ask" else (False, ["9.9"]))


def test_dbd_started_during_the_download_holds_the_installation(win):
    win.settings["update_mode"] = "auto"
    _found(win)
    win.game_runs = True
    _ready(win)
    assert win.installs == []
    win.game_runs = False
    win._offer_due()
    win._offer_due()
    assert len(win.installs) == 1


def test_switched_off_while_it_loads_the_pop_up_asks_and_nothing_is_loaded_twice(win):
    win.settings["update_mode"] = "auto"
    _found(win)
    win.settings["update_mode"] = "ask"
    _ready(win)
    assert win.installs == []
    _click(win, "Install")
    assert win.loads == ["9.9"] and len(win.installs) == 1


def test_a_failed_download_ends_the_offer(win):
    win.settings["update_mode"] = "auto"
    _found(win)
    win._release_downloaded(None)
    assert win.installs == [] and win._agreed == "" and win.update_btn.text() == "Download update"
    win._offer_due()
    assert win.loads == ["9.9"]


def test_in_the_tray_only_one_note_until_the_window_opens(win):
    from types import SimpleNamespace
    notes = []
    win.tray = SimpleNamespace(showMessage=lambda *a: notes.append(a), hide=lambda: None, setToolTip=lambda *a: None)
    win._tray_texts = lambda: None
    win.hide()
    _found(win)
    win._offer_due()
    assert len(notes) == 1 and win._offer_box is None
    win.show()
    win._offer_due()
    assert win._offer_box is not None
    win.tray = None


def test_the_look_is_silent_and_off_means_off(win, monkeypatch):
    asked, again = [], []
    monkeypatch.setattr(relupdate, "check", lambda v: asked.append(v) or ("error", None, "URLError"))
    # noted, not started: a minute later the real timer looked again in the middle of another test
    monkeypatch.setattr(updateflow.QTimer, "singleShot", lambda ms, *_a: again.append(ms))
    before = win.status.text()
    win.settings["update_mode"] = "off"
    win._quiet_check()
    win.settings["update_mode"] = "ask"
    win._quiet_check()
    _wait(win, lambda: bool(asked) and win.results.empty())
    assert len(asked) == 1 and win.status.text() == before and win._offer_box is None
    assert again == [updateflow.LOOK_AGAIN_MS[0]]


def test_the_choice_is_saved_and_shown_only_in_the_installed_program(win, app, monkeypatch):
    assert not win.update_field.isHidden()
    win.update_mode.setCurrentIndex(win.update_mode.findData("off"))
    win.update_mode.activated.emit(win.update_mode.currentIndex())
    assert Settings()["update_mode"] == "off"
    monkeypatch.setattr(MainWindow, "_self_updating", lambda self: False)
    other = MainWindow(Settings())
    assert other.update_field.isHidden()
    other.close()
