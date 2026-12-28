"""FTR-0015: what is left of an update is judged by the content of its files, an update that would not be installed is not
offered, a git that hangs is ended with all it started, and no two pips run in one .venv. Real git repositories in a temp
folder, a pip of its own; never GitHub, never the program."""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time

import pytest

import test_update_git
import test_update_start
from fogtranslate import __main__ as program
from fogtranslate import i18n
from fogtranslate import update as up
from test_update_broken import NOTE, as_the_merge, cut_off, just_before, left, new_bytes, put, put_new, update
from test_update_git import NEW, git, head, release, state, write
from test_update_start import _deps, _start, _until

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows' processes and start.bat")
pytestmark = needs_git
folder, _own_git_world = test_update_git.folder, test_update_git.own_git_world
app, place, win = test_update_start.app, test_update_start.place, test_update_start.win


# ------------------------------------------------------------------ the new version is there: is each file as it has it?
def zeros(path, size=None):
    """As after a power cut: nothing but zeros, with the time (and the size) git remembers."""
    s = path.stat()
    path.write_bytes(bytes(s.st_size if size is None else size))
    os.utime(path, ns=(s.st_atime_ns, s.st_mtime_ns))


def came_through(folder, monkeypatch, then):
    """The update got to its end, only the note was not taken away yet; ``then()``, and everything went off."""
    cut_off(folder, monkeypatch, lambda: (as_the_merge(folder, "merge", "--ff-only", "origin/main"), then()))


def is_new(folder, *names):
    for name in names or NEW:
        want = subprocess.run(["git", "cat-file", "--filters", "HEAD:" + name], cwd=folder, capture_output=True).stdout
        assert (folder / name).read_bytes() == want, name
    return head(folder) == head(folder.parent / "dev")


@pytest.mark.parametrize("names", [["aaa.py"], ["zzz.py", "new/deep.py", "fogtranslate/__init__.py"]])
@pytest.mark.parametrize("own", [False, True])
def test_a_file_of_zeros_is_written_again(folder, monkeypatch, names, own):
    came_through(folder, monkeypatch, lambda: [zeros(folder / n) for n in names])
    if own:
        put(folder, "own.py", b"MINE\r\n")
    assert up.repair(str(folder)) == "" and is_new(folder) and not left(folder)
    assert git(folder, "status", "--porcelain").stdout == (" M own.py\n" if own else "")
    assert (folder / "own.py").read_bytes() == (b"MINE\r\n" if own else b"o = 1\r\n")


@pytest.mark.parametrize("size", [1, 3, 99])
@pytest.mark.parametrize("came", [True, False])
def test_zeros_of_any_length_are_nobodys_work(folder, monkeypatch, size, came):
    """Whichever version HEAD is by then – and in the old one the file git was ended in behind them is git's, too."""
    before = state(folder)
    if came:
        came_through(folder, monkeypatch, lambda: zeros(folder / "zzz.py", size))
    else:
        cut_off(folder, monkeypatch, lambda: (put_new(folder, "aaa.py", "new/deep.py", "requirements.txt"),
                                              (folder / "gone.py").unlink(), put_new(folder, "fogtranslate/__init__.py"),
                                              zeros(folder / "aaa.py", size), zeros(folder / "new/deep.py"),
                                              put_new(folder, "start.bat"), put(folder, "zzz.py", b"z =")))
    assert up.repair(str(folder)) == "" and not left(folder)
    assert is_new(folder) if came else state(folder) == before


def test_a_file_of_zeros_the_update_only_deletes_is_left_alone(folder, monkeypatch):
    """git writes nothing there, so it is no damage of the update."""
    git(folder, "update-index", "--assume-unchanged", "gone.py")
    put(folder, "gone.py", bytes(50))
    cut_off(folder, monkeypatch, lambda: None)
    assert up.repair(str(folder)) == "" and (folder / "gone.py").read_bytes() == bytes(50) and not left(folder)


@pytest.mark.parametrize("more,stays", [(-3, True), (0, False), (90, True)])
def test_a_new_file_of_zeros_goes_only_with_the_length_git_gives_it(folder, monkeypatch, more, stays):
    """HEAD is the old version: another length says that somebody else made it."""
    git(folder, "fetch", "origin")
    mine = bytes(len(new_bytes(folder, "new/deep.py")) + more)
    cut_off(folder, monkeypatch, lambda: put(folder, "new/deep.py", mine))
    assert up.repair(str(folder)) == "" and not left(folder)
    assert (folder / "new" / "deep.py").exists() == stays == (folder / "new").exists()
    assert not stays or (folder / "new" / "deep.py").read_bytes() == mine


