"""FTR-0012: what the window says after an update, and what start.bat and deps.py do with a folder of two versions or with
two starts at once. The real start.bat runs in a temp folder, with a program and a pip of its own: neither Fog Translate
nor anything from the network is ever started."""
import os
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

import test_update_git
from fogtranslate import i18n, updateflow
from fogtranslate import update as up
from fogtranslate.app import MainWindow
from fogtranslate.config import Settings
from test_update_broken import cut_off, put_new
from test_update_git import git, head, write

folder, _own_git_world = test_update_git.folder, test_update_git.own_git_world
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
windows = pytest.mark.skipif(sys.platform != "win32", reason="start.bat")
NOTE = "fogtranslate-update.json"
RESTART = up.restart                                  # the real one: the window of these tests only notes it


# ------------------------------------------------------------------ the window
@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, monkeypatch):
    """A git installation with a found update; what restarts or ends the program is only noted."""
    w = MainWindow(Settings())
    w.done = []
    monkeypatch.setattr(up, "restart", lambda *a: w.done.append("restart") or True)
    monkeypatch.setattr(updateflow.QApplication, "quit", lambda *a: w.done.append("quit"))
    monkeypatch.setattr(updateflow.single, "release", lambda: w.done.append("release"))
    monkeypatch.setattr(w, "close", lambda: w.done.append("close"))
    w.show()
    w._update_checked(up.Check("behind", 1, commit="c" * 40))
    yield w
    box = getattr(w, "_broken_box", None)
    if box is not None:
        box.reject()
    MainWindow.close(w)


def _answer(monkeypatch, state, reason=""):
    asked = []
    monkeypatch.setattr(up, "apply", lambda root, commit: asked.append((root, commit)) or up.Applied(state, reason, "a%sb"))
    return asked


def test_the_window_installs_the_commit_it_found_and_starts_again(win, monkeypatch):
    asked = _answer(monkeypatch, "done")
    win.update_clicked()
    assert asked == [(up.ROOT, "c" * 40)] and win.done == ["release", "restart", "close", "quit"]


@pytest.mark.parametrize("reason", ["", "error", "git", "running"])
def test_a_broken_update_starts_nothing_and_says_what_to_do(win, monkeypatch, reason):
    _answer(monkeypatch, "broken", reason)
    monkeypatch.setattr(up, "other_git", lambda *a: "refs/heads/main.lock" if reason == "git" else "")
    win.update_clicked()
    assert win.done == [] and "git stash" in win._broken_box.text()
    assert (".git\\refs\\heads\\main.lock" in win._broken_box.text()) == (reason == "git")
    assert ("Another git program" in win._broken_box.text()) == (reason == "git")
    assert win.update_btn.text() == "Check for updates"                       # the next click looks again


def test_half_an_update_is_not_told_as_changed_files(win):
    win._update_checked(up.Check("broken"))
    assert win.done == [] and "git stash" in win._broken_box.text() and "were changed" not in win.status.text()


@pytest.mark.parametrize("reason, says", [("branch", "main"), ("dirty", "were changed"), ("ahead", "own commits"),
                                          ("moved", "check for updates again"), ("busy", "right now"),
                                          ("git", ".git\\a%sb"), ("in the way", "a%sb"), ("error", "Update failed")])
def test_an_update_that_was_not_installed_says_why(win, monkeypatch, reason, says):
    _answer(monkeypatch, "kept", reason)
    win.update_clicked()
    assert win.done == [] and says in win.status.text() and getattr(win, "_broken_box", None) is None
    assert win.update_btn.text() == "Check for updates"


@pytest.mark.parametrize("code", i18n.LANGS)
def test_the_message_says_how_to_get_rid_of_a_lock_that_was_left_behind(code):
    """„git stash“ does not work before: first no git runs any more, only then the file may go."""
    i18n.set_language(code)
    text = i18n.tr(MainWindow.UPDATE_BROKEN)
    assert "git stash -u" in text and text.index("index.lock") < text.index(".git\\index.lock")
    assert ("restart the PC" in text) == (code == "en")


