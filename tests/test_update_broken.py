"""FTR-0012: an update of a git installation that breaks off halfway is taken back – or it is said, and nothing starts from
two versions –, only one runs at a time, and the lock of another git is never taken away (as in Fog Scout, FSC-0024). Real
git repositories in a temp folder; never GitHub, never the program."""
import json
import os
import shutil
import subprocess
import sys
import time

import pytest

import test_update_git
from fogtranslate import update as up
from test_update_git import NEW, git, head, state, write

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
folder, _own_git_world = test_update_git.folder, test_update_git.own_git_world      # its fixtures here too
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows' file locks")
NOTE, LOCK = "fogtranslate-update.json", "index.lock"
HANDED: list = []                                  # what the updater gave the last such merge as its input


def update(folder):
    """The two clicks: (state, reason) of ``apply`` – or of ``check`` when it finds nothing to install."""
    c = up.check(str(folder))
    if c.state != "behind":
        return c.state, ""
    r = up.apply(str(folder), c.commit)
    return r.state, r.reason


def dir_link(target, link):
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(str(target), str(link), target_is_directory=True)


def new_bytes(user, name):
    """``name`` of the new version, written as git writes it into this folder."""
    return subprocess.run(["git", "cat-file", "--filters", f"origin/main:{name}"], cwd=user, check=True,
                          capture_output=True).stdout


def put_new(user, *names):
    git(user, "fetch", "origin")
    for name in names:
        (user / name).parent.mkdir(exist_ok=True)
        (user / name).write_bytes(new_bytes(user, name))


def breaks(monkeypatch, act, ends=None):
    """git's merge does only ``act()`` and fails; ``ends``: an exception – the updater itself ends there."""
    real = up._run

    def broken(root, *args, **kw):
        if args[0] != "merge":
            return real(root, *args, **kw)
        HANDED[:] = [kw.get("stdin")]
        act()
        if ends:
            raise ends
        return 1, "broke off"
    monkeypatch.setattr(up, "_run", broken)
    return lambda: monkeypatch.setattr(up, "_run", real)


def cut_off(folder, monkeypatch, act):
    """The computer went off in the middle of git's merge: nothing of the updater runs any more, not its last words."""
    with monkeypatch.context() as m:
        breaks(m, act, KeyboardInterrupt())
        m.setattr(up, "_let_go", lambda root: None, raising=False)
        with pytest.raises(KeyboardInterrupt):
            update(folder)


def as_the_merge(user, *args):
    """git with the index the update's own merge works on (.git/index is locked meanwhile, for everybody)."""
    git(user, *args, GIT_INDEX_FILE=str(user / ".git" / "fogtranslate-index"))


def left(folder):
    """What an update leaves in .git – the lock file of the system may stay, it says nothing."""
    names = {p.name for p in (folder / ".git").iterdir() if p.name.startswith("fogtranslate")} - {"fogtranslate.lock"}
    return names | ({LOCK} if (folder / ".git" / LOCK).exists() else set())


def index_too(user):
    put_new(user, *NEW, "start.bat")
    (user / "gone.py").unlink()
    as_the_merge(user, "add", "-A")


HALFWAY = {
    "nothing": lambda user: None,
    "one file": lambda user: put_new(user, "aaa.py"),
    "only start.bat": lambda user: put_new(user, "start.bat"),
    "only the packages": lambda user: put_new(user, "requirements.txt"),
    "a new file": lambda user: put_new(user, "new/deep.py"),
    "a file the update deletes": lambda user: (user / "gone.py").unlink(),
    "a file taken away and not written": lambda user: (user / "zzz.py").unlink(),
    "every file and the index": index_too,
}


@pytest.mark.parametrize("what", HALFWAY)
def test_an_update_that_breaks_off_leaves_the_old_version_whole(folder, monkeypatch, what):
    before = state(folder)
    works = breaks(monkeypatch, lambda: HALFWAY[what](folder))
    assert update(folder) == ("kept", "error")
    assert state(folder) == before and not (folder / "new").exists() and not left(folder)
    works()
    assert update(folder)[0] == "done" and git(folder, "status", "--porcelain").stdout == ""       # and the next one works
    assert not left(folder)


