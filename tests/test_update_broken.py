"""FTR-0012: an update of a git installation that breaks off halfway is taken back – or it is said, and nothing starts from
two versions –, only one runs at a time, and the lock of another git is never taken away (as in Fog Scout, FSC-0024). Real
git repositories in a temp folder; never GitHub, never the program."""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import tracemalloc

import pytest

import test_update_git
from fogtranslate import update as up
from test_update_git import NEW, OLD, git, head, release, state, write

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
folder, _own_git_world = test_update_git.folder, test_update_git.own_git_world      # its fixtures here too
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows' file locks")
NOTE, LOCK = "fogtranslate-update.json", "index.lock"
HANDED: list = []                                  # what the updater gave the last such merge as its input


def update(folder):
    """The two clicks: (state, reason) of ``apply`` – or of ``check`` when it finds nothing to install."""
    c = up.check(str(folder))
    if c.state in ("in the way", "git", "unfit"):         # not offered: a click that came before has to do no harm either
        assert not c.commit
        c.commit = git(folder, "rev-parse", "refs/remotes/origin/main").stdout.strip()
    elif c.state != "behind":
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


def just_before(monkeypatch, act):
    """``act()`` right before the real git begins: after the updater's own last look at the folder."""
    real = up._run_merge

    def late(*args):
        act()
        return real(*args)
    monkeypatch.setattr(up, "_run_merge", late)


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


def put(user, name, content):
    (user / name).parent.mkdir(exist_ok=True)
    (user / name).write_bytes(content)


def git_ended_in(user, name, begun):
    """What git leaves when it is ended while it writes ``name``: it deletes first, then writes one file after the other in
    the order of their names – those before are there, of this one only ``begun``, the others are as they were."""
    (user / "gone.py").unlink()
    put_new(user, *(n for n in sorted([*NEW, "start.bat"]) if n < name))
    put(user, name, begun)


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
    "a file only the new version has": ("new/deep.py", b"mine"),
    "as long as the new one": ("aaa.py", b"a = 3\r\n"),
    "longer than the new one": ("aaa.py", b"a = 2\r\n# mine\r\n"),
    "nearly the beginning of the new one": ("aaa.py", b"a = 3"),
}


@pytest.mark.parametrize("what", OWN)
def test_an_own_change_meanwhile_is_kept_and_said(folder, monkeypatch, what):
    """In a file of the old version: perhaps two versions. A file only the new one has: the old one is whole beside it."""
    name, text = OWN[what]
    want = ("kept", "in the way") if name == "new/deep.py" else ("broken", "error")

    def act():
        put_new(folder, "zzz.py", "start.bat")
        put(folder, name, text)
    works = breaks(monkeypatch, act)
    assert update(folder) == want
    assert (folder / name).read_bytes() == text and (folder / "zzz.py").read_text() == "z = 1\n"
    works()
    assert update(folder)[0] == want[0] and (folder / name).read_bytes() == text        # not told as „files were changed“
    git(folder, "stash", "-u")                                         # as the instructions say
    assert update(folder)[0] == "done" and not left(folder)


@pytest.mark.parametrize("begun", [b"", b"a", b"a = 2\r"])
@pytest.mark.parametrize("name", ["aaa.py", "new/deep.py"])
def test_a_file_git_had_only_begun_to_write_is_taken_back(folder, monkeypatch, name, begun):
    """git ended in the middle of it: nothing, or the first bytes of what it would have written."""
    before = state(folder)
    cut_off(folder, monkeypatch,
            lambda: git_ended_in(folder, name, begun if name == "aaa.py" else begun.replace(b"a", b"n")))
    assert up.check(str(folder)).state == "behind"
    assert state(folder) == before and not (folder / "new").exists() and not left(folder)
    assert update(folder)[0] == "done"


def hold(monkeypatch, path):
    """Another program has ``path`` open: nobody can replace or delete it."""
    for how in ("replace", "remove", "rename"):
        def held(*args, real=getattr(os, how)):
            if os.path.normcase(str(args[-1])) == os.path.normcase(str(path)):
                raise PermissionError(13, "open elsewhere")
            return real(*args)
        monkeypatch.setattr(os, how, held)