RESTART_PC = {"en": "restart the PC", "de": "Starte den PC neu", "it": "riavvia il PC", "ru": "перезагрузите компьютер", "zh": "重新启动电脑",
              "ja": "PC を再起動", "ko": "PC를 다시 시작"}


@pytest.mark.parametrize("name", ["index.lock", "HEAD.lock", "refs/remotes/origin/main.lock"])
@pytest.mark.parametrize("click", ["check", "install"])
@pytest.mark.parametrize("code", i18n.LANGS)
def test_the_lock_of_another_git_is_not_a_dead_end(win, monkeypatch, code, click, name):
    """It may have been left behind long ago: then there is no program to close (review 2: 15), only the file to delete."""
    i18n.set_language(code)
    if click == "check":
        win._update_checked(up.Check("git", detail=name))
    else:
        monkeypatch.setattr(up, "apply", lambda *a: up.Applied("kept", "git", name))
        win.update_clicked()
    text = win.status.text()
    assert text.index(RESTART_PC[code]) < text.index(".git\\" + name.replace("/", "\\"))
    assert text.count(".lock") == 1
    left = win._test_until - time.time()
    assert 50 < left <= 60                                                  # so long to read


COPY = {"en": "copy your own files", "de": "Kopiere zuerst deine eigenen Dateien", "it": "copia i tuoi file", "ru": "скопируйте свои файлы", "zh": "复制自己的文件",
        "ja": "自分のファイルを別の場所にコピー", "ko": "자신의 파일을 다른 곳에 복사"}
DO_NOT = {"en": "Do not use", "de": "Benutze nicht", "it": "Non usare", "ru": "Не используйте", "zh": "不要使用", "ja": "使わないでください",
          "ko": "사용하지 마세요"}


@pytest.mark.parametrize("code", i18n.LANGS)
def test_the_message_has_own_files_copied_before_they_are_put_aside(code):
    """„git stash pop“ brings half-written files of the update back too (review 2: 16)."""
    i18n.set_language(code)
    second = i18n.tr(MainWindow.UPDATE_BROKEN).split("\n2. ")[1].split("\n3. ")[0]
    assert second.index("git status") < second.index(COPY[code]) < second.index("git stash -u") < second.index("git stash pop")
    assert DO_NOT[code] in second[second.index("git stash -u"):] and second.count("git stash pop") == 1


CAREFUL = {"en": "as far as possible", "de": "soweit möglich", "it": "per quanto possibile", "ru": "насколько это возможно", "zh": "尽可能",
           "ja": "できる限り", "ko": "가능한 한"}


@pytest.mark.parametrize("code", i18n.LANGS)
def test_the_message_promises_no_more_than_the_readme(code):
    i18n.set_language(code)
    first = i18n.tr(MainWindow.UPDATE_BROKEN).split("\n\n")[0]
    assert CAREFUL[code] in first and "Nothing was changed" not in MainWindow.UPDATE_BROKEN


