"""0.16, taken over from Fog Scout: a locked or broken settings file, one running copy, looks again without a network,
the download's percent, narrow windows, and the setup's look for files in use."""
import builtins
import os
import re
import subprocess
import sys

import pytest

from fogtranslate import claude, config, relupdate, secret, single, updateflow, wizard
from fogtranslate.app import MainWindow
from fogtranslate.config import Settings
from fogtranslate.translate import TranslateError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, monkeypatch):
    monkeypatch.setattr(MainWindow, "_self_updating", lambda self: True)
    w = MainWindow(Settings())
    w.show()
    yield w
    w.close()


def _lock(monkeypatch, times):
    """settings.json is held by another program for the next ``times`` tries."""
    left, waits = [times], []

    def opened(path, *a, **k):
        if str(path).endswith("settings.json") and left[0] > 0:
            left[0] -= 1
            raise PermissionError(13, "in use")
        return builtins.open(path, *a, **k)
    monkeypatch.setattr(config, "open", opened, raising=False)
    monkeypatch.setattr(config.time, "sleep", waits.append)
    return waits


def _stored(tmp_path):
    s = Settings(str(tmp_path))
    s["target"], s["claude_key"] = "it", "dpapi:abc"
    assert s.save() is True
    return (tmp_path / "settings.json").read_bytes()


def test_a_file_locked_for_a_moment_is_read_after_all(tmp_path, monkeypatch):
    _stored(tmp_path)
    waits = _lock(monkeypatch, 2)
    s = Settings(str(tmp_path))
    assert s["target"] == "it" and not s.locked and len(waits) == 2


def test_a_file_that_stays_locked_is_never_written_over(tmp_path, monkeypatch):
    before = _stored(tmp_path)
    _lock(monkeypatch, 99)
    s = Settings(str(tmp_path))
    assert s.locked and s["target"] == "de" and not wizard.wanted(s)
    s["target"] = "ru"
    assert s.save() is False
    assert (tmp_path / "settings.json").read_bytes() == before
    assert not (tmp_path / "settings.json.broken").exists()


@pytest.mark.parametrize("text", ["{cut off", "[1, 2]"])
def test_a_broken_file_is_kept_before_the_defaults_replace_it(tmp_path, text):
    (tmp_path / "settings.json").write_text(text, encoding="utf-8")
    s = Settings(str(tmp_path))
    assert s["target"] == "de" and s.save() is True
    assert (tmp_path / "settings.json.broken").read_text(encoding="utf-8") == text


def test_a_failed_save_is_no_error_and_the_next_one_tries_again(tmp_path, monkeypatch):
    s = Settings(str(tmp_path))
    with monkeypatch.context() as m:
        def busy(*_a):
            raise PermissionError(13, "in use")
        m.setattr(config.os, "replace", busy)
        assert s.save() is False
    assert os.listdir(tmp_path) == [] and s.save() is True


def test_without_an_answer_the_look_is_tried_again_three_times(win, monkeypatch):
    from fogtranslate import updateflow
    waits = []
    monkeypatch.setattr(updateflow.QTimer, "singleShot", lambda ms, *_a: waits.append(ms))
    for _ in range(5):
        win._offer_found(("error", None, "URLError"))
    assert waits == list(updateflow.LOOK_AGAIN_MS)
    win._offer_found(("current", None, "1"))
    assert len(waits) == 3


def test_the_button_shows_the_percent_of_the_download(win, monkeypatch):
    def download(rel, _folder, progress=None):
        for got in (1, 2, 420, 421, 1000):
            progress(got, 1000)
        return "setup.exe"
    monkeypatch.setattr(relupdate, "download", download)
    win._release = relupdate.Release("9.9", "v9.9", "n", "u", 1000, "s")
    win._release_download()
    seen = []
    while not seen or seen[-1][0] != "downloaded":
        seen.append(win.results.get(timeout=10))
    assert [v for k, v in seen if k == "progress"] == [42, 100]
    win._release_progress(42)
    assert win.update_btn.text() == "Downloading … 42 %"
    win._downloading = False


def test_a_second_start_shows_the_window(win, monkeypatch):
    win.hide()
    monkeypatch.setattr(single, "asked", lambda: True)
    win._pump()
    assert win.isVisible()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows event")
def test_only_one_copy_runs_and_the_second_asks_it():
    name = "Local\\FogTranslate.Test.%d" % os.getpid()
    code = "import sys; from fogtranslate import single; sys.exit(0 if single.claim(sys.argv[1]) else 5)"

    def second():
        return subprocess.run([sys.executable, "-c", code, name], cwd=ROOT, timeout=60).returncode
    try:
        assert single.claim(name) and not single.asked()
        assert second() == 5
        assert single.asked() and not single.asked()             # said once
    finally:
        single.release()
    assert second() == 0                                         # this copy is ending: the next is a first one


def test_the_pages_can_be_scrolled_sideways_in_a_narrow_window(win, app):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QScrollArea
    areas = win.tabs.findChildren(QScrollArea)
    assert areas and all(a.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded for a in areas)