@pytest.mark.parametrize("name", ["aaa.py", "new/deep.py"])
def test_a_file_only_begun_that_is_held_open_is_taken_back_the_next_time(folder, monkeypatch, name):
    """The finished files are what says that git began it: they stay as long as it does."""
    before = state(folder)
    cut_off(folder, monkeypatch, lambda: git_ended_in(folder, name, b""))
    half = state(folder)[-1]
    with monkeypatch.context() as m:
        hold(m, folder / name)
        assert up.repair(str(folder)) == "broken" and state(folder)[-1] == half
    assert up.repair(str(folder)) == "" and state(folder) == before and not left(folder)


def test_git_ended_while_it_moved_head_is_taken_back_and_its_lock_named(folder, monkeypatch):
    before, lock = state(folder), folder / ".git" / "HEAD.lock"
    cut_off(folder, monkeypatch, lambda: (index_too(folder), lock.write_bytes(b"")))
    assert up.repair(str(folder)) == "" and state(folder) == before and not left(folder)
    assert update(folder) == ("kept", "git") and lock.exists()


# ------------------------------------------------------------------ whole, though not all of it is as the old version says
FLAGS = ["--skip-worktree", "--assume-unchanged"]


@pytest.mark.parametrize("flag", FLAGS)
def test_a_changed_file_git_was_told_not_to_look_at_does_not_block_for_ever(folder, monkeypatch, flag):
    """git's merge stops at it, its status does not show it, and no "git stash" takes it away."""
    git(folder, "update-index", flag, "zzz.py")
    put(folder, "zzz.py", b"MINE longer\r\n")
    before = state(folder)
    assert update(folder) == ("kept", "error") and state(folder) == before and not left(folder)
    cut_off(folder, monkeypatch, lambda: ((folder / "gone.py").unlink(), put_new(folder, "aaa.py", "new/deep.py")))
    assert up.repair(str(folder)) == "" and state(folder) == before and not left(folder)


def test_after_other_line_ends_were_chosen_the_way_out_works(folder, monkeypatch):
    """core.autocrlf changed after the clone: git takes the files for unchanged by their time and size alone."""
    for p in folder.rglob("*"):
        if p.is_file() and ".git" not in p.parts:
            os.utime(p, (time.time() - 100,) * 2)
    git(folder, "update-index", "--refresh")
    git(folder, "config", "core.autocrlf", "false")
    assert git(folder, "status", "--porcelain").stdout == ""
    cut_off(folder, monkeypatch, lambda: ((folder / "gone.py").unlink(), put_new(folder, "aaa.py")))
    assert up.repair(str(folder)) == "broken" and (folder / "aaa.py").read_bytes() == b"a = 1\n"
    git(folder, "stash", "-u")
    assert up.repair(str(folder)) == "" and not left(folder)
    assert (folder / "zzz.py").read_bytes() == b"z = 1\r\n" and up.check(str(folder)).state == "behind"


@pytest.mark.parametrize("flag", FLAGS)
@pytest.mark.parametrize("what", ["new", "begun", "gone", "deleted", "a new file"])
def test_what_is_the_updates_is_never_whole_also_when_git_does_not_look(folder, monkeypatch, flag, what):
    git(folder, "update-index", flag, "aaa.py", "gone.py")
    before = state(folder)
    name = {"deleted": "gone.py", "a new file": "new/deep.py"}.get(what, "aaa.py")

    def act():
        (folder / "gone.py").unlink()
        if what == "begun":
            put(folder, name, b"a =")
        elif what == "gone":
            (folder / name).unlink()
        elif what != "deleted":
            put_new(folder, name)
    cut_off(folder, monkeypatch, act)
    with monkeypatch.context() as m:
        hold(m, folder / name)
        assert up.repair(str(folder)) == "broken" and (folder / ".git" / NOTE).exists()
    assert up.repair(str(folder)) == "" and state(folder) == before and not left(folder)


def test_a_file_nobody_can_read_right_now_is_not_whole_either(folder, monkeypatch):
    git(folder, "update-index", FLAGS[0], "aaa.py")
    before, real = state(folder), up._read
    cut_off(folder, monkeypatch, lambda: ((folder / "gone.py").unlink(), put_new(folder, "aaa.py")))

    def closed(root, path, most):
        if path == "aaa.py":
            raise PermissionError(13, "open elsewhere")
        return real(root, path, most)
    with monkeypatch.context() as m:
        m.setattr(up, "_read", closed)
        assert up.repair(str(folder)) == "broken"
    assert up.repair(str(folder)) == "" and state(folder) == before and not left(folder)