def test_a_restart_windows_refuses_is_said_and_this_copy_stays_the_running_one(win, monkeypatch):
    def refused(path):
        raise OSError(1155, "no program for it")
    _answer(monkeypatch, "done")
    monkeypatch.setattr(up, "restart", RESTART)
    monkeypatch.setattr(up, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(up.os, "startfile", refused, raising=False)
    monkeypatch.setattr(updateflow.single, "claim", lambda: win.done.append("claim") or True)
    win.update_clicked()
    assert win.done == ["release", "claim"] and "please restart" in win.status.text()


def test_a_restart_windows_refuses_ends_this_copy_when_another_one_is_there_by_now(win, monkeypatch):
    """Else there are two windows (review 2: 14); ``claim`` has asked the other one to show its own."""
    _answer(monkeypatch, "done")
    monkeypatch.setattr(up, "restart", lambda *a: win.done.append("restart") or False)
    monkeypatch.setattr(updateflow.single, "claim", lambda: win.done.append("claim") or False)
    win.update_clicked()
    assert win.done == ["release", "restart", "claim", "close", "quit"]


def test_the_repair_says_where_the_way_out_of_a_lock_left_behind_is(monkeypatch, capsys):
    """What start.bat prints below is about index.lock only (review 2: 15)."""
    monkeypatch.setattr(up, "repair", lambda *a: "broken")
    monkeypatch.setattr(up, "other_git", lambda *a: "refs/heads/main.lock")
    assert up.main(["--repair"]) == 1
    out = capsys.readouterr().out
    assert out.index("If none is running: restart the PC") < out.index("delete .git\\refs\\heads\\main.lock")


def test_the_privacy_page_does_not_say_to_delete_the_files_of_the_update_one_by_one():
    """Without the note start.bat would start a folder of two versions (review 2: 18)."""
    german, english = test_update_git.read("PRIVACY.md").split("\n## Löschen\n")[1].split("\n## ", 1)
    english = english.split("## Deleting\n")[1]
    assert "Lösche sie nicht einzeln" in german and "Von Hand löschst du sie" not in german
    assert "Do not delete them one by one" in english and "Delete them by hand only" not in english


def test_the_look_says_when_another_copy_is_updating(win):
    win._update_checked(up.Check("busy"))
    assert "right now" in win.status.text()


# ------------------------------------------------------------------ deps.py: no two pips in one .venv
PIP = """import os, sys, time
with open("pip.txt", "a") as fh: fh.write("+")
end = time.time() + 60
while os.path.exists("hold") and time.time() < end: time.sleep(0.02)
with open("pip.txt", "a") as fh: fh.write("-")
"""


def _python(folder):
    return folder / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


@pytest.fixture
def place(folder):
    """The folder with a .venv of its own: its pip only notes when it begins and ends, its program that it started."""
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(folder / ".venv")], check=True)
    site = next((folder / ".venv").rglob("site-packages"))
    write(site / "pip" / "__init__.py", "")
    write(site / "pip" / "__main__.py", PIP)
    write(folder / ".git" / "info" / "exclude", "pip.txt\nhold\nstarted.txt\nfogtranslate/__main__.py\n")
    write(folder / "fogtranslate" / "__main__.py",
          "from . import __version__\nopen('started.txt', 'a').write(__version__ + ' ')\n")
    return folder


def _deps(place, stdout=subprocess.PIPE):
    return subprocess.Popen([str(_python(place)), "-m", "fogtranslate.deps"], cwd=place, stdout=stdout,
                            stderr=subprocess.STDOUT, text=True)


def _until(true, p):
    end = time.monotonic() + 60
    while not true():
        assert p.poll() is None and time.monotonic() < end, "ended, or nothing for 60 s"
        time.sleep(0.02)


@needs_git
@pytest.mark.parametrize("kind", ["git", "zip"])
def test_two_starts_at_once_run_one_pip_after_the_other_or_not_at_all(place, kind):
    if kind == "zip":
        (place / ".git").rename(place.parent / "git-away")
    (place / "hold").touch()
    one = _deps(place)
    two, said = None, place.parent / "two.txt"
    try:
        _until((place / "pip.txt").exists, one)
        with open(said, "wb") as fh:
            two = _deps(place, fh)
        _until(lambda: b"Another start is at it" in said.read_bytes(), two)           # it came to the lock, and found it taken
        assert two.poll() is None and (place / "pip.txt").read_text() == "+"          # waits, runs none of its own
        (place / "hold").unlink()
        assert one.wait(60) == 0 and two.wait(60) == 0
        assert (place / "pip.txt").read_text() == "+-"                                # and then needs none any more
    finally:
        for p in (one, two):
            if p is not None:
                p.kill()
                p.communicate(timeout=30)


@needs_git
def test_no_packages_are_installed_for_files_of_two_versions(place):
    write(place / ".git" / NOTE, "{")
    p = _deps(place)
    p.communicate(timeout=60)
    assert p.returncode != 0 and not (place / "pip.txt").exists()