def test_claude_says_itself_that_the_form_was_missed():
    import numpy as np
    t = claude.Translator("k", post=lambda *a: (200, {"stop_reason": "schema_enforcement_failed", "content": [
        {"type": "text", "text": '{"lines": []}'}]}, {}))
    with pytest.raises(TranslateError) as e:
        t.request(np.zeros((20, 20, 3), np.uint8))
    assert e.value.kind == "answer"


def test_the_setup_looks_for_files_in_use_before_it_copies():
    with open(os.path.join(ROOT, "installer", "fogtranslate.iss"), "rb") as fh:
        raw = fh.read()
    assert raw.startswith(b"\xef\xbb\xbf")                       # the messages are not ASCII
    iss = raw.decode("utf-8-sig").replace("\r\n", "\n")
    assert set(re.findall(r"^(\w\w)\.FileInUse=.*%1", iss, re.M)) == {"en", "de", "it", "ru", "zh", "ja", "ko"}
    body = iss[iss.index("function PrepareToInstall"):iss.index("function IsUpdate")]
    assert "CustomMessage('FileInUse')" in body and "FirstInUse(ExpandConstant('{app}\\_internal'))" in body

@pytest.mark.parametrize("locked", [True, False])
def test_with_locked_settings_no_look_is_planned_after_the_start(win, monkeypatch, locked):
    """Locked = the defaults apply ("ask"), not what the user saved – perhaps "off": no look by itself then."""
    planned = []
    monkeypatch.setattr(updateflow.QTimer, "singleShot", lambda ms, fn: planned.append(fn))
    win.settings.locked = locked
    assert win.settings["update_mode"] == "ask"
    win.look_after_start()
    assert planned == ([] if locked else [win._quiet_check])


def _key_page(s, service="gemini"):
    wiz = wizard.SetupWizard(s)
    wiz.radios[service].setChecked(True)
    wiz.next()
    wiz.accept.setChecked(True)
    return wiz


@pytest.mark.parametrize("stored", [True, False])
def test_the_assistant_says_saved_only_when_the_key_was_saved(app, monkeypatch, stored):
    monkeypatch.setattr(secret, "CIPHER", lambda data, enc: bytes(b ^ 0x5A for b in data))
    s = Settings()
    s.locked = not stored                             # a locked file: the key is kept for this session only
    wiz = _key_page(s)
    wiz.key.setText("AIza-test-key")
    wiz.next()
    shown = "saved" if stored else "for this session only"
    assert wiz.pages.currentIndex() == 2 and wiz.key.placeholderText() == shown
    wiz.back()                                        # paging back shows the same
    assert wiz.key.placeholderText() == shown
    assert ("already saved" in wiz.key_help.text()) == stored
    wiz.back()
    wiz.radios["claude"].setChecked(True)             # another service has no key
    wiz.next()
    assert wiz.key.placeholderText() == "Paste your API key" and "already saved" not in wiz.key_help.text()
    wiz.back()
    wiz.radios["gemini"].setChecked(True)
    wiz.next()
    assert wiz.key.placeholderText() == shown
    wiz.close()


@pytest.mark.parametrize("how", ["file", "locked", "full disk", "no DPAPI"])
def test_the_window_says_saved_only_for_a_key_that_is_in_the_file(app, monkeypatch, how):
    """FTR-0001: after another service was chosen it said "saved" also for a key kept for this session only."""
    monkeypatch.setattr(secret, "CIPHER", None if how == "no DPAPI" else lambda data, enc: bytes(b ^ 0x5A for b in data))
    s = Settings()
    s["service"] = "gemini"
    s.locked = how == "locked"
    win = MainWindow(s)

    def full():
        raise OSError(28, "full")
    if how == "full disk":
        monkeypatch.setattr(s, "_write", full)
    shown = "saved" if how == "file" else "for this session only"

    def words():
        return win.key.placeholderText(), win.service.rows[win.service.findData("gemini")].state.text()
    win.key.setText("made-up-key")
    win._save_key()
    assert words() == (shown, shown)
    win.service.setCurrentIndex(win.service.findData("claude"))
    assert win.key.placeholderText() == "Paste API key" and words()[1] == shown
    win.service.setCurrentIndex(win.service.findData("gemini"))
    assert words() == (shown, shown) and not win.key_delete.isHidden()
    win.rebuild()                                     # another language or look
    assert words() == (shown, shown)
    wiz = _key_page(s)                                # the assistant, opened later
    assert wiz.key.placeholderText() == shown and ("already saved" in wiz.key_help.text()) == (how == "file")
    wiz.close()
    assert s.api_key("gemini") == "made-up-key" and (how == "file") == Settings().has_stored_key("gemini")
    if how == "full disk":                            # room again: the next save takes the key along
        monkeypatch.undo()
        assert s.save()
        win._service_ui()
        assert words() == ("saved", "saved")
    win.close()


def test_a_key_from_the_file_is_shown_as_saved(app, tmp_path):
    _stored(tmp_path)
    win = MainWindow(Settings(str(tmp_path)))
    assert win.key.placeholderText() == win.service.rows[0].state.text() == "saved"
    win.close()