@pytest.mark.parametrize("fails", ["cat-file", "hash-object"])
def test_a_file_git_says_nothing_about_is_not_whole_either(folder, monkeypatch, fails):
    """git hangs or has not the content: what is the update's must not be taken for an own content then."""
    git(folder, "update-index", FLAGS[0], "aaa.py")
    before, real = state(folder), up._run
    text = b"a = 2\r\n" if fails == "cat-file" else b"a = 2\n"      # the other line ends: only its id tells
    cut_off(folder, monkeypatch, lambda: ((folder / "gone.py").unlink(), put(folder, "aaa.py", text)))

    def silent(root, *args, **kw):
        asked = args[-1].endswith("aaa.py") or b"aaa.py" in kw.get("data", b"") and "--batch" in args[1]
        return (1, b"") if args[0] == fails and asked else real(root, *args, **kw)
    with monkeypatch.context() as m:
        m.setattr(up, "_run", silent)
        assert up.repair(str(folder)) == "broken" and (folder / "aaa.py").read_bytes() == text
    assert up.repair(str(folder)) == "" and state(folder) == before and not left(folder)


@pytest.mark.parametrize("flag", FLAGS)
@pytest.mark.parametrize("what", ["new", "begun", "gone"])
def test_nor_is_it_while_another_git_has_the_index(folder, monkeypatch, flag, what):
    """Then it is only looked at, nothing is taken back."""
    git(folder, "update-index", flag, "aaa.py")

    def act():
        put_new(folder, "aaa.py")
        if what == "begun":
            put(folder, "aaa.py", b"a =")
        elif what == "gone":
            (folder / "aaa.py").unlink()
    cut_off(folder, monkeypatch, act)
    (folder / ".git" / LOCK).write_bytes(b"")
    assert up.repair(str(folder)) == "broken" and (folder / ".git" / NOTE).exists()


def test_with_a_note_of_no_use_nothing_that_looks_begun_is_touched(folder):
    write(folder / "new" / "deep.py", "n")
    write(folder / ".git" / NOTE, "{")
    write(folder / "aaa.py", "a =")
    assert up.check(str(folder)).state == "broken" and (folder / "aaa.py").read_text() == "a ="
    assert (folder / "new" / "deep.py").read_text() == "n"


# ------------------------------------------------------------------ begun by git, or an own file that only looks like it
LOOKS_BEGUN = {"empty": b"", "one letter": b"n", "nearly whole": b"n = 2\r"}


@pytest.mark.parametrize("what", LOOKS_BEGUN)
def test_a_new_file_somebody_makes_right_before_git_begins_is_left(folder, monkeypatch, what):
    text, mine = LOOKS_BEGUN[what], folder / "new" / "deep.py"
    with monkeypatch.context() as m:
        just_before(m, lambda: put(folder, "new/deep.py", text))
        got = update(folder)
    assert mine.read_bytes() == text and got == ("kept", "in the way")
    assert (folder / "aaa.py").read_text() == "a = 1\n" and not left(folder)
    assert update(folder) == ("kept", "in the way") and mine.read_bytes() == text
    mine.unlink()
    assert update(folder)[0] == "done"


@pytest.mark.parametrize("what", LOOKS_BEGUN)
def test_a_file_of_the_program_somebody_shortens_right_before_git_begins_is_left(folder, monkeypatch, what):
    text = LOOKS_BEGUN[what].replace(b"n", b"a")
    just_before(monkeypatch, lambda: put(folder, "aaa.py", text))
    got = update(folder)[0]
    assert (folder / "aaa.py").read_bytes() == text and got == "broken"


def test_a_file_made_long_after_an_update_that_never_wrote_anything_is_left(folder, monkeypatch):
    cut_off(folder, monkeypatch, lambda: None)
    put(folder, "new/deep.py", b"")
    assert up.repair(str(folder)) == "" and (folder / "new" / "deep.py").exists() and not left(folder)
    assert update(folder) == ("kept", "in the way")


