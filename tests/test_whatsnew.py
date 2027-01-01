"""1.1: what is new, shown after an update until it is closed (whatsnew.py, HISTORY*.md) and put into the notes of a release."""
import json
import os
import re
import subprocess
import sys
from html import escape
from types import SimpleNamespace

import pytest

from fogtranslate import __version__, i18n, whatsnew, window
from fogtranslate.app import MainWindow
from fogtranslate.config import DEFAULTS, Settings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROWS = [(v, "t" + v, "s" + v) for v in ("1.10", "1.2.1", "1.2", "1.1", "0.16")]


# ---------------------------------------------------------------- the files
def test_the_newest_line_is_this_version_in_every_language():
    english = [v for v, _t, _s in whatsnew.read("en")]
    assert english[0] == __version__
    assert english == sorted(set(english), key=whatsnew.number, reverse=True)      # the newest first, none twice
    for code in i18n.LANGS:
        rows = whatsnew.read(code)
        assert [r[0] for r in rows] == english, code
        assert not [r for r in rows if len(r[2]) > 330 or re.search(r"[<>@`]|\*\*|https?:", r[1] + r[2])], code
        with open(os.path.join(ROOT, whatsnew.file_name(code)), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        assert len([x for x in lines if x.startswith("-")]) == len(rows), code     # no line of another form is left out
        links = re.findall(r"\((HISTORY\S*\.md)\)", lines[2])
        assert links == [whatsnew.file_name(c) for c in i18n.LANGS if c != code]
    assert len({whatsnew.read(code)[0][2] for code in i18n.LANGS}) == len(i18n.LANGS)       # translated, not copied


def test_what_is_new_is_all_after_the_version_used_before():
    def since(seen, now="1.10"):
        return [r[0] for r in whatsnew.since(ROWS, seen, now)]
    assert since("1.1") == ["1.10", "1.2.1", "1.2"]                # by number: 1.10 is newer than 1.2
    assert since("1.0") == ["1.10", "1.2.1", "1.2", "1.1"]         # a version the list does not name
    assert since("1.10") == since("2.0") == []                     # the same, and back to an older one
    assert since("1.1", now="1.2") == ["1.2"]
    assert since("") == since("x") == since("1.") == []


def test_a_missing_or_damaged_file_says_nothing(tmp_path):
    assert whatsnew.load("en", "0.9", "9", str(tmp_path)) == []
    (tmp_path / "HISTORY.md").write_bytes(b"- **A 1.0** \x96 \xff\xfe")
    assert whatsnew.load("en", "0.9", "9", str(tmp_path)) == []
    (tmp_path / "HISTORY.de.md").write_text("- **A 1.0\n- **1.0** – x\n- **B 1.0** –\n\n- **C 1.0** – ja\n", encoding="utf-8")
    assert whatsnew.load("de", "0.9", "9", str(tmp_path)) == [("1.0", "C", "ja")]


def test_the_packaged_program_brings_the_files_and_checks_them(tmp_path):
    with open(os.path.join(ROOT, "installer", "fogtranslate.spec"), encoding="utf-8") as fh:
        assert 'name.startswith("HISTORY")' in fh.read()
    out = tmp_path / "result.json"
    r = subprocess.run([sys.executable, "-m", "fogtranslate", "--selftest", str(out)], cwd=ROOT, timeout=120)
    checks = json.loads(out.read_text(encoding="utf-8"))["checks"]
    assert r.returncode == 0 and checks["history"] == {"ok": True, "info": len(i18n.LANGS)}


# ---------------------------------------------------------------- the version used before
def _saved(**values):
    """settings.json as an earlier start left it."""
    s = Settings()
    os.makedirs(s.folder, exist_ok=True)
    with open(s.path, "w", encoding="utf-8") as fh:
        json.dump(values, fh)
    return Settings()


def test_the_settings_know_the_version_used_before():
    assert Settings()["seen_version"] == __version__               # a new installation
    assert _saved(target="de")["seen_version"] == "0.16"           # last used before 1.0 …
    assert _saved(chat_field=None)["seen_version"] == "1.0"        # … and before 1.1
    assert _saved(seen_version="1.1")["seen_version"] == "1.1"
    assert _saved(seen_version=7)["seen_version"] == __version__
    with open(Settings().path, "w", encoding="utf-8") as fh:
        fh.write("{ broken")
    assert Settings()["seen_version"] == __version__


# ---------------------------------------------------------------- the window
@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def start(app):
    """``start()`` opens the window as after a start of the program."""
    opened = []

    def go(before=None, show=True):
        w = MainWindow(Settings() if before is None else _saved(seen_version=before, setup_done=True))
        opened.append(w)
        if show:
            w.show()
        w.news_after_start()
        w._pump()
        return w
    yield go
    for w in opened:
        w.wizard = None
        w.close()


def test_after_an_update_the_news_come_at_every_start_until_they_are_closed(start):
    w = start("1.0")
    assert w.news.isVisible() and w.news_title.text() == "New since 1.0"
    told = whatsnew.read("en")
    old = [version for version, _title, _sentence in told].index("1.0")
    for _version, title, sentence in told[:old]:
        assert escape(title) in w.news_text.text() and escape(sentence) in w.news_text.text()
    assert old and told[old][1] not in w.news_text.text()          # 1.0 itself is not new
    w.settings.save()
    w.close()                                                      # the program ended without "Close"
    w = start()
    assert w.news.isVisible() and w.news_title.text() == "New since 1.0" and Settings()["seen_version"] == "1.0"
    w.news_btn.click()
    w._pump()
    w.rebuild()
    assert w.news.isHidden()
    w.close()
    assert Settings()["seen_version"] == __version__
    assert start().news.isHidden()                                 # the next start


def test_a_new_installation_and_the_same_version_show_nothing(start):
    assert start().news.isHidden()
    assert start(__version__).news.isHidden()


def test_locked_settings_show_nothing_and_are_left_alone(start, monkeypatch):
    before = _saved(seen_version="1.0")
    monkeypatch.setattr("fogtranslate.config.LOCK_WAITS", ())
    monkeypatch.setattr("fogtranslate.config.open", lambda *_a, **_k: (_ for _ in ()).throw(PermissionError()), raising=False)
    w = start()
    assert w.settings.locked and w.news.isHidden()
    monkeypatch.undo()
    with open(before.path, encoding="utf-8") as fh:
        assert json.load(fh) == {"seen_version": "1.0"}            # shown at the next start that can read it


def test_a_damaged_file_shows_nothing_and_stops_nothing(start, monkeypatch, tmp_path):
    (tmp_path / "HISTORY.md").write_bytes(b"\xff")
    real = whatsnew.load
    monkeypatch.setattr(whatsnew, "load", lambda *a: real(*a, str(tmp_path)))
    w = start("1.0")
    assert w.news.isHidden() and Settings()["seen_version"] == __version__


def test_a_file_in_use_shows_nothing_now_but_at_a_later_start(start, monkeypatch):
    def locked(*_a):
        raise PermissionError(13, "in use")
    with monkeypatch.context() as m:
        m.setattr(whatsnew, "read", locked)
        assert start("1.0").news.isHidden() and Settings()["seen_version"] == "1.0"
    assert start().news.isVisible()


def test_back_to_an_older_version_shows_nothing_and_takes_it_over(start):
    assert start("99.0").news.isHidden() and Settings()["seen_version"] == __version__


@pytest.mark.parametrize("busy", ["game", "marking", "assistant", "tray", "minimised"])
def test_the_news_wait_for_a_quiet_moment_and_the_open_window(start, monkeypatch, busy):
    game = [busy == "game"]
    monkeypatch.setattr(window, "find_game", lambda: object() if game[0] else None)
    w = start("0.16", show=False)
    if busy != "tray":
        w.showMinimized() if busy == "minimised" else w.show()
    w.picker = object() if busy == "marking" else None
    w.wizard = object() if busy == "assistant" else None
    w._news_due()
    assert w.news.isHidden() and w._news_timer.isActive() and Settings()["seen_version"] == "0.16"
    game[0], w.picker, w.wizard = False, None, None
    w.showNormal()
    w._news_due()
    assert w.news.isVisible()


def test_open_news_make_way_for_marking_and_the_assistant(start):
    w = start("1.0")
    for name in ("picker", "wizard"):
        setattr(w, name, SimpleNamespace())
        w._pump()
        assert w.news.isHidden()
        setattr(w, name, None)
        w._pump()
        assert w.news.isVisible()


def test_the_news_come_in_the_language_of_the_window(start):
    w = start("1.0")
    for code in i18n.LANGS:
        w.language.setCurrentIndex(w.language.findData(code))
        w._language_changed()
        assert w.news.isVisible() and whatsnew.read(code)[0][1] in w.news_text.text(), code
        assert w.news_title.text() == i18n.table(code).get("New since %s", "New since %s") % "1.0"


def test_the_start_of_the_program_shows_them(app, monkeypatch):
    from fogtranslate import app as program, hotkey, relupdate, single
    _saved(chat_field=None, setup_done=True)
    monkeypatch.setattr(single, "claim", lambda: True)             # a copy running on this PC is left alone
    monkeypatch.setattr(relupdate, "claim_mutex", lambda: None)
    monkeypatch.setattr(hotkey.Hotkey, "start", lambda _self, _app: False)
    monkeypatch.setattr(MainWindow, "setup_tray", lambda _self, _app: False)
    monkeypatch.setattr(type(app), "exec", lambda *_a: 0)
    seen = []
    monkeypatch.setattr(MainWindow, "look_after_start", lambda self: seen.append(self))      # the last thing before the event loop
    assert program.run([]) == 0
    assert seen[0].news.isVisible() and seen[0].news_title.text() == i18n.tr("New since %s") % "1.0"
    seen[0].close()


def test_the_card_is_never_a_window_of_its_own(start):
    w = start("1.0")
    assert w._news_card().isHidden()                               # built again while the news are open


def test_a_text_of_the_file_is_never_markup(start, monkeypatch):
    monkeypatch.setattr(whatsnew, "load", lambda *_a: [("1.1", "<img src=x>", "a & <b>b</b>")])
    assert "&lt;img src=x&gt;" in start("1.0").news_text.text()


def test_many_news_scroll_and_leave_the_page_its_room(start, monkeypatch):
    monkeypatch.setattr(whatsnew, "load", lambda *_a: [("1.%d" % n, "Title", "word " * 60) for n in range(20)])
    w = start("0.1")
    w.resize(1, 1)                                                 # as small as it goes
    w._pump()
    w.layout().activate()
    assert w.height() < 520 and w.tabs.height() >= 150, (w.height(), w.tabs.height())


# ---------------------------------------------------------------- the notes of a release
def test_the_notes_say_in_english_and_german_what_is_new_since_the_last_release(tmp_path):
    from tools import release_notes
    for name, word in (("HISTORY.md", "new"), ("HISTORY.de.md", "neu")):
        (tmp_path / name).write_text("".join("- **%s %s** – %s $(x) `y`\n" % (t, v, word) for v, t, _s in ROWS), encoding="utf-8")
    text = release_notes.notes("1.2", "0.16", str(tmp_path))
    assert text == ("## What is new\n\n- **t1.2 1.2** – new $(x) `y`\n- **t1.1 1.1** – new $(x) `y`\n\n"
                    "## Neu\n\n- **t1.2 1.2** – neu $(x) `y`\n- **t1.1 1.1** – neu $(x) `y`\n\n")
    assert release_notes.notes("1.2", "", str(tmp_path)).count("- **") == 2        # no release before: this version alone
    assert release_notes.notes("3.0", "2.0", str(tmp_path)) == ""
    os.remove(tmp_path / "HISTORY.de.md")
    with pytest.raises(OSError):                                                   # the job stops
        release_notes.notes("1.2", "0.16", str(tmp_path))
    r = subprocess.run([sys.executable, "tools/release_notes.py", __version__, "1.0"], cwd=ROOT, capture_output=True, timeout=60)
    assert r.returncode == 0 and r.stdout.decode("utf-8") == release_notes.notes(__version__, "1.0")
    assert DEFAULTS["seen_version"] == __version__