@windows
def test_a_file_windows_holds_open_does_not_leave_two_versions(folder):
    before = state(folder)
    with open(folder / "zzz.py", "rb"):                              # Python opens without FILE_SHARE_DELETE
        assert update(folder) == ("kept", "error")
    assert state(folder) == before
    assert update(folder)[0] == "done" and (folder / "zzz.py").read_text() == "z = 2\n"


OWN = {
    "in a file of the update": ("aaa.py", b"mine = 3\n"),
    "in another file": ("own.py", b"mine = 3\n"),
    "a file only the new version has": ("new/deep.py", b"n ="),       # also: git ended while it wrote it
}


@pytest.mark.parametrize("what", OWN)
def test_an_own_change_meanwhile_is_kept_and_said(folder, monkeypatch, what):
    name, text = OWN[what]

    def act():
        put_new(folder, "zzz.py", "start.bat")
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_bytes(text)
    works = breaks(monkeypatch, act)
    assert update(folder)[0] == "broken"
    assert (folder / name).read_bytes() == text and (folder / "zzz.py").read_text() == "z = 1\n"
    works()
    assert update(folder)[0] == "broken" and (folder / name).read_bytes() == text       # not told as „files were changed“
    git(folder, "stash", "-u")                                         # as the instructions say
    assert update(folder)[0] == "done" and not left(folder)


def test_a_file_that_was_there_before_the_update_is_never_deleted(folder, monkeypatch):
    """Own, untracked – and by chance the same as in the new version."""
    put_new(folder, "new/deep.py")
    before = state(folder)
    breaks(monkeypatch, lambda: put_new(folder, "aaa.py"))
    assert update(folder)[0] == "kept" and state(folder) == before


@pytest.mark.parametrize("name", ["new/deep.py", "fogtranslate/__init__.py"])
def test_nothing_is_touched_through_a_folder_that_leads_elsewhere(folder, tmp_path, monkeypatch, name):
    other, own = tmp_path / "elsewhere", folder / os.path.dirname(name)

    def act():
        put_new(folder, name)
        own.rename(other)
        dir_link(other, own)
    breaks(monkeypatch, act)
    git(folder, "fetch", "origin")
    want = new_bytes(folder, name)
    assert update(folder)[0] == "broken" and (other / os.path.basename(name)).read_bytes() == want


@pytest.mark.parametrize("age", [-86400, 0, 86400])                   # the clock says nothing about it
def test_an_update_the_computer_cut_off_is_taken_back_the_next_time(folder, monkeypatch, age):
    before, lock = state(folder), folder / ".git" / LOCK

    def act():
        put_new(folder, "aaa.py", "start.bat", "new/deep.py")
        (folder / ".git" / "fogtranslate-index.lock").write_bytes(b"")
    cut_off(folder, monkeypatch, act)
    if lock.exists():
        os.utime(lock, (time.time() + age,) * 2)
    c = up.check(str(folder))
    assert c.state == "behind" and state(folder) == before and not left(folder), c
    assert update(folder)[0] == "done" and git(folder, "status", "--porcelain").stdout == ""


@pytest.mark.parametrize("branch", ["main", "mine"])
def test_cut_off_before_the_index_took_its_place_the_update_is_whole_the_next_time(folder, monkeypatch, branch):
    def act():
        if branch != "main":
            git(folder, "branch", branch)
            git(folder, "symbolic-ref", "HEAD", "refs/heads/" + branch)
        as_the_merge(folder, "merge", "--ff-only", "origin/main")
    cut_off(folder, monkeypatch, act)
    assert up.check(str(folder)).state == ("current" if branch == "main" else "branch")
    assert git(folder, "status", "--porcelain").stdout == "" and head(folder) == head(folder.parent / "dev")
    assert not left(folder)