@pytest.mark.parametrize("name, says", [("aaa.py", "broken"), ("new/deep.py", "")])
@pytest.mark.parametrize("why", ["nothing before it is through", "a later one is through", "a later one is gone"])
def test_what_looks_begun_is_left_where_it_does_not_fit_the_order_git_works_in(folder, monkeypatch, name, says, why):
    """Each time only one of the two conditions is not met."""
    def act():
        if why == "nothing before it is through":
            put(folder, name, b"")
            return
        git_ended_in(folder, name, b"")                                # the deletion is through, in any case
        if why == "a later one is through":
            put_new(folder, "zzz.py")
        else:
            (folder / "zzz.py").unlink()
    cut_off(folder, monkeypatch, act)
    got = up.repair(str(folder))
    assert (folder / name).exists() and (folder / name).read_bytes() == b"" and got == says
    assert (folder / "zzz.py").read_text() == "z = 1\n" and (folder / "gone.py").exists()      # the others are put back


@pytest.mark.parametrize("name, between", [("zzz.py", "requirements.txt"), ("new/deep.py", "aaa.py")])
@pytest.mark.parametrize("why", ["only the first is through", "one is old", "one is gone", "one is not the update's",
                                 "one has only begun"])
def test_what_looks_begun_is_left_when_git_cannot_have_come_to_it(folder, monkeypatch, name, between, why):
    """git writes one after the other: with one before it that is not through it was never there."""
    old = (folder / between).read_bytes()

    def act():
        if why == "only the first is through":                         # not even the deletion, that comes before all else
            put_new(folder, "aaa.py")
            put(folder, name, b"")
            return
        git_ended_in(folder, name, b"")
        if why == "one is gone":
            (folder / between).unlink()
        else:
            put(folder, between, {"one is old": old, "one has only begun": b""}.get(why, b"MINE"))
    cut_off(folder, monkeypatch, act)
    got = up.repair(str(folder))
    assert (folder / name).exists() and (folder / name).read_bytes() == b""
    assert got == ("broken" if name in OLD or why in ("one is not the update's", "one has only begun") else "")


def other_rights(dev, name):
    """The next release changes nothing of ``name`` but that it may be run (Windows knows it from the index only)."""
    git(dev, "config", "core.fileMode", "false")
    git(dev, "update-index", "--chmod=+x", name)


@pytest.mark.parametrize("ends", [b"\r\n", b"\n"])
@pytest.mark.parametrize("name", ["aaa.py", "zzz.py"])
def test_a_file_that_is_the_same_in_both_versions_is_no_hindrance(folder, monkeypatch, name, ends):
    """Before the one git was ended in, and behind it; also with line ends git itself would not write here."""
    dev = folder.parent / "dev"
    other_rights(dev, "own.py")
    release(dev, {}, "3")
    put(folder, "own.py", b"o = 1" + ends)
    git(folder, "add", "own.py")                                       # the same content for git: it only learns the new size
    before = state(folder)
    assert before[3] == ""
    cut_off(folder, monkeypatch, lambda: git_ended_in(folder, name, b""))
    assert up.repair(str(folder)) == "" and state(folder) == before and not left(folder)
    assert update(folder)[0] == "done"


def test_a_file_only_the_line_end_rules_make_the_same_is_no_hindrance(folder, monkeypatch):
    """Another content for git, the same bytes in the folder."""
    dev = folder.parent / "dev"
    release(dev, {".gitattributes": "*.txt -text\n", "e.txt": "line\r\n"}, "3")
    assert update(folder)[0] == "done"
    release(dev, {".gitattributes": "*.txt text eol=crlf\n", "e.txt": "line\r\n", "f.txt": "more\n"}, "4")
    assert git(dev, "rev-parse", "HEAD:e.txt").stdout != git(dev, "rev-parse", "HEAD~:e.txt").stdout
    before = state(folder)
    cut_off(folder, monkeypatch, lambda: (put_new(folder, ".gitattributes", "e.txt"), put(folder, "f.txt", b"mo")))
    assert up.repair(str(folder)) == "" and state(folder) == before and not left(folder)
    assert update(folder)[0] == "done"


@pytest.mark.parametrize("name, says", [("zzz.py", "broken"), ("new/more.py", "")])
def test_a_file_that_is_the_same_in_both_versions_proves_nothing(folder, monkeypatch, name, says):
    dev = folder.parent / "dev"
    assert update(folder)[0] == "done"
    other_rights(dev, "aaa.py")
    release(dev, {name: "x = 3\n"}, "3")
    cut_off(folder, monkeypatch, lambda: put(folder, name, b""))
    assert up.repair(str(folder)) == says and (folder / name).read_bytes() == b""