@pytest.mark.parametrize("what", ["an own text", "empty"])
def test_any_other_content_is_left_and_nothing_starts(folder, monkeypatch, what):
    mine = {"an own text": b"MINE\r\n", "empty": b""}[what]
    came_through(folder, monkeypatch, lambda: (zeros(folder / "zzz.py"), put(folder, "aaa.py", mine)))
    for _ in range(2):
        assert up.repair(str(folder)) == "broken" and (folder / "aaa.py").read_bytes() == mine
    assert (folder / ".git" / NOTE).exists() and is_new(folder, "zzz.py")
    git(folder, "stash")                                               # the way out in the message
    assert up.repair(str(folder)) == "" and is_new(folder) and not left(folder)


def test_a_damaged_file_git_takes_for_unchanged_is_found_and_the_way_out_works(folder, monkeypatch):
    def half():
        s = (folder / "aaa.py").stat()
        put(folder, "aaa.py", b"a =" + bytes(s.st_size - 3))
        os.utime(folder / "aaa.py", ns=(s.st_atime_ns, s.st_mtime_ns))
    old = time.time() - 100                                            # else git looks closer: it is as young as the index

    def then():
        for name in NEW:
            os.utime(folder / name, (old, old))
        as_the_merge(folder, "update-index", "--refresh")
        shutil.copy2(folder / ".git" / "fogtranslate-index", folder / ".git" / "index")
        half()
    came_through(folder, monkeypatch, then)
    assert git(folder, "status", "--porcelain").stdout == ""
    assert up.repair(str(folder)) == "broken" and (folder / ".git" / NOTE).exists()
    assert git(folder, "status", "--porcelain").stdout == " M aaa.py\n"
    git(folder, "stash")
    assert up.repair(str(folder)) == "" and is_new(folder) and not left(folder)


def test_a_file_that_is_zeros_in_the_new_version_is_not_written(folder, monkeypatch):
    dev = folder.parent / "dev"
    (dev / "blank.bin").write_bytes(bytes(40))
    release(dev, {}, "3")
    came_through(folder, monkeypatch, lambda: None)
    before = (folder / "blank.bin").stat().st_mtime_ns
    monkeypatch.setattr(up, "_set", None)
    assert up.repair(str(folder)) == "" and (folder / "blank.bin").stat().st_mtime_ns == before


def test_what_is_saved_into_a_file_of_zeros_right_before_it_is_written_stays(folder, monkeypatch):
    came_through(folder, monkeypatch, lambda: zeros(folder / "aaa.py"))
    real = up._patiently

    def saved(act, still=None):
        if (folder / "aaa.py").read_bytes()[:1] == b"\0" and (folder / ".git" / "fogtranslate-index.file").exists():
            put(folder, "aaa.py", b"MINE\r\n")
        return real(act, still)
    monkeypatch.setattr(up, "_patiently", saved)
    assert up.repair(str(folder)) == "broken" and (folder / "aaa.py").read_bytes() == b"MINE\r\n"


def test_while_another_git_has_the_index_no_file_of_zeros_is_written(folder, monkeypatch):
    came_through(folder, monkeypatch, lambda: zeros(folder / "aaa.py"))
    (folder / ".git" / "index.lock").write_bytes(b"")
    assert up.repair(str(folder)) == "broken" and not (folder / "aaa.py").read_bytes().strip(b"\0")
    (folder / ".git" / "index.lock").unlink()
    assert up.repair(str(folder)) == "" and is_new(folder)


@pytest.mark.parametrize("flag", ["--skip-worktree", "--assume-unchanged"])
def test_an_own_content_git_was_told_not_to_look_at_says_nothing_against_the_update(folder, monkeypatch, flag):
    came_through(folder, monkeypatch, lambda: None)
    os.replace(folder / ".git" / "fogtranslate-index", folder / ".git" / "index")
    (folder / ".git" / "index.lock").unlink()
    git(folder, "update-index", flag, "aaa.py")
    put(folder, "aaa.py", b"MINE\r\n")
    assert up.repair(str(folder)) == "" and (folder / "aaa.py").read_bytes() == b"MINE\r\n" and not left(folder)


@pytest.mark.parametrize("flag", ["--skip-worktree", "--assume-unchanged"])
@pytest.mark.parametrize("what", ["gone", "begun", "empty", "the old one", "zeros"])
def test_a_file_that_did_not_arrive_is_seen_whatever_git_was_told(folder, monkeypatch, flag, what):
    old = (folder / "aaa.py").read_bytes()
    came_through(folder, monkeypatch, lambda: None)
    os.replace(folder / ".git" / "fogtranslate-index", folder / ".git" / "index")
    (folder / ".git" / "index.lock").unlink()
    git(folder, "update-index", flag, "aaa.py")
    if what == "gone":
        (folder / "aaa.py").unlink()
    else:
        put(folder, "aaa.py", {"begun": b"a =", "empty": b"", "the old one": old, "zeros": bytes(7)}[what])
    if what != "zeros":
        assert up.repair(str(folder)) == "broken" and (folder / ".git" / NOTE).exists()
        git(folder, "stash")                                           # the way out in the message
    assert up.repair(str(folder)) == "" and is_new(folder) and not left(folder)