def test_a_lock_of_ours_without_a_note_goes_the_next_time(folder):
    (folder / ".git" / LOCK).write_bytes(b"Fog Translate update\n")
    assert update(folder)[0] == "done" and not left(folder)


@pytest.mark.parametrize("note", ["", "{", "[]", '{"old": 1}'])
def test_a_note_nobody_can_read_counts_until_the_folder_is_clean(folder, note):
    write(folder / ".git" / NOTE, note)
    (folder / "aaa.py").write_text("half")
    assert up.check(str(folder)).state == "broken" and (folder / "aaa.py").read_text() == "half"
    git(folder, "checkout", "--", "aaa.py")
    assert update(folder)[0] == "done" and not left(folder)


def test_a_path_in_the_note_is_never_used_unchecked(folder, tmp_path, monkeypatch):
    """Only what git itself names as different between the two versions is looked at; the note only says what was there."""
    outside, inside = tmp_path / "outside", folder / "empty"
    outside.mkdir()
    inside.mkdir()
    cut_off(folder, monkeypatch, lambda: put_new(folder, "new/deep.py"))
    note = json.loads((folder / ".git" / NOTE).read_text(encoding="utf-8"))
    for value in note.values():
        if isinstance(value, list):
            value += ["../outside", str(outside), "empty", "own.py"]
    write(folder / ".git" / NOTE, json.dumps(note))
    assert up.check(str(folder)).state == "behind"
    assert outside.is_dir() and inside.is_dir() and (folder / "own.py").exists() and not (folder / "new").exists()


def test_a_merge_that_ended_late_but_whole_is_an_update(folder, monkeypatch):
    breaks(monkeypatch, lambda: as_the_merge(folder, "merge", "--ff-only", "origin/main"))
    git(folder, "fetch", "origin")
    assert update(folder)[0] == "done" and git(folder, "status", "--porcelain").stdout == "" and not left(folder)


@pytest.mark.parametrize("updater", ["gone", "there"])
def test_nothing_is_tidied_up_while_the_git_of_the_update_still_runs(folder, monkeypatch, updater):
    """cmd\\git.exe ended, or the updater itself: the git behind it goes on writing. (It inherits what the updater really
    hands on; nothing here waits for a lock.)"""
    running = []
    monkeypatch.setattr(up, "GIT_WAIT_S", 0.3, raising=False)

    def act():
        put_new(folder, "aaa.py")
        running.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=HANDED[0]))
    try:
        if updater == "gone":
            cut_off(folder, monkeypatch, act)
        else:
            works = breaks(monkeypatch, act)
            assert update(folder)[0] == "broken"
            works()
        assert up.check(str(folder)).state == "broken" and (folder / "aaa.py").read_text() == "a = 2\n"
        assert (folder / ".git" / LOCK).read_bytes() == b"Fog Translate update\n"
    finally:
        for p in running:
            p.kill()
            p.wait(30)
    assert update(folder)[0] == "done" and not left(folder)


# ------------------------------------------------------------------ the lock of another git is never ours to take
def test_no_other_git_changes_the_index_during_an_update(folder, monkeypatch):
    said = []
    breaks(monkeypatch, lambda: said.append(git(folder, "add", "own.py", check=False)))
    assert update(folder)[0] == "kept" and said[0].returncode != 0 and "index.lock" in said[0].stderr
    assert not left(folder)


@pytest.fixture
def commit(folder, tmp_path):
    """``commit()``: the user's own „git commit -a“ with the editor open – it keeps the index locked until that closes."""
    editor, stop, running = tmp_path / "editor.py", tmp_path / "stop", []
    editor.write_text("import os, time\nend = time.time() + 60\n"
                      f"while time.time() < end and not os.path.exists({str(stop)!r}):\n    time.sleep(0.05)\n",
                      encoding="utf-8")
    env = dict(os.environ, GIT_EDITOR=f'"{sys.executable.replace(os.sep, "/")}" "{editor.as_posix()}"')

    def go():
        p = subprocess.Popen(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", "commit", "-a",
                              "--allow-empty"], cwd=folder, env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        running.append(p)
        end = time.time() + 30
        while not (folder / ".git" / LOCK).exists():
            assert p.poll() is None and time.time() < end
            time.sleep(0.02)
        return p
    yield go
    stop.touch()
    for p in running:
        p.wait(60)