def test_a_file_the_update_deletes_is_never_one_it_had_begun_to_write(folder, monkeypatch):
    dev = folder.parent / "dev"
    assert update(folder)[0] == "done"
    (dev / "aaa.py").unlink()
    (dev / "zzz.py").unlink()
    release(dev, {}, "3")
    cut_off(folder, monkeypatch, lambda: ((folder / "aaa.py").unlink(), put(folder, "zzz.py", b"")))
    assert up.repair(str(folder)) == "broken" and (folder / "zzz.py").read_bytes() == b""


@pytest.mark.parametrize("name, says", [("aaa.py", ("broken", "error")), ("new/deep.py", ("kept", "in the way"))])
def test_a_huge_file_is_not_read_to_say_that_it_is_not_the_updates(folder, monkeypatch, name, says):
    huge = folder / name

    def act():
        put(folder, name, b"")
        os.truncate(huge, 3 << 30)                                     # its length only: nothing is written
    just_before(monkeypatch, act)
    tracemalloc.start()
    try:
        got = update(folder)
        assert tracemalloc.get_traced_memory()[1] < 50 << 20 and _size(huge) == 3 << 30 and got == says
    finally:
        tracemalloc.stop()
        huge.unlink()


def test_what_git_says_about_a_file_is_about_the_bytes_that_were_read(folder, monkeypatch):
    """Own content; while git reckons somebody writes the new one, and then the own one again."""
    git(folder, "fetch", "origin")
    mine, new, real = folder / "aaa.py", new_bytes(folder, "aaa.py"), up._run

    def run(root, *args, **kw):
        if args[0] != "hash-object" or "--path=aaa.py" not in args:
            return real(root, *args, **kw)
        mine.write_bytes(new)
        try:
            return real(root, *args, **kw)
        finally:
            mine.write_bytes(b"MINE")
    monkeypatch.setattr(up, "_run", run)
    just_before(monkeypatch, lambda: put(folder, "aaa.py", b"MINE"))
    got = update(folder)[0]
    assert mine.read_bytes() == b"MINE" and got == "broken"


@pytest.mark.parametrize("held", [False, True])
@pytest.mark.parametrize("f", [b"line\r\nmore\r\n", b"line\r\nmo"])
def test_an_update_that_changes_the_line_ends_is_taken_back_with_the_rules_of_each_version(folder, monkeypatch, f, held):
    """Whole or half: what git wrote by the new .gitattributes is known by those, also once the old ones are back."""
    dev = folder.parent / "dev"
    release(dev, {".gitattributes": "*.txt -text\n", "e.txt": "old\n"}, "3")
    assert update(folder)[0] == "done"
    release(dev, {".gitattributes": "*.txt text eol=crlf\n", "e.txt": "new\n", "f.txt": "line\nmore\n"}, "4")
    before = state(folder)

    def act():
        put_new(folder, ".gitattributes")
        put(folder, "e.txt", b"new\r\n")
        put(folder, "f.txt", f)
    cut_off(folder, monkeypatch, act)
    if held:
        with monkeypatch.context() as m:
            hold(m, folder / "f.txt")
            assert up.repair(str(folder)) == "broken"
    assert [up.repair(str(folder)), up.repair(str(folder))] == ["", ""] and state(folder) == before and not left(folder)
    assert update(folder)[0] == "done" and (folder / "f.txt").read_bytes() == b"line\r\nmore\r\n"