def test_a_file_a_sparse_checkout_leaves_out_is_not_missing(folder):
    dev = folder.parent / "dev"
    release(dev, {"docs/a.txt": "1\n"}, "3")
    assert update(folder)[0] == "done"
    git(folder, "sparse-checkout", "set", "fogtranslate", "new")
    release(dev, {"docs/a.txt": "2\n", "docs/b.txt": "2\n", "aaa.py": "a = 4\n"}, "4")
    assert update(folder)[0] == "done" and is_new(folder, "aaa.py") and not left(folder)
    assert not (folder / "docs").exists()


def test_the_index_has_to_know_what_the_update_deletes(folder, monkeypatch):
    dev = folder.parent / "dev"
    assert update(folder)[0] == "done"
    (dev / "zzz.py").unlink()
    release(dev, {}, "3")
    before = (folder / ".git" / "index").read_bytes()
    with monkeypatch.context() as m:                                   # the index stays the old one, and so does the file
        m.setattr(up, "_take_index", lambda root: False)
        m.setattr(up, "_drop_note", lambda root: False)
        just_before(m, lambda: None)
        assert update(folder)[0] == "broken"
    assert (folder / ".git" / "index").read_bytes() == before
    put(folder, "zzz.py", b"MINE\r\n")
    note = up._read_note(str(folder))
    assert not up._arrived(str(folder), note, False)
    assert up.repair(str(folder)) == "" and git(folder, "ls-files", "zzz.py").stdout == ""
    assert (folder / "zzz.py").read_bytes() == b"MINE\r\n" and not left(folder)


def test_the_content_is_looked_at_before_the_note_goes_whatever_git_says(folder, monkeypatch):
    """git's own update, whole by its status – and a file of zeros."""
    real = up._take_index

    def then(root):
        done = real(root)
        monkeypatch.setattr(up, "_take_index", real)
        zeros(folder / "aaa.py")
        return done
    monkeypatch.setattr(up, "_take_index", then)
    monkeypatch.setattr(up, "_clean", lambda root: True)
    assert update(folder)[0] == "done" and is_new(folder) and not left(folder)


# ------------------------------------------------------------------ on the disk before the note goes
@pytest.fixture
def synced(folder, monkeypatch):
    """Which files are brought to the disk, and when the note goes."""
    seen, fsync, drop = [], os.fsync, up._drop_note

    def noted(fd):
        s = os.fstat(fd)
        seen.extend(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                    if p.is_file() and (p.stat().st_ino, p.stat().st_dev) == (s.st_ino, s.st_dev))
        fsync(fd)
    monkeypatch.setattr(os, "fsync", noted)
    monkeypatch.setattr(up, "_drop_note", lambda root: seen.append("the note goes") or drop(root))
    return seen


@pytest.mark.parametrize("way", ["the update", "the repair"])
def test_what_the_update_wrote_is_on_the_disk_before_the_note_goes(folder, monkeypatch, synced, way):
    if way == "the repair":
        came_through(folder, monkeypatch, lambda: None)
        synced.clear()
        assert up.repair(str(folder)) == ""
    else:
        assert update(folder)[0] == "done"
    before = synced[:synced.index("the note goes")]
    assert is_new(folder) and not left(folder)
    assert {*NEW, ".git/HEAD", ".git/refs/heads/main", ".git/fogtranslate-index"} <= set(before)


def test_what_cannot_be_brought_to_the_disk_keeps_the_note(folder, monkeypatch):
    came_through(folder, monkeypatch, lambda: None)
    inode, real = (folder / "zzz.py").stat().st_ino, os.fsync

    def full(fd):
        if os.fstat(fd).st_ino == inode:
            raise OSError(5, "the disk")
        real(fd)
    with monkeypatch.context() as m:
        m.setattr(os, "fsync", full)
        assert up.repair(str(folder)) == "broken" and (folder / ".git" / NOTE).exists()
    assert up.repair(str(folder)) == "" and is_new(folder) and not left(folder)


@windows
@pytest.mark.parametrize("how", ["read-only", "held open"])
def test_a_file_that_cannot_be_written_to_does_not_keep_the_program_from_starting(folder, monkeypatch, how):
    came_through(folder, monkeypatch, lambda: None)
    path, held = folder / "zzz.py", None
    if how == "read-only":
        os.chmod(path, 0o444)
    else:
        k32 = ctypes.WinDLL("kernel32")
        k32.CreateFileW.restype = ctypes.c_void_p
        held = k32.CreateFileW(str(path), 0x80000000, 1, None, 3, 0, None)         # others may only read it
    try:
        with pytest.raises(PermissionError):
            open(path, "r+b")
        assert up.repair(str(folder)) == "" and is_new(folder) and not left(folder)
    finally:
        if held:
            k32.CloseHandle(ctypes.c_void_p(held))
        os.chmod(path, 0o666)


# ------------------------------------------------------------------ __init__.py without its version
CUT = '"""Fog Translate\n"""\n'


