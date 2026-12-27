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


def apply(folder, c):
    if not hasattr(c, "commit"):                             # before FTR-0012: whatever origin/main is by now, True/False
        from types import SimpleNamespace
        done = up.apply(str(folder))
        return SimpleNamespace(state="done" if done else "kept", reason="")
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