@pytest.mark.parametrize("wrote", ["nothing", "aaa.py"])
def test_a_repair_fetches_nothing(folder, monkeypatch, wrote):
    """start.bat calls it without a click. A clone without the contents (``--filter``) would get them from GitHub as soon as
    git is asked for one – here from a folder."""
    origin, part = folder.parent / "origin.git", folder.parent / "part"
    for key in ("allowFilter", "allowAnySHA1InWant"):
        git(origin, "config", "uploadpack." + key, "true")
    git(folder.parent, "clone", "-c", "core.autocrlf=true", "--filter=blob:none", origin.as_uri(), str(part))
    release(folder.parent / "dev", {"aaa.py": "a = 3\n", "more.py": "m = 3\n", "own.py": "o = 3\n"}, "3")
    before = state(part)

    def missing():
        said = git(part, "rev-list", "--objects", "--all", "--missing=print").stdout.splitlines()
        return sum(line.startswith("?") for line in said)
    cut_off(part, monkeypatch, lambda: wrote == "nothing" or put(part, wrote, b"a = 3\r\n"))
    lacks = missing()
    assert lacks >= 3                                                  # version 3, and what only version 1 had
    asked, real = [], up._run
    with monkeypatch.context() as m:
        m.setattr(up, "_run", lambda root, *a, **kw: asked.append(a) or real(root, *a, **kw))
        got = up.repair(str(part))
    assert not [a for a in asked if a[-1].endswith("more.py")]         # not there: nothing to compare, git is not asked
    assert missing() == lacks and got == ("" if wrote == "nothing" else "broken")
    if got:                                                            # without its content nobody can say whose it is
        assert (part / wrote).read_bytes() == b"a = 3\r\n"
        git(part, "checkout", "--", wrote)
    assert up.repair(str(part)) == "" and state(part) == before
    assert update(part)[0] == "done" and (part / "more.py").read_text() == "m = 3\n"            # on a click it does


def _begin_together(cwd, *args):
    """Python (without the launcher of a .venv) that waits for a line, and what ends it with all it started, at once."""
    p = subprocess.Popen([getattr(sys, "_base_executable", None) or sys.executable, *args], cwd=cwd, stdin=subprocess.PIPE,
                         stdout=subprocess.DEVNULL, start_new_session=True)
    if sys.platform != "win32":
        return p, lambda: os.killpg(p.pid, signal.SIGKILL)
    import ctypes
    k32 = ctypes.WinDLL("kernel32")
    k32.CreateJobObjectW.restype = ctypes.c_void_p
    job = ctypes.c_void_p(k32.CreateJobObjectW(None, None))
    assert k32.AssignProcessToJobObject(job, ctypes.c_void_p(int(p._handle)))
    return p, lambda: k32.TerminateJobObject(job, 1)


def _size(path) -> int:
    try:
        return os.stat(path).st_size
    except OSError:
        return 0


@pytest.mark.parametrize("kind", ["new", "changed", "changed, and one before it only in its rights"])
def test_the_real_git_ended_while_it_writes_a_file(folder, kind):
    """The updater and its git end at the moment the file has its first bytes. It is 32 MB, git writes it in pieces; a try
    in which git was through before the end reached it says nothing and is made again."""
    dev, big = folder.parent / "dev", folder / "big.txt"
    if kind != "new":
        release(dev, {"big.txt": "small\n", "b.py": "b = 3\n"}, "3")
        assert update(folder)[0] == "done"
    if kind == "changed, and one before it only in its rights":
        other_rights(dev, "b.py")
        git(folder, "config", "core.fileMode", "false")      # as on Windows, also where files do have rights
    release(dev, {"aaa.py": "a = 4\n", "big.txt": "0123456789 abcdefghijklmnopqrstuvwxyz\n" * 900_000}, "4")
    before, commit = state(folder), up.check(str(folder)).commit
    old, was = head(folder), _size(big)
    script = "import sys; from fogtranslate import update as up; sys.stdin.readline(); up.apply(*sys.argv[1:])"
    for _ in range(5):
        p, end_all = _begin_together(test_update_git.ROOT, "-c", script, str(folder), commit)
        try:
            p.stdin.write(b"go\n")
            p.stdin.close()
            until = time.monotonic() + 60
            while _size(big) in (0, was) and p.poll() is None and time.monotonic() < until:
                pass                                               # no pause: it is a matter of milliseconds
        finally:
            end_all()
            p.wait(30)
        assert up._git_ended(str(folder))
        half = 0 < _size(big) < 900_000 * 39 and head(folder) == old
        if half:
            assert (folder / ".git" / NOTE).exists() and new_bytes(folder, "big.txt").startswith(big.read_bytes())
        assert up.check(str(folder)).state == ("behind" if head(folder) == old else "current")
        if half:
            break
        git(folder, "reset", "--hard", old)
    else:
        pytest.fail("git was never ended in the middle of the file")
    assert state(folder) == before and not left(folder)
    assert update(folder)[0] == "done" and git(folder, "status", "--porcelain").stdout == ""
    for repo in (dev, folder):
        (repo / "big.txt").unlink()                                # pytest keeps the folders of the last runs