@pytest.mark.parametrize("module", ["fogtranslate.deps", "fogtranslate"])
def test_a_start_without_the_version_says_so(place, module):
    """Whole for Python, but cut off before the version, and no note: neither step of the start ends without a word."""
    write(place / "fogtranslate" / "__init__.py", CUT)
    write(place / "fogtranslate" / "__main__.py", test_update_git.read("fogtranslate/__main__.py").replace(
        "\ndef _updating(", "\ndef _show(text):\n    print(text)\n\n\ndef _updating(", 1))
    p = subprocess.run([str(test_update_start._python(place)), "-m", module], cwd=place, capture_output=True, text=True,
                       timeout=60, env={**os.environ, "FOGTRANSLATE_DATA_DIR": str(place.parent / "data")})
    assert p.returncode == 1 and "passen gerade nicht zusammen" in p.stdout and "do not fit together" in p.stdout, p.stderr
    assert not p.stderr and not (place / "pip.txt").exists()


@windows
@pytest.mark.parametrize("copy", [True, False])
def test_the_repair_needs_no_version(place, monkeypatch, copy):
    """Not the copy, and not the updater in the folder either when 1.0 began the update and left none."""
    cut_off(place, monkeypatch, lambda: (put_new(place, "aaa.py"), (place / "gone.py").unlink(),
                                         write(place / "fogtranslate" / "__init__.py", "")))
    if not copy:
        (place / ".git" / up.REPAIR_FILE).unlink()
    code, started, out = _start(place)
    assert (code, started) == (0, "1.0 "), out
    assert git(place, "status", "--porcelain").stdout == "" and left(place) == set()


def test_another_file_saved_during_the_update_does_not_stop_it(folder, monkeypatch):
    just_before(monkeypatch, lambda: put(folder, "own.py", b"MINE\r\n"))
    assert update(folder)[0] == "done" and is_new(folder) and not left(folder)
    assert (folder / "own.py").read_bytes() == b"MINE\r\n" and git(folder, "status", "--porcelain").stdout == " M own.py\n"
    assert up.repair(str(folder)) == "" and up.check(str(folder)).state == "dirty"


def test_a_file_nobody_can_read_right_now_is_no_damage(folder, monkeypatch):
    """A virus scanner has it: it is only looked at again, a moment later or at the next start."""
    real = up._read

    def held(root, path, most):
        if path == "aaa.py":
            raise PermissionError(13, "open elsewhere")
        return real(root, path, most)
    with monkeypatch.context() as m:
        m.setattr(up, "_read", held)
        came_through(folder, m, lambda: as_the_merge(folder, "update-index", "--skip-worktree", "aaa.py"))
        os.replace(folder / ".git" / "fogtranslate-index", folder / ".git" / "index")
        assert up.repair(str(folder)) == "broken" and git(folder, "ls-files", "-v", "aaa.py").stdout == "S aaa.py\n"
    with monkeypatch.context() as m:                                   # nor one git says nothing about
        real_content = up._content
        m.setattr(up, "_content", lambda root, note, what, path, known:
                  None if path == "aaa.py" else real_content(root, note, what, path, known))
        assert up.repair(str(folder)) == "broken"
    assert up.repair(str(folder)) == "" and is_new(folder) and not left(folder)
    git(folder, "update-index", "--no-skip-worktree", "aaa.py")
    release(folder.parent / "dev", {"aaa.py": "a = 3\n"}, "3")
    tries = []
    monkeypatch.setattr(up, "_read", lambda root, path, most:
                        (held if path == "aaa.py" and tries.append(1) is None and len(tries) < 3 else real)(root, path, most))
    assert update(folder)[0] == "done" and len(tries) >= 3 and not left(folder)
    release(folder.parent / "dev", {"aaa.py": "a = 4\n"}, "4")
    monkeypatch.setattr(up, "_read", held)
    assert update(folder)[0] == "broken"
    monkeypatch.setattr(up, "_read", real)
    assert up.repair(str(folder)) == "" and is_new(folder, "aaa.py") and not left(folder)


def test_without_a_list_of_its_files_nothing_is_whole(folder, monkeypatch):
    came_through(folder, monkeypatch, lambda: None)
    with monkeypatch.context() as m:
        m.setattr(up, "_changed_files", lambda *a: None)
        assert up.repair(str(folder)) == "broken"
    assert up.repair(str(folder)) == ""


# ------------------------------------------------------------------ one writer, one git for all contents, new files only
def test_git_writes_with_one_process_whatever_is_set(folder, monkeypatch, tmp_path):
    release(folder.parent / "dev", {"many/%03d.py" % i: "x = %d\n" % i for i in range(150)}, "3")
    git(folder, "config", "checkout.workers", "4")
    git(folder, "config", "checkout.thresholdForParallelism", "1")
    monkeypatch.setenv("GIT_TRACE", str(tmp_path / "trace.txt"))
    assert update(folder)[0] == "done"
    said = (tmp_path / "trace.txt").read_text(encoding="utf-8", errors="replace")
    assert "merge" in said and "checkout--worker" not in said