@needs_git
def test_without_a_place_for_the_lock_the_packages_are_installed_as_before(place):
    (place / ".git" / "fogtranslate.lock").mkdir()
    p = _deps(place)
    out = p.communicate(timeout=60)[0]
    assert p.returncode == 0 and (place / "pip.txt").read_text() == "+-", out
    p = _deps(place)
    p.communicate(timeout=60)
    assert p.returncode == 0 and (place / "pip.txt").read_text() == "+-"              # nothing changed: no pip


# ------------------------------------------------------------------ start.bat
def _start(place, *args):
    p = subprocess.run(["cmd", "/d", "/c", ".\\start.bat", *args], cwd=place, stdin=subprocess.DEVNULL, capture_output=True,
                       timeout=100)
    out = p.stdout.decode("cp850", "replace") + p.stderr.decode("cp850", "replace")
    if p.returncode == 0:                                                              # „start“ does not wait
        end = time.time() + 30
        while not (place / "started.txt").exists() and time.time() < end:
            time.sleep(0.05)
    time.sleep(0.3)
    started = (place / "started.txt").read_text() if (place / "started.txt").exists() else ""
    return p.returncode, started, out


@windows
@needs_git
@pytest.mark.parametrize("args", [(), ("Folder (1)",), ("a & b",)])
def test_start_bat_starts_as_before(place, args):
    assert _start(place, *args)[:2] == (0, "1.0 ") and (place / "pip.txt").read_text() == "+-"
    assert not (place / ".git" / NOTE).exists()


@windows
@needs_git
@pytest.mark.parametrize("args", [(), ("Folder (1)",)])
def test_start_bat_takes_a_broken_off_update_back_and_starts_the_old_version_once(place, monkeypatch, args):
    """start.bat itself is one of the files that go back: it must not be read on in, at the old place."""
    new = ("aaa.py", "start.bat", "requirements.txt", "fogtranslate/__init__.py")
    cut_off(place, monkeypatch, lambda: put_new(place, *new))
    before = time.time() - 60          # nobody starts again within the second it went off in; here it could happen, and
    for name in new:                   # Python tells two versions of one length apart (__pycache__) by the second only
        os.utime(place / name, (before, before))
    code, started, out = _start(place, *args)
    assert (code, started) == (0, "1.0 "), out
    assert git(place, "status", "--porcelain").stdout == "" and not (place / ".git" / NOTE).exists()


@windows
@needs_git
def test_start_bat_starts_the_new_version_when_the_update_had_come_through(place, monkeypatch):
    from test_update_broken import as_the_merge
    cut_off(place, monkeypatch, lambda: as_the_merge(place, "merge", "--ff-only", "origin/main"))
    code, started, out = _start(place)
    assert (code, started) == (0, "2.0 "), out
    assert head(place) == head(place.parent / "dev") and git(place, "status", "--porcelain").stdout == ""


@windows
@needs_git
@pytest.mark.parametrize("what", ["an own change", "the updater half written", "the updater of no use"])
def test_start_bat_starts_nothing_from_two_versions(place, monkeypatch, what):
    cut_off(place, monkeypatch, lambda: put_new(place, "aaa.py", "fogtranslate/__init__.py"))
    if what == "an own change":
        write(place / "own.py", "mine = 3\n")
    else:
        write(place / "fogtranslate" / "update.py", "def main(:\n" if what == "the updater half written" else "")
    code, started, out = _start(place)
    assert (code, started) == (4, "") and not (place / "pip.txt").exists(), out
    assert "git stash" in out and "startet nicht" in out and "does not start" in out
    assert out.index("Vorher eigene Dateien anderswohin kopieren") < out.index("git stash -u")
    assert out.index("First copy your own files somewhere else") < out.rindex("git stash -u")
    assert "den PC neu starten, dann .git\\index.lock" in out and "restart the PC, then delete .git\\index.lock" in out
    assert (place / ".git" / NOTE).exists()
    bat = test_update_git.read("start.bat")
    assert bat.index("& pause & exit /b 4") < bat.index("fogtranslate.deps ||")        # the window waits for a key