# ------------------------------------------------------------------ looked at again before every try
def once(monkeypatch, name, path, act):
    """The first ``os.<name>`` of ``path`` (its last argument) fails, as while another program has it open – and in the
    pause before the next one ``act()`` happens."""
    real, tries = getattr(os, name), []

    def call(*args):
        if os.path.normcase(str(args[-1])) == os.path.normcase(str(path)):
            tries.append(1)
            if len(tries) == 1:
                act()
                raise PermissionError(13, "open elsewhere")
        return real(*args)
    monkeypatch.setattr(os, name, call)
    return tries


@pytest.mark.parametrize("how, name", [("replace", "aaa.py"), ("remove", "new/deep.py"), ("rename", "gone.py")])
def test_a_file_saved_between_two_tries_is_not_overwritten(folder, monkeypatch, how, name):
    works = breaks(monkeypatch, lambda: put_new(folder, name) if name in NEW else (folder / name).unlink())
    with monkeypatch.context() as m:
        tries = once(m, how, folder / name, lambda: (folder / name).write_bytes(b"MINE"))
        assert update(folder)[0] == "broken" and tries
    assert (folder / name).read_bytes() == b"MINE" and (folder / ".git" / NOTE).exists()
    works()


@pytest.mark.parametrize("how, name", [("replace", "aaa.py"), ("remove", "new/deep.py"), ("rename", "gone.py")])
def test_a_file_only_held_open_for_a_moment_is_taken_back_all_the_same(folder, monkeypatch, how, name):
    before = state(folder)
    breaks(monkeypatch, lambda: put_new(folder, name) if name in NEW else (folder / name).unlink())
    tries = once(monkeypatch, how, folder / name, lambda: None)
    assert update(folder)[0] == "kept" and len(tries) == 2 and state(folder) == before


def test_a_lock_that_became_another_gits_between_two_tries_stays(folder, monkeypatch):
    lock = folder / ".git" / LOCK
    tries = once(monkeypatch, "remove", lock, lambda: lock.write_bytes(b""))
    assert update(folder)[0] == "done" and tries
    assert lock.read_bytes() == b"" and up.other_git(str(folder))


def test_the_index_is_not_replaced_once_another_git_has_it(folder, monkeypatch):
    lock, index = folder / ".git" / LOCK, folder / ".git" / "index"
    before = index.read_bytes()
    with monkeypatch.context() as m:
        tries = once(m, "replace", index, lambda: lock.write_bytes(b""))
        assert update(folder)[0] == "broken" and tries
    assert index.read_bytes() == before and lock.read_bytes() == b""
    lock.unlink()
    assert update(folder)[0] == "current" and git(folder, "status", "--porcelain").stdout == "" and not left(folder)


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
    assert update(folder)[0] == ("broken" if name in OLD else "kept")
    assert (other / os.path.basename(name)).read_bytes() == want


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


def test_after_an_update_was_taken_back_git_knows_its_files_again(folder, monkeypatch):
    """``update-index --refresh`` still writes what it found: without it every file put back looks changed to git."""
    cut_off(folder, monkeypatch, lambda: put_new(folder, "aaa.py", "zzz.py", "start.bat"))
    assert up.check(str(folder)).state == "behind"
    assert git(folder, "diff-files", "--quiet", check=False).returncode == 0       # says „changed“ for an old time alone


def test_the_way_out_in_the_message_works(folder, monkeypatch):
    """The lock of the update itself is still there, too: „git stash“ alone fails then. Own files are copied first and come
    back one by one: the stash holds the half update as well."""
    cut_off(folder, monkeypatch, lambda: (put_new(folder, "aaa.py"), write(folder / "own.py", "mine = 3\n")))
    assert (folder / ".git" / LOCK).exists()
    said = git(folder, "stash", "-u", check=False)
    assert said.returncode != 0 and "index.lock" in said.stderr
    (folder / ".git" / LOCK).unlink()
    own = (folder / "own.py").read_bytes()
    git(folder, "stash", "-u")
    assert update(folder)[0] == "done" and not left(folder)
    assert {"aaa.py", "own.py"} <= set(git(folder, "stash", "show", "--name-only").stdout.split())
    (folder / "own.py").write_bytes(own)
    assert git(folder, "status", "--porcelain").stdout == " M own.py\n" and (folder / "aaa.py").read_text() == "a = 2\n"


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