NAMES = {"a b.py": b"a\nb\n", "ä ö/ü.py": b"1\n", "crlf.bat": b"x\ny\n", "lf.sh": b"x\ny\n", "empty.txt": b"",
         "no_end.txt": b"x", "raw.bin": bytes(range(256)) + b"\r\n-0 missing\n", "said.txt": b"0" * 40 + b" missing\n"}


def _many(folder):
    dev = folder.parent / "dev"
    for name, data in NAMES.items():
        put(dev, name, data)
    release(dev, {".gitattributes": "*.bin -text\n*.bat text eol=crlf\n*.sh text eol=lf\n"}, "3")
    old = head(dev)
    for name, data in NAMES.items():
        put(dev, name, data + b"2\n")
    release(dev, {".gitattributes": "*.bin -text\n*.bat text eol=lf\n*.sh text eol=crlf\n"}, "4")
    git(folder, "fetch", "origin")
    return {"old": old, "new": head(dev), "had": [], "no_dirs": []}


def test_all_contents_from_one_git_are_those_it_gives_one_by_one(folder):
    root, note = str(folder), _many(folder)
    files = up._changed_files(root, note["old"], note["new"])
    known = up._known(root, note, files)
    for what in ("old", "new"):
        assert set(known[what]) == {*NAMES, ".gitattributes"}
        for path, data in known[what].items():
            assert data == up._content(root, note, what, path, {}), (what, path)
    assert b"\r\n" in known["old"]["crlf.bat"] and b"\r\n" not in known["new"]["crlf.bat"]


@pytest.mark.parametrize("wrong", [lambda out: out[:-9], lambda out: out + b"x", lambda out: out.replace(b" missing", b""),
                                   lambda out: b"x" + out])
def test_an_answer_that_is_not_exactly_as_expected_is_not_used(folder, monkeypatch, wrong):
    before, real, root = state(folder), up._run, str(folder)
    cut_off(folder, monkeypatch, lambda: put_new(folder, "aaa.py", "new/deep.py"))
    wanted = [(path, new_id) for path, _old, new_id in up._changed_files(root, "HEAD", "origin/main") if new_id]
    assert len(up._contents(root, "origin/main", wanted)) == len(wanted)

    def odd(root, *args, **kw):
        code, out = real(root, *args, **kw)
        return (code, wrong(out)) if args[0] == "cat-file" and kw.get("data") else (code, out)
    monkeypatch.setattr(up, "_run", odd)
    assert up._contents(root, "origin/main", wanted) == {}
    assert up.repair(root) == "" and state(folder) == before                        # each asked for alone


def test_the_way_back_asks_git_no_more_often_for_more_files(folder, monkeypatch):
    dev = folder.parent / "dev"
    names = ["many/%02d.py" % i for i in range(40)]
    release(dev, dict.fromkeys(names, "x = 1\n"), "3")
    assert update(folder)[0] == "done"
    release(dev, dict.fromkeys(names, "x = 2\n"), "4")
    before, asked, real = state(folder), [], up._run
    cut_off(folder, monkeypatch, lambda: put_new(folder, *names[:-1]))
    monkeypatch.setattr(up, "_run", lambda root, *a, **kw: asked.append(a[0]) or real(root, *a, **kw))
    assert up.repair(str(folder)) == "" and state(folder) == before
    assert len(asked) < 20, asked


def test_a_file_of_ours_is_always_a_new_one(folder, monkeypatch):
    """One that lies there may be another name of somebody's file: its content stays."""
    mine = folder.parent / "mine.txt"
    mine.write_bytes(b"MINE")
    cut_off(folder, monkeypatch, lambda: put_new(folder, "aaa.py"))
    os.link(mine, folder / ".git" / "fogtranslate-index.file")
    assert up.repair(str(folder)) == "" and mine.read_bytes() == b"MINE"


# ------------------------------------------------------------------ what would not be installed is not offered
@pytest.mark.parametrize("name", ["index.lock", "HEAD.lock", "refs/heads/main.lock", "ORIG_HEAD.lock"])
def test_with_a_lock_of_another_git_nothing_is_offered(folder, name):
    (folder / ".git" / name).write_bytes(b"")
    c = up.check(str(folder))
    assert (c.state, c.detail, c.commit) == ("git", name, "") and (folder / ".git" / name).read_bytes() == b""
    (folder / ".git" / name).unlink()
    assert up.check(str(folder)).state == "behind"


def test_without_a_list_of_its_files_nothing_is_offered(folder, monkeypatch):
    monkeypatch.setattr(up, "_changed_files", lambda *a: None)
    assert (up.check(str(folder)).state, update(folder)[0]) == ("unfit", "kept")