@pytest.mark.parametrize("when", ["the next time", "during the update"])
def test_a_git_that_is_still_working_keeps_its_lock(folder, monkeypatch, commit, when):
    theirs = []
    if when == "the next time":
        cut_off(folder, monkeypatch, lambda: put_new(folder, "aaa.py"))
        if (folder / ".git" / LOCK).exists():                          # ours, left behind: taken away by hand
            (folder / ".git" / LOCK).unlink()
        theirs.append(commit())
        want = [("broken", ""), ("broken", "git")]
    else:
        real = up._write_note
        monkeypatch.setattr(up, "_write_note", lambda *a: real(*a) and bool(theirs.append(commit()) or True))
        want = [("kept", "git")]
    old = head(folder)
    assert update(folder) in want
    assert (folder / ".git" / LOCK).exists() and theirs[0].poll() is None and head(folder) == old


@pytest.mark.parametrize("age", [3600, 0, -3600])
@pytest.mark.parametrize("what", ["nothing", "one file", "a new file"])
def test_a_lock_nobody_can_say_is_ours_stays_whatever_its_time(folder, monkeypatch, what, age):
    lock = folder / ".git" / LOCK
    cut_off(folder, monkeypatch, lambda: HALFWAY[what](folder))
    lock.write_bytes(b"")
    os.utime(lock, (time.time() - age,) * 2)
    before = state(folder)
    got = update(folder)
    assert lock.read_bytes() == b"" and state(folder) == before and up.other_git(str(folder))
    assert got[0] == ("kept" if what == "nothing" else "broken")
    lock.unlink()
    assert update(folder)[0] == "done" and git(folder, "status", "--porcelain").stdout == ""


# ------------------------------------------------------------------ one at a time
def test_two_updates_at_once_do_not_get_into_each_other(folder):
    """Two Windows sessions with one folder: single.py keeps only the copies of one session apart."""
    c = up.check(str(folder))
    there, on = folder.parent / "there", folder.parent / "go"
    script = ("import os, sys, time; from fogtranslate import update as up; real = up._run\n"
              "def slow(root, *a, **k):\n"
              "    if a[0] == 'merge':\n"
              "        open(sys.argv[3], 'w').close(); end = time.time() + 60\n"
              "        while not os.path.exists(sys.argv[4]) and time.time() < end: time.sleep(0.02)\n"
              "    return real(root, *a, **k)\n"
              "up._run = slow; print(up.apply(sys.argv[1], sys.argv[2]).state)\n")
    p = subprocess.Popen([sys.executable, "-c", script, str(folder), c.commit, str(there), str(on)],
                         cwd=test_update_git.ROOT, stdout=subprocess.PIPE, text=True)
    try:
        end = time.time() + 60
        while not there.exists():
            assert p.poll() is None and time.time() < end
            time.sleep(0.02)
        before = state(folder)
        r = up.apply(str(folder), c.commit)
        assert (r.state, r.reason) == ("kept", "busy") and up.check(str(folder)).state == "busy"
        assert state(folder) == before
        on.touch()
        assert p.communicate(timeout=60)[0].strip() == "done"
    finally:
        p.kill()
        p.wait(30)
    assert up.check(str(folder)).state == "current" and not left(folder)


def test_without_a_place_for_the_lock_nothing_is_installed(folder):
    (folder / ".git" / "fogtranslate.lock").mkdir()
    before = state(folder)
    assert update(folder) == ("kept", "error") and state(folder) == before
