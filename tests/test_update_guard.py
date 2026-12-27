"""FTR-0012: tools/update_guard.py compares what the users have with what they would get, and is red for what an update that
breaks off could not take back. Real git, invented files; nothing goes out."""
import hashlib
import os
import shutil
import subprocess
import sys

import pytest

import test_update_git
from test_update_git import git, head, read, write

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import update_guard as guard  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
_own_git_world = test_update_git.own_git_world
OLD = {"a.py": "1\n", "own.py": "1\n", "dir/b.py": "1\n", ".gitattributes": "*.txt -text\n", "gone.py": "1\n", "x": "1\n"}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """An empty repository, and the current folder."""
    repo = tmp_path / "repo"
    git(tmp_path, "init", "-b", "main", str(repo))
    monkeypatch.chdir(repo)
    return repo


def commit(repo, files):
    """A commit of just these files, made without a folder: Windows could not hold some of them."""
    env = {"GIT_INDEX_FILE": str(repo / ".git" / "other-index")}
    git(repo, "read-tree", "--empty", **env)
    for name, text in files.items():
        mode, text = text if isinstance(text, tuple) else ("100644", text)
        write(repo / ".git" / "content", text)
        made = git(repo, "hash-object", "-w", "--no-filters", str(repo / ".git" / "content")).stdout.strip()
        git(repo, "-c", "core.ignorecase=false", "-c", "core.protectNTFS=false", "update-index", "--add", "--cacheinfo",
            "%s,%s,%s" % (mode, made, name), **env)
    return git(repo, "commit-tree", git(repo, "write-tree", **env).stdout.strip(), "-m", "x").stdout.strip()


def without(*names):
    return {n: t for n, t in OLD.items() if n not in names}


FINE = {"the same": OLD, "other contents, a new file, one gone": {**without("gone.py"), "a.py": "2\n", "new/c.py": "2\n"},
        "a name as long as it may be": {**OLD, "n" * 120: "2\n"}}
RED = {"other line ends": ({**OLD, ".gitattributes": "*.txt text\n"}, ".gitattributes"),
       "line ends in a folder": ({**OLD, "dir/.gitattributes": "* text\n"}, "dir/.gitattributes"),
       "no .gitattributes any more": (without(".gitattributes"), ".gitattributes"),
       "a file in other case": ({**without("own.py"), "Own.py": "1\n"}, "'Own.py', 'own.py'"),
       "a folder in other case": ({**without("dir/b.py"), "Dir/b.py": "1\n"}, "'Dir', 'dir'"),
       "two new files that are one": ({**OLD, "Aa.txt": "1\n", "aa.txt": "2\n"}, "'Aa.txt', 'aa.txt'"),
       "a new file and a folder that are one": ({**OLD, "qq": "1\n", "QQ/x": "2\n"}, "'QQ', 'qq'"),
       "a file becomes a folder": ({**without("x"), "x/y.py": "1\n"}, "'x'"),
       "a folder becomes a file": ({**without("dir/b.py"), "dir": "1\n"}, "'dir'"),
       "a link": ({**OLD, "docs/link": ("120000", "a.py")}, "'docs/link'"),
       "a file becomes a link": ({**OLD, "a.py": ("120000", "own.py")}, "'a.py'"),
       "a submodule": ({**OLD, "lib": ("160000", "1\n")}, "'lib'"),
       "a device": ({**OLD, "docs/aux.md": "1\n"}, "'docs/aux.md'"),
       "a folder no Windows can make": ({**OLD, "con/a.md": "1\n"}, "'con/a.md'"),
       "a name with a colon": ({**OLD, "docs/a:b.md": "1\n"}, "'docs/a:b.md'"),
       "a long name": ({**OLD, "n" * 121: "2\n"}, "120")}


@pytest.mark.parametrize("what", FINE)
def test_a_release_an_update_can_take_back_is_green(repo, capsys, what):
    assert guard.main([commit(repo, OLD), commit(repo, FINE[what])]) == 0
    assert "::error::" not in capsys.readouterr().out


@pytest.mark.parametrize("what", RED)
def test_a_release_an_update_could_not_take_back_is_red_and_says_which_file(repo, capsys, what):
    files, says = RED[what]
    assert guard.main([commit(repo, OLD), commit(repo, files)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out and all(line.startswith("::error::") for line in out) and any(says in line for line in out)


@pytest.mark.parametrize("odd", [("120000", "a.py"), ("160000", "1\n")])
def test_a_link_or_submodule_that_goes_is_red_too(repo, odd):
    """The updater does not touch a version it would have to make one for again."""
    assert guard.main([commit(repo, {**OLD, "odd": odd}), commit(repo, OLD)]) == 1


def test_a_name_that_is_no_utf_8_is_red_and_can_be_printed(capsys, monkeypatch):
    monkeypatch.setattr(guard, "files_of", lambda version: {"a.py": "1", **({"b\udcff.py": "2"} if version == "new" else {})})
    assert guard.main(["old", "new"]) == 1 and "'b\\udcff.py'" in capsys.readouterr().out


def test_the_rule_for_names_is_the_updaters_and_needs_nothing_installed(repo):
    """The step in tests.yml runs it as a script: only what Python brings itself (-S: no installed packages)."""
    from fogtranslate import update
    assert guard.NO_NAME is update.NO_NAME
    script = [sys.executable, "-S", "-B", os.path.join(ROOT, "tools", "update_guard.py"), commit(repo, OLD)]
    for new, code in ((OLD, 0), ({**OLD, "nul.txt": "1\n"}, 1)):
        p = subprocess.run([*script, commit(repo, new)], cwd=repo, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        assert p.returncode == code, p


def test_only_the_very_content_that_was_allowed_is(repo, monkeypatch, capsys):
    old, new = commit(repo, without(".gitattributes")), commit(repo, OLD)
    assert guard.main([old, new]) == 1
    monkeypatch.setattr(guard, "ALLOWED", {".gitattributes": guard.files_of(new)[".gitattributes"]})
    assert guard.main([old, new]) == 0
    assert guard.main([new, commit(repo, {**OLD, ".gitattributes": "* text\n"})]) == 1
    assert guard.main([new, old]) == 1                                          # nor is it to go again


def test_two_names_that_are_one_are_never_allowed(repo, monkeypatch):
    new = commit(repo, {**OLD, "Aa.txt": "1\n", "aa.txt": "2\n"})
    monkeypatch.setattr(guard, "ALLOWED", guard.files_of(new))
    assert guard.main([commit(repo, OLD), new]) == 1


def test_without_main_to_compare_with_it_is_red(repo, capsys):
    """tests.yml gets only the newest commit: a guard that then passes would always be green."""
    git(repo, "commit", "--allow-empty", "-m", "nothing in it")
    git(repo, "update-ref", "refs/heads/main", commit(repo, OLD))
    assert guard.main([]) == 1 and "refs/remotes/origin/main" in capsys.readouterr().out
    git(repo, "update-ref", "refs/remotes/origin/main", head(repo))
    assert guard.main([]) == 0
    git(repo, "update-ref", "refs/remotes/origin/main", commit(repo, {}))
    assert guard.main([]) == 1                                                  # no file at all: nothing to compare with


def test_the_allowed_attributes_are_those_of_this_folder():
    """Another .gitattributes needs a look at what an update does with it, and then its new id here."""
    text = read(".gitattributes").encode()
    assert guard.ALLOWED[".gitattributes"] == hashlib.sha1(b"blob %d\0" % len(text) + text).hexdigest()