def test_an_obstacle_that_comes_after_the_offer_is_still_seen(folder):
    c = up.check(str(folder))
    (folder / "new").write_text("MINE")
    r = up.apply(str(folder), c.commit)
    assert (r.state, r.reason, r.detail) == ("kept", "in the way", "new") and (folder / "new").read_text() == "MINE"


@pytest.mark.parametrize("code", i18n.LANGS)
def test_the_window_says_why_nothing_is_offered(win, code):
    i18n.set_language(code)
    try:
        win._update_checked(up.Check("in the way", detail="new/deep.py"))
        assert "new/deep.py" in win.status.text() and "%" not in win.status.text()
        assert win.update_btn.text() == i18n.tr("Check for updates")
        win._update_checked(up.Check("unfit", detail="x"))
        assert win.status.text() == i18n.tr(win.UPDATE_TEXT["unfit"]) and "GitHub" not in win.status.text()
    finally:
        i18n.set_language("en")


# ------------------------------------------------------------------ a git that hangs
@windows
@pytest.mark.parametrize("given", [{}, {"raw": True}, {"raw": True, "data": b"x"}])
def test_the_time_limit_holds_for_what_git_started_too(folder, given):
    there = folder.parent / "there.txt"
    write(folder.parent / "slow.py", "import sys, time\ntime.sleep(8)\nopen(sys.argv[1], 'w').close()\n")
    git(folder, "config", "alias.hangs", '!"%s" "%s" "%s"' % tuple(
        str(p).replace("\\", "/") for p in (sys.executable, folder.parent / "slow.py", there)))
    began = time.monotonic()
    code, _out = up._run(str(folder), "hangs", timeout=1, **given)
    assert code != 0 and time.monotonic() - began < 6
    time.sleep(max(0.0, began + 10 - time.monotonic()))
    assert not there.exists()                                          # it was ended, not only left alone


@windows
def test_what_cannot_be_ended_is_not_waited_for_without_a_limit(folder, monkeypatch):
    git(folder, "config", "alias.hangs", "!sleep 9")
    monkeypatch.setattr(up, "_end_tree", lambda pid: None)
    monkeypatch.setattr(up, "END_WAIT_S", 1)
    began = time.monotonic()
    assert up._run(str(folder), "hangs", timeout=1)[0] != 0 and time.monotonic() - began < 6


# ------------------------------------------------------------------ one pip in one .venv, or none
def test_two_starts_run_one_pip_also_where_git_has_no_place_for_the_lock(place):
    (place / ".git" / "fogtranslate.lock").mkdir()
    (place / "hold").touch()
    one, two, said = _deps(place), None, place.parent / "two.txt"
    try:
        _until((place / "pip.txt").exists, one)
        with open(said, "wb") as fh:
            two = _deps(place, fh)
        _until(lambda: b"Another start is at it" in said.read_bytes(), two)
        assert (place / "pip.txt").read_text() == "+"
        (place / "hold").unlink()
        assert one.wait(60) == 0 and two.wait(60) == 0 and (place / "pip.txt").read_text() == "+-"
    finally:
        for p in (one, two):
            if p is not None:
                p.kill()
                p.communicate(timeout=30)


def test_without_a_lock_in_venv_no_packages_are_installed_and_it_is_said(place):
    (place / ".venv" / "fogtranslate.lock").mkdir()
    p = _deps(place)
    out = p.communicate(timeout=60)[0]
    assert p.returncode == 1 and not (place / "pip.txt").exists()
    assert "keine Pakete installiert" in out and "No packages were installed" in out
    (place / ".venv" / "fogtranslate.lock").rmdir()
    assert _deps(place).wait(60) == 0
    (place / ".venv" / "fogtranslate.lock").unlink()
    (place / ".venv" / "fogtranslate.lock").mkdir()
    assert _deps(place).wait(60) == 0 and (place / "pip.txt").read_text() == "+-"      # none needed: it starts all the same


def test_a_zip_folder_does_not_wait_for_itself(place):
    (place / ".git").rename(place.parent / "git-away")
    p = _deps(place)
    assert "waiting" not in p.communicate(timeout=60)[0] and p.returncode == 0 and (place / "pip.txt").read_text() == "+-"


def test_the_note_about_the_packages_is_always_a_new_file(place):
    mine = place.parent / "mine.txt"
    mine.write_bytes(b"MINE")
    os.link(mine, place / ".venv" / "requirements.sha256")
    os.link(mine, place / ".venv" / "requirements.sha256.new")
    assert _deps(place).wait(60) == 0 and mine.read_bytes() == b"MINE"
    assert len((place / ".venv" / "requirements.sha256").read_text()) == 64


@pytest.mark.parametrize("what", ["the new note", "the old note"])
def test_where_the_note_about_the_packages_has_no_place_no_pip_runs(place, what):
    blocked = place / ".venv" / ("requirements.sha256" + (".new" if what == "the new note" else ""))
    blocked.mkdir()
    p = _deps(place)
    out = p.communicate(timeout=60)[0]
    assert p.returncode == 1 and not (place / "pip.txt").exists() and "Traceback" not in out
    assert "keine Pakete installiert" in out and "No packages were installed" in out
    blocked.rmdir()
    assert _deps(place).wait(60) == 0 and (place / "pip.txt").read_text() == "+-"


