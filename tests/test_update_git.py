"""FTR-0012: „Update and restart“ of a git installation – real git repositories in a temp folder, never GitHub and never
the program itself. ``check`` says which commit it looked at; ``apply`` takes exactly that one, or changes nothing."""
import os
import shutil
import subprocess
import sys

import pytest

from fogtranslate import update as up

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

OLD = {".gitignore": ".venv/\n__pycache__/\n", "aaa.py": "a = 1\n", "zzz.py": "z = 1\n", "gone.py": "g = 1\n",
       "own.py": "o = 1\n", "requirements.txt": "x==1\n", "fogtranslate/__init__.py": '__version__ = "1.0"\n'}
NEW = {"aaa.py": "a = 2\n", "zzz.py": "z = 2\n", "requirements.txt": "x==2\n", "new/deep.py": "n = 2\n",
       "fogtranslate/__init__.py": '__version__ = "2.0"\n'}


def _alone(environ) -> dict:
    """``environ`` without any GIT_* (GIT_DIR, GIT_WORK_TREE … lead git elsewhere)."""
    return {k: v for k, v in environ.items() if not k.upper().startswith("GIT_")}


def git(cwd, *args, check=True, **env):
    """git in ``cwd`` and nowhere else: nothing inherited, no address but a folder."""
    return subprocess.run(["git", *args], cwd=cwd, check=check, capture_output=True, text=True, encoding="utf-8",
                          env=dict(_alone(os.environ), GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", GIT_ALLOW_PROTOCOL="file",
                                   GIT_TERMINAL_PROMPT="0", **env))