def test_after_a_pip_that_failed_the_next_start_tries_again(place):
    pip = next((place / ".venv").rglob("site-packages")) / "pip" / "__main__.py"
    works = pip.read_text()
    pip.write_text("raise SystemExit(3)")
    assert _deps(place).wait(60) == 3 and not list((place / ".venv").glob("requirements*"))
    pip.write_text(works)
    assert _deps(place).wait(60) == 0 and (place / "pip.txt").read_text() == "+-"


# ------------------------------------------------------------------ the repair does not need the program
@windows
@pytest.mark.parametrize("came", [True, False])
@pytest.mark.parametrize("damaged", [("fogtranslate/__init__.py",), ("fogtranslate/update.py",),
                                     ("fogtranslate/__init__.py", "fogtranslate/update.py", "fogtranslate/deps.py")])
def test_start_bat_repairs_a_folder_whose_own_updater_is_damaged(place, monkeypatch, damaged, came):
    """start.bat is one of the files that change with it: it must not be read on in, at the old place."""
    parts = {n: test_update_git.read(n) + "# new\n" for n in ("fogtranslate/update.py", "fogtranslate/deps.py")}
    release(place.parent / "dev", parts, "3")
    new = ("aaa.py", "start.bat", "fogtranslate/__init__.py", *parts)
    cut_off(place, monkeypatch, lambda: (as_the_merge(place, "merge", "--ff-only", "origin/main") if came
                                         else put_new(place, *new), [zeros(place / n) for n in damaged]))
    before = time.time() - 60
    for name in new:
        os.utime(place / name, (before, before))
    code, started, out = _start(place)
    assert (code, started) == (0, "2.0 " if came else "1.0 "), out
    assert git(place, "status", "--porcelain").stdout == "" and left(place) == set()


@windows
@pytest.mark.parametrize("lost", ["fogtranslate-repair.py", "fogtranslate-update.json"])
def test_start_bat_goes_by_the_note_not_by_the_copy(place, monkeypatch, lost):
    cut_off(place, monkeypatch, lambda: put_new(place, "aaa.py") if lost.endswith("py") else None)
    (place / ".git" / lost).unlink()
    (place / ".git" / "index.lock").unlink()
    assert _start(place)[:2] == (0, "1.0 ") and git(place, "status", "--porcelain").stdout == ""


def test_without_the_copy_no_update_begins(folder, monkeypatch):
    before, asked, real = state(folder), [], up._run
    (folder / ".git" / up.REPAIR_FILE).mkdir()
    monkeypatch.setattr(up, "_run", lambda root, *a, **kw: asked.append(a[0]) or real(root, *a, **kw))
    assert update(folder) == ("kept", "error") and "merge" not in asked
    assert state(folder) == before and not (folder / ".git" / NOTE).exists()


V1 = "v1.0"


def _of_v1(name):
    p = subprocess.run(["git", "show", "%s:%s" % (V1, name)], cwd=test_update_git.ROOT, capture_output=True)
    if p.returncode:
        pytest.skip("this clone has no tag " + V1)
    return p.stdout.decode("utf-8").replace("\r\n", "\n")


@windows
def test_the_updater_of_1_0_brings_this_version(place):
    """The old one updates, the new one starts – with the real files of that version."""
    dev, names = place.parent / "dev", ("start.bat", "fogtranslate/update.py", "fogtranslate/deps.py")
    release(dev, {n: _of_v1(n) for n in names}, "3")
    git(place, "pull", "--ff-only", "origin", "main")
    release(dev, {**{n: test_update_git.read(n) for n in names}, "aaa.py": "a = 5\n", "requirements.txt": "x==5\n",
                  "fogtranslate/__init__.py": '__version__ = "5.0"\n'}, "5")
    p = subprocess.run([str(place / ".venv" / "Scripts" / "python.exe"), "-c",
                        "from fogtranslate import update as u\nassert not hasattr(u, 'REPAIR_FILE')\n"
                        "print(u.apply(u.ROOT, u.check().commit).state)"], cwd=place, capture_output=True, text=True, timeout=100)
    assert p.stdout.strip() == "done", p.stderr
    code, started, out = _start(place)
    assert (code, started) == (0, "5.0 "), out
    assert (place / "pip.txt").read_text() == "+-" and left(place) == set()
    assert git(place, "status", "--porcelain").stdout == "" and up.check(str(place)).state == "current"