@pytest.fixture(autouse=True)
def own_git_world(tmp_path, monkeypatch):
    """Also for update.py's own calls: no GIT_* from outside, a home folder of its own (no ~/.gitconfig)."""
    for key in set(os.environ) - set(_alone(os.environ)):
        monkeypatch.delenv(key)
    home = tmp_path / "home"
    home.mkdir()
    for key in ("HOME", "USERPROFILE", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(key, str(home))
    for key in ("HOMEDRIVE", "HOMEPATH"):
        monkeypatch.delenv(key, raising=False)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8", newline="") as fh:
        return fh.read().replace("\r\n", "\n")


def head(repo):
    return git(repo, "rev-parse", "HEAD").stdout.strip()


def release(dev, files, subject):
    for name, text in files.items():
        write(dev / name, text)
    git(dev, "add", "-A")
    git(dev, "commit", "-m", subject)
    git(dev, "push", "origin", "HEAD:main")
    return head(dev)


@pytest.fixture
def folder(tmp_path):
    """The user's clone at version 1.0; 2.0 is out. With the real start.bat, update.py and deps.py in both."""
    origin, dev, user = tmp_path / "origin.git", tmp_path / "dev", tmp_path / "user"
    git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", str(origin), str(dev))
    bat = read("start.bat")
    release(dev, {**OLD, "start.bat": bat, **{n: read(n) for n in ("fogtranslate/update.py", "fogtranslate/deps.py")}}, "1")
    git(tmp_path, "clone", "-c", "core.autocrlf=true", str(origin), str(user))
    git(user, "config", "protocol.allow", "never")
    git(user, "config", "protocol.file.allow", "always")
    (dev / "gone.py").unlink()
    release(dev, {**NEW, "start.bat": bat.replace("@echo off\n", "@echo off\nrem new new new\n", 1)}, "2")
    (user / ".venv").mkdir()
    return user


def state(user):
    """Everything that has to be as before: branch, commit, index, every file that is not ignored."""
    return (git(user, "symbolic-ref", "-q", "HEAD", check=False).stdout, head(user), git(user, "ls-files", "-s").stdout,
            git(user, "status", "--porcelain").stdout,
            {str(p.relative_to(user)): p.read_bytes() for p in user.rglob("*")
             if p.is_file() and not {".git", ".venv", "__pycache__"} & set(p.relative_to(user).parts)})


def looked(folder):
    c = up.check(str(folder))
    assert c.state == "behind", c
    return c


def not_offered(folder, state):
    """The look says why there is no offer; the click that still came with that commit has to change nothing either."""
    c = up.check(str(folder))
    assert (c.state, c.commit) == (state, ""), c
    return up.Check("behind", commit=git(folder, "rev-parse", "refs/remotes/origin/main").stdout.strip(), detail=c.detail)


def apply(folder, c):
    return up.apply(str(folder), c.commit)


# ------------------------------------------------------------------ the checked commit or nothing
def test_the_checked_commit_is_installed(folder):
    c = looked(folder)
    assert c.behind == 1 and c.commit == head(folder.parent / "dev")
    assert apply(folder, c).state == "done"
    assert head(folder) == c.commit and git(folder, "status", "--porcelain").stdout == ""
    assert up.check(str(folder)).state == "current"


def _own_commit(user):
    write(user / "own.py", "mine = 3\n")
    git(user, "commit", "-am", "mine")


BETWEEN = {
    "another branch": (lambda user: git(user, "checkout", "-b", "mine"), "branch"),
    "no branch": (lambda user: git(user, "checkout", "--detach"), "branch"),
    "an own change": (lambda user: write(user / "own.py", "mine = 3\n"), "dirty"),
    "an own change, staged": (lambda user: (write(user / "own.py", "mine = 3\n"), git(user, "add", "-A")), "dirty"),
    "an own commit": (_own_commit, "ahead"),
}


@pytest.mark.parametrize("what", BETWEEN)
def test_a_folder_that_changed_between_the_two_clicks_is_left_alone(folder, what):
    c = looked(folder)
    act, reason = BETWEEN[what]
    act(folder)
    before = state(folder)
    r = apply(folder, c)
    assert (r.state, r.reason) == ("kept", reason) and state(folder) == before


def test_a_second_fetch_in_between_installs_nothing_that_was_not_checked(folder):
    c = looked(folder)
    third = release(folder.parent / "dev", {"aaa.py": "a = 3\n"}, "3")
    git(folder, "fetch", "origin")
    assert git(folder, "rev-parse", "origin/main").stdout.strip() == third
    assert apply(folder, c).state == "done" and head(folder) == c.commit != third
    assert looked(folder).commit == third


def test_a_commit_that_was_taken_back_in_between_is_not_installed(folder):
    c, dev = looked(folder), folder.parent / "dev"
    git(dev, "reset", "--hard", "HEAD~1")
    write(dev / "aaa.py", "a = 9\n")
    git(dev, "commit", "-am", "instead")
    git(dev, "push", "--force", "origin", "HEAD:main")
    git(folder, "fetch", "origin")
    before = state(folder)
    r = apply(folder, c)
    assert (r.state, r.reason) == ("kept", "moved") and state(folder) == before


@pytest.mark.parametrize("commit", ["", "main", "origin/main", "HEAD", "--abort", "0" * 40, None])
def test_only_a_full_id_of_a_commit_that_is_there_is_taken(folder, commit):
    looked(folder)
    before = state(folder)
    r = up.apply(str(folder), commit)
    assert (r.state, r.reason) == ("kept", "moved") and state(folder) == before


def test_the_program_began_before_someone_else_updated_the_folder(folder):
    """The files are the new ones already, the running program is not: starting again is right."""
    c = looked(folder)
    git(folder, "merge", "--ff-only", "origin/main")
    assert apply(folder, c).state == "done" and head(folder) == c.commit


@pytest.mark.parametrize("kind", ["tag", "branch"])
def test_a_tag_or_branch_with_the_name_of_the_remote_branch_does_not_stand_in_for_it(folder, kind):
    git(folder, kind, "origin/main", "HEAD")
    c = looked(folder)
    assert c.commit == head(folder.parent / "dev")
    assert apply(folder, c).state == "done" and head(folder) == c.commit


def test_a_tag_with_the_name_of_the_branch_does_not_hide_that_it_is_main(folder):
    """git says „heads/main“ then, when it is asked for the short name."""
    git(folder, "tag", "main", "HEAD")
    git(folder, "branch", "origin/main", "HEAD")
    assert git(folder, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() != "main"
    c = looked(folder)
    assert c.commit == head(folder.parent / "dev")
    assert apply(folder, c).state == "done" and head(folder) == c.commit
    assert git(folder, "symbolic-ref", "HEAD").stdout.strip() == "refs/heads/main"
    assert git(folder, "status", "--porcelain").stdout == "" and up.check(str(folder)).state == "current"


def test_no_branch_is_said_as_such_and_a_folder_git_cannot_read_is_not(folder):
    git(folder, "checkout", "--detach")
    assert up.check(str(folder)).state == "branch"
    write(folder / ".git" / "HEAD", "nothing git knows\n")
    assert up.check(str(folder)).state == "error"


def test_the_fetch_says_itself_where_the_branch_goes(folder):
    """Not left to remote.origin.fetch: the update would look at an old main for ever."""
    git(folder, "config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/elsewhere/main")
    assert looked(folder).commit == head(folder.parent / "dev")


# ------------------------------------------------------------------ a file of the user where the update brings one
IN_THE_WAY = {"a file": ("notes.log", "notes.log"), "a folder": ("notes.log", "notes.log/mine.txt"),
              "a file where a folder comes": ("notes.log/deep.py", "notes.log")}


@pytest.mark.parametrize("what", IN_THE_WAY)
def test_an_ignored_file_in_the_way_is_kept_and_said(folder, what):
    """git's merge writes over ignored files unless it is told not to."""
    comes, mine = IN_THE_WAY[what]
    release(folder.parent / "dev", {comes: "of the program\n"}, "3")
    write(folder / ".git" / "info" / "exclude", "*.log\n")
    write(folder / mine, "MINE\n")
    before = state(folder)
    c = not_offered(folder, "in the way")
    r = apply(folder, c)
    assert c.detail == "notes.log" and (folder / mine).read_text() == "MINE\n" and state(folder) == before
    assert (r.state, r.reason, r.detail) == ("kept", "in the way", "notes.log")
    assert not (folder / ".git" / up.NOTE_FILE).exists() and not (folder / ".git" / "index.lock").exists()
    (folder / "notes.log").rename(folder.parent / "away")
    assert apply(folder, looked(folder)).state == "done"


@pytest.mark.parametrize("ignored", [True, False])
@pytest.mark.parametrize("text", [b"", b"n", b"n = 2\r\n", b"MINE"])
def test_with_a_file_in_the_way_the_update_is_not_begun_at_all(folder, monkeypatch, text, ignored):
    """git is not left to find out, and nobody reads the file: it may be of any size."""
    if ignored:
        write(folder / ".git" / "info" / "exclude", "new/\n")
    (folder / "new").mkdir()
    (folder / "new" / "deep.py").write_bytes(text)
    before, asked, real = state(folder), [], up._run
    monkeypatch.setattr(up, "_run", lambda root, *a, **kw: asked.append(a[0]) or real(root, *a, **kw))
    r = apply(folder, not_offered(folder, "in the way"))
    assert (r.state, r.reason, r.detail) == ("kept", "in the way", "new/deep.py") and state(folder) == before
    assert not {"merge", "cat-file", "hash-object"} & set(asked) and not (folder / ".git" / up.NOTE_FILE).exists()


@pytest.mark.parametrize("old, new", [("thing/a.py", "thing"), ("thing", "thing/a.py")])
def test_a_folder_of_the_program_that_becomes_a_file_is_not_in_the_way(folder, old, new):
    dev = folder.parent / "dev"
    release(dev, {old: "old\n"}, "3")
    assert apply(folder, looked(folder)).state == "done"
    (dev / old).unlink()
    if old != "thing":
        (dev / "thing").rmdir()
    release(dev, {new: "new\n"}, "4")
    assert apply(folder, looked(folder)).state == "done" and (folder / new).read_text() == "new\n"
    assert git(folder, "status", "--porcelain").stdout == ""


# ------------------------------------------------------------------ a lock left behind (or another git at work)
LOCKS = ["index.lock", "HEAD.lock", "refs/heads/main.lock", "ORIG_HEAD.lock"]


@pytest.mark.parametrize("name", LOCKS)
def test_with_a_lock_there_the_update_is_not_begun_and_the_lock_is_named(folder, monkeypatch, name):
    """git ended while it moved HEAD leaves one of these: every update after it would be written and taken back again."""
    lock = folder / ".git" / name
    c = looked(folder)
    lock.write_bytes(b"")
    before, asked, real = state(folder), [], up._run
    with monkeypatch.context() as m:
        m.setattr(up, "_run", lambda root, *a, **kw: asked.append(a[0]) or real(root, *a, **kw))
        for _ in range(2):
            r = apply(folder, c)
            assert (r.state, r.reason, r.detail) == ("kept", "git", name) and up.other_git(str(folder)) == name
    assert "merge" not in asked and not (folder / ".git" / up.NOTE_FILE).exists()
    assert state(folder) == before and lock.read_bytes() == b""        # never deleted: it may be another git's
    lock.unlink()
    assert not up.other_git(str(folder)) and apply(folder, looked(folder)).state == "done"


@pytest.mark.parametrize("name", LOCKS[1:])
def test_a_lock_that_comes_only_with_the_merge_is_named_too(folder, monkeypatch, name):
    lock, real, before = folder / ".git" / name, up._run_merge, state(folder)
    monkeypatch.setattr(up, "_run_merge", lambda *a: lock.write_bytes(b"") or real(*a))
    r = apply(folder, looked(folder))
    assert (r.state, r.reason, r.detail) == ("kept", "git", name) and lock.read_bytes() == b""
    assert state(folder) == before and not (folder / ".git" / up.NOTE_FILE).exists()


def test_a_lock_the_fetch_stops_at_is_not_told_as_no_connection(folder):
    lock = folder / ".git" / "refs" / "remotes" / "origin" / "main.lock"
    lock.write_bytes(b"")
    c = up.check(str(folder))
    assert (c.state, c.detail) == ("git", "refs/remotes/origin/main.lock") and lock.exists()
    lock.unlink()
    c = looked(folder)
    lock.write_bytes(b"")
    assert up.check(str(folder)).state == "behind"                     # nothing new to fetch: it is in nobody's way
    assert apply(folder, c).state == "done" and lock.exists()


def test_no_connection_is_still_no_connection(folder):
    git(folder, "remote", "set-url", "origin", str(folder.parent / "nowhere"))
    assert up.check(str(folder)).state == "error"


# ------------------------------------------------------------------ what could not be taken back is not begun
def arrive(dev, name: bytes, mode="100644"):
    """A commit on main with ``name`` – any bytes, any kind of entry: made without a folder, no Windows could write it."""
    def ask(*args, data=b""):
        return subprocess.run(["git", *args], cwd=dev, input=data, check=True, capture_output=True,
                              env=dict(_alone(os.environ), GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                                       GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")).stdout

    def tree(entries, kind, of, at):
        return ask("mktree", "-z", "--missing", data=entries + b"%s %s %s\t%s\0" % (kind, of, at.strip(), last.pop()))
    last = name.split(b"/")
    commit = mode == "160000"
    made = head(dev).encode() if commit else ask("hash-object", "-w", "--stdin", data=b"aaa.py")
    kind, of = mode.encode(), b"commit" if commit else b"blob"
    while len(last) > 1:
        made, kind, of = tree(b"", kind, of, made), b"040000", b"tree"
    made = tree(ask("ls-tree", "-z", "HEAD"), kind, of, made)
    ask("push", "origin", ask("commit-tree", made.decode().strip(), "-p", "HEAD", "-m", "odd").decode().strip()
        + ":refs/heads/main")


ODD = {"a drive": b"x:foo.py", "a stream": b"odd/a:b.py", "a backslash": b"odd\\b.py", "a device": b"odd/aux.py",
       "a device alone": b"COM1", "a dot at the end": b"odd./b.py", "a space at the end": b"odd ", "a question mark": b"a?.py",
       "a line end": b"a\rb.py", "no UTF-8": b"odd/\xff.py"}
APART = ("import sys; from fogtranslate import update as up; real = up._write_note\n"
         "up._write_note = lambda *a: print('began', end=' ') or real(*a)\n"
         "print(up.apply(sys.argv[1], sys.argv[2]).state)\n")


@pytest.mark.parametrize("what", [*ODD, "a link", "a submodule"])
def test_an_update_with_a_file_that_cannot_be_here_is_not_begun(folder, what):
    """In a process of its own: the look at the folders of „x:foo.py“ never came to its end."""
    mode = {"a link": "120000", "a submodule": "160000"}.get(what, "100644")
    arrive(folder.parent / "dev", ODD.get(what, b"odd/entry"), mode)
    c, before = not_offered(folder, "unfit"), state(folder)
    out = subprocess.run([sys.executable, "-c", APART, str(folder), c.commit], cwd=ROOT, capture_output=True, text=True,
                         timeout=60)
    assert out.stdout.strip() == "kept", out.stdout + out.stderr
    assert state(folder) == before and not (folder / ".git" / up.NOTE_FILE).exists()


def lists(dev, files):
    """A commit on main with just these files more than HEAD of ``dev`` – names Windows takes for one stay two."""
    env = {"GIT_INDEX_FILE": str(dev / ".git" / "other-index")}
    git(dev, "read-tree", "HEAD", **env)
    for name, text in files.items():
        write(dev.parent / "content", text)
        made = git(dev, "hash-object", "-w", str(dev.parent / "content")).stdout.strip()
        git(dev, "-c", "core.ignorecase=false", "update-index", "--add", "--cacheinfo", "100644,%s,%s" % (made, name), **env)
    tree = git(dev, "write-tree", **env).stdout.strip()
    commit = git(dev, "commit-tree", tree, "-p", "origin/main", "-m", "names").stdout.strip()
    git(dev, "push", "origin", commit + ":refs/heads/main")
    git(dev, "fetch", "origin")


SAME = {"two new files": {"Aa.txt": "1\n", "aa.txt": "2\n"}, "two new folders": {"dir/A.py": "1\n", "Dir/a.py": "2\n"},
        "one beside a file that stays": {"AAA.py": "1\n"}, "a file and a folder": {"qq": "1\n", "QQ/x": "2\n"}}


@pytest.mark.parametrize("what", SAME)
def test_an_update_with_names_that_are_one_here_is_not_begun(folder, what):
    """Of two such files only one can be in the folder: it would never be whole again. The next version may do without."""
    git(folder, "config", "core.ignorecase", "true")                   # as git sets it itself on Windows
    dev = folder.parent / "dev"
    lists(dev, SAME[what])
    before = state(folder)
    for _ in range(2):
        r = apply(folder, not_offered(folder, "unfit"))
        assert (r.state, r.reason) == ("kept", "error") and state(folder) == before
        assert any(name in r.detail for path in SAME[what] for name in (path, path.split("/")[0])), r.detail
        assert not (folder / ".git" / up.NOTE_FILE).exists()
    lists(dev, {})
    assert apply(folder, looked(folder)).state == "done" and git(folder, "status", "--porcelain").stdout == ""


def test_where_upper_and_lower_case_count_such_names_are_two(folder):
    git(folder, "config", "core.ignorecase", "false")
    lists(folder.parent / "dev", SAME["two new files"])
    assert not up._same_names(str(folder), looked(folder).commit)


def test_a_file_that_only_changes_to_upper_case_is_installed(folder):
    dev = folder.parent / "dev"
    git(dev, "mv", "own.py", "Own.py")
    release(dev, {}, "3")
    assert apply(folder, looked(folder)).state == "done" and git(folder, "status", "--porcelain").stdout == ""
    assert up.check(str(folder)).state == "current" and (folder / "Own.py").read_text() == "o = 1\n"


@pytest.mark.parametrize("name", [".git.example", "config/.git.example", "git~1.txt", ".gitignore", "a/.github/x"])
def test_a_name_that_only_begins_like_gits_folder_is_a_name(tmp_path, name):
    assert up._ours(str(tmp_path), name)


@pytest.mark.parametrize("name", [".git", ".GIT", ".git ", ".git.", "git~1", "GIT~1", "a/.git/x", ".git/config", "con",
                                  "con.txt", "CON .txt", "nul", "aux.tar.gz", "CONIN$", "com1.py"])
def test_gits_folder_and_a_device_are_no_names(tmp_path, name):
    assert not up._ours(str(tmp_path), name)


# ------------------------------------------------------------------ a look changes nothing, not even git's index
def test_looking_never_writes_the_index(folder):
    """A git that is ended while it does leaves an index.lock that nobody can tell from another program's."""
    index = folder / ".git" / "index"
    os.utime(folder / "own.py", (1_600_000_000,) * 2)          # saved again as it was: „git status“ would note the time
    before = index.read_bytes()
    c = looked(folder)
    assert up._clean(str(folder)) and index.read_bytes() == before
    assert up._problem(str(folder), c.commit) == "" and index.read_bytes() == before
    assert apply(folder, c).state == "done"