@pytest.mark.parametrize("other", [V1, "one lock only"])
def test_packages_are_not_installed_with_an_updater_of_another_version(place, other):
    now = test_update_git.read("fogtranslate/update.py")
    assert now.count(', place: str = "")') == 1
    write(place / "fogtranslate" / "update.py",
          _of_v1("fogtranslate/update.py") if other == V1 else now.replace(', place: str = "")', ")"))
    p = _deps(place)
    out = p.communicate(timeout=60)[0]
    assert p.returncode == 1 and not (place / "pip.txt").exists()
    assert "passen gerade nicht zusammen" in out and "do not fit together" in out


# ------------------------------------------------------------------ a start in the middle of an update
@pytest.fixture
def start(folder, monkeypatch):
    """``_updating`` for this folder; what it would start or show is only noted."""
    done, real = [], up.start_waits
    monkeypatch.setattr(up, "start_waits", lambda: real(str(folder), 0.5))
    monkeypatch.setattr(up, "restart", lambda *a: done.append("restart") or True)
    monkeypatch.setattr(program, "_show", done.append)
    monkeypatch.setattr(i18n, "system_language", lambda: "en")
    monkeypatch.delenv(program.AGAIN, raising=False)
    return done


def _note(folder):
    (folder / ".git" / NOTE).write_text(json.dumps({"old": "a" * 40, "new": "b" * 40, "had": [], "no_dirs": []}))


def test_without_an_update_a_start_goes_on_at_once(folder, start, monkeypatch):
    monkeypatch.setattr(up, "one_at_a_time", None)
    monkeypatch.setattr(up, "_run", None)
    assert not program._updating() and start == []


def test_a_start_that_waited_for_the_update_starts_anew_once(folder, start, monkeypatch):
    real = up.one_at_a_time

    def through(*args):
        (folder / ".git" / NOTE).unlink()
        return real(*args)
    monkeypatch.setattr(up, "one_at_a_time", through)
    _note(folder)
    assert program._updating() and start == ["restart"] and os.environ[program.AGAIN]
    _note(folder)                                                      # the next one, too: no second time
    assert program._updating() and start[0] == "restart" and "start it again" in start[1] and len(start) == 2
    assert program.AGAIN not in os.environ


def test_the_word_about_the_new_start_does_not_outlive_it(folder, start, monkeypatch):
    monkeypatch.setenv(program.AGAIN, "1")
    assert not program._updating() and program.AGAIN not in os.environ


@pytest.mark.parametrize("held", [True, False])
def test_a_start_ends_and_says_so_while_the_update_is_not_through(folder, start, held):
    _note(folder)
    lock = up.one_at_a_time(str(folder)) if held else None
    try:
        assert program._updating()
    finally:
        if lock:
            lock.close()
    assert len(start) == 1 and ("right now" if held else "not complete") in start[0] and (folder / ".git" / NOTE).exists()


@pytest.mark.parametrize("wrong", [AttributeError("start_waits"), SyntaxError("null bytes"), ImportError("x")])
def test_a_start_with_an_updater_of_another_version_says_so_without_any_other_file(folder, start, monkeypatch, wrong):
    def fails():
        raise wrong
    monkeypatch.setattr(up, "start_waits", fails)
    monkeypatch.setitem(sys.modules, "fogtranslate.config", None)
    monkeypatch.setitem(sys.modules, "fogtranslate.i18n", None)
    assert program._updating() and len(start) == 1
    assert "passen gerade nicht zusammen" in start[0] and "do not fit together" in start[0]


def test_the_message_comes_in_english_when_the_languages_are_half_written(folder, start, monkeypatch):
    _note(folder)
    monkeypatch.setitem(sys.modules, "fogtranslate.i18n", None)
    assert program._updating() and "not complete" in start[0]


@windows
def test_start_bat_hands_the_word_on_so_there_is_no_circle(place):
    write(place / "fogtranslate" / "__main__.py", "import os\nopen('started.txt', 'a').write(os.environ.get(%r, '-'))\n"
          % program.AGAIN)
    os.environ[program.AGAIN] = "1"
    try:
        assert _start(place)[:2] == (0, "1")
    finally:
        del os.environ[program.AGAIN]


@windows
@pytest.mark.parametrize("came", [True, False])
def test_the_way_out_in_the_readme_works_when_start_bat_itself_is_damaged(place, monkeypatch, came):
    command = ".venv\\Scripts\\python.exe -I .git\\fogtranslate-repair.py --repair"
    assert command.split()[2] == ".git\\" + up.REPAIR_FILE
    for name in sorted(os.listdir(test_update_git.ROOT)):
        assert not name.startswith("README") or "`%s`" % command in test_update_git.read(name), name
    cut_off(place, monkeypatch, lambda: (as_the_merge(place, "merge", "--ff-only", "origin/main") if came
                                         else put_new(place, "aaa.py", "start.bat"), zeros(place / "start.bat")))
    assert subprocess.run(["cmd", "/d", "/c", *command.split()], cwd=place, capture_output=True, timeout=100).returncode == 0
    assert left(place) == set() and git(place, "status", "--porcelain").stdout == ""
    assert _start(place)[:2] == (0, "2.0 " if came else "1.0 ")
