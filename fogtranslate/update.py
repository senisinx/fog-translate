"""Updates – only when the user clicks.

* Installed with ``git clone``: ``git fetch`` of ``main`` from GitHub, then a fast-forward only (never with own
  changes, another branch or own commits) and a restart through ``start.bat``, which installs changed packages
  (``deps.py``). FTR-0012: ``check`` names the commit it looked at; ``apply`` looks at everything again and takes that
  commit or nothing – hours may lie between the two clicks. An update that breaks off is taken back (.git holds a note
  until the folder is whole again); where that does not work, it is said and nothing starts from two versions.
* Installed from a ZIP: reads the version from GitHub (``raw.githubusercontent.com``) and offers the download page.
Nothing is sent about the user; no account, no token.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass

try:
    from . import __version__
except ImportError:                                      # as REPAIR_FILE there is no package, and a repair needs no
    if __name__ != "__main__":                           # version; the program does: its start says that it is missing
        raise
    __version__ = ""

REPO_URL = "https://github.com/senisinx/fog-translate"
RELEASES_URL = REPO_URL + "/releases/latest"
VERSION_URL = "https://raw.githubusercontent.com/senisinx/fog-translate/main/fogtranslate/__init__.py"
BRANCH = "main"
REMOTE = "refs/remotes/origin/" + BRANCH               # in full: a tag or branch named "origin/main" would stand in for it
# 0.9.4 (user: the old account name should disappear everywhere): clones made before the GitHub account was renamed
# fetch through GitHub's redirect from the old name, which would end if someone took that name. Exactly those origin
# addresses are moved to the new one before the fetch; a fork or any other address is left alone.
OLD_OWNER = "sarujansa"                                # the account's name before 0.9.3 – the only place left
OLD_ORIGIN = re.compile(r"(?i)^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                        + OLD_OWNER + r"/fog-translate(?:\.git)?/?$")
GIT_TIMEOUT_S = 60
# The merge only writes files that are here already: nothing to wait for but the disk and the virus scanner, and breaking
# it off halfway is the worst outcome – so far beyond any slow disk; it only ends a git that hangs.
MERGE_TIMEOUT_S = 600
END_WAIT_S = 5                                         # for a git that was ended to let go of its output
GIT_WAIT_S = 10                                        # for a git that outlived its updater to come to its end
# all in .git: deleting .venv, the usual first aid, does not lose them
NOTE_FILE = "fogtranslate-update.json"                 # start.bat looks for this name too
REPAIR_FILE = "fogtranslate-repair.py"                 # this file, for start.bat: the one in the folder may be damaged
LOCK_FILE = "fogtranslate.lock"                        # one update, repair or pip at a time (deps.py; ZIP: in .venv)
OWN_INDEX = "fogtranslate-index"                       # the index git's merge works on meanwhile
RUN_FILE = "fogtranslate-git.run"                      # held open by the git of the merge for as long as it runs
# what git locks when it writes its index and moves HEAD; ended just then, it leaves the file, and every later try stops there
LOCKS = ("index.lock", "HEAD.lock", "refs/heads/%s.lock" % BRANCH, "ORIG_HEAD.lock")
FETCH_LOCK = REMOTE + ".lock"
MARK = b"Fog Translate update\n"                       # what .git/index.lock says meanwhile (git's own never say that)
ELSEWHERE = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE")
MAX_BYTES = 64 * 1024
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0        # CREATE_NO_WINDOW
# no name for a file on Windows (a drive, a stream, a device, …), or git's own folder
NO_NAME = re.compile(r'''(?ix) ^$ | [\x00-\x1f\\:*?"<>|] | [.\ ]$
    | ^(?: \.git | git~1 )$ | ^(?: con | prn | aux | nul | conin\$ | conout\$ | (?:com|lpt)[0-9¹²³] )(?:\ *\..*)?$''')
FULL_ID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


@dataclass
class Check:
    state: str              # current | behind | ahead | dirty | branch | newer (ZIP) | busy | broken | error |
                            # git (``detail``: the lock in .git the fetch, or an update, would stop at) |
                            # in the way | unfit (there is an update, but not for this folder: ``detail``)
    behind: int = 0
    remote_version: str = ""
    detail: str = ""
    commit: str = ""        # behind: the commit of main an update would bring – for ``apply``


@dataclass
class Applied:
    state: str              # done | kept (the version that was there, whole) | broken (nobody knows: start nothing)
    reason: str = ""        # branch | dirty | ahead | moved (look again) | busy | running |
                            # git (another one works, or did: ``detail`` is its lock in .git) |
                            # in the way (``detail``: a file or folder of the user) | error
    detail: str = ""


def version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def frozen() -> bool:
    """The installed .exe (PyInstaller) – updated by downloading the new setup from the release page."""
    return bool(getattr(sys, "frozen", False))


def download_page() -> str:
    return RELEASES_URL if frozen() else REPO_URL


def is_git_checkout(root: str = ROOT) -> bool:
    if frozen():
        return False
    return os.path.isdir(os.path.join(root, ".git")) and shutil.which("git") is not None


def _end_tree(pid: int) -> None:
    """Windows: the process and all it started. Before the process itself ends: it is the way to the others."""
    import ctypes
    place = ctypes.create_unicode_buffer(260)
    ctypes.WinDLL("kernel32").GetSystemDirectoryW(place, 260)        # not from the environment
    try:
        subprocess.run([os.path.join(place.value, "taskkill.exe"), "/T", "/F", "/PID", str(pid)], timeout=10,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        pass


def _caught(args: list, timeout: float, data=None, stdin=None, **kw):
    """``subprocess.run`` with its output caught, whose time limit holds on Windows too (as in Fog Scout): cmd\\git.exe only
    starts the real git, and ``run`` ends the first and then waits without a limit for the output the others hold open."""
    if sys.platform != "win32":
        given = {"stdin": stdin} if data is None else {"input": data}
        return subprocess.run(args, capture_output=True, timeout=timeout, **given, **kw)
    p = subprocess.Popen(args, stdin=stdin if data is None else subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, creationflags=_NO_WINDOW, **kw)
    try:
        out, err = p.communicate(data, timeout=timeout)
    except BaseException as e:
        if isinstance(e, subprocess.TimeoutExpired):
            _end_tree(p.pid)
        p.kill()
        try:
            p.communicate(timeout=END_WAIT_S)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass                                         # one of them lives on: its output is no longer waited for
        raise
    return subprocess.CompletedProcess(args, p.returncode, out, err)


def _run(root: str, *args: str, timeout: float = GIT_TIMEOUT_S, raw: bool = False, index: str = "", stdin=None,
         rules: str = "", data: bytes | None = None):
    """(exit code, what git said); ``raw``: its output as the bytes it is, for the content of a file; ``index``: the file
    to work on instead of .git/index (its lock is then beside that one); ``rules``: the commit whose .gitattributes count
    instead of those in the folder – and nothing git does not have is fetched; ``data``: what git gets to read."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in ELSEWHERE}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"          # a mere look does not write the index: ended there it would leave a lock
    if index:
        env["GIT_INDEX_FILE"] = os.path.abspath(index)
    if rules:
        env["GIT_ATTR_SOURCE"] = rules
        env["GIT_NO_LAZY_FETCH"] = "1"       # a clone without all contents would go to the network for one, also at a start
    text = {} if raw else {"text": True, "encoding": "utf-8", "errors": "replace"}
    try:
        out = _caught(["git", "-c", "core.hooksPath=", "-c", "checkout.workers=1", "-C", root, *args], timeout, data,
                      stdin, env=env, **text)            # one writer: ``_half_written`` goes by the order
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)
    if raw:
        return out.returncode, out.stdout
    return out.returncode, (out.stdout if out.returncode == 0 else out.stderr or out.stdout).strip()


def _git(root: str, *args: str) -> str:
    code, out = _run(root, *args)
    if code != 0:
        raise RuntimeError(out.splitlines()[-1:] or ["git"])
    return out


def _on_main(git) -> bool:
    """By the full name: the short one of git is "heads/main" as soon as there is a tag "main" too."""
    try:
        return git("symbolic-ref", "--quiet", "HEAD") == "refs/heads/" + BRANCH
    except RuntimeError:
        git("rev-parse", "HEAD")                         # no branch checked out – or git cannot read the folder: an error
        return False


def check(root: str = ROOT, git=None, fetch_version=None) -> Check:
    """What an update would do now (network: one git fetch, or one small HTTPS read)."""
    fits = git is None
    if fits:
        if not is_git_checkout(root):
            return _check_zip(fetch_version)
        left = repair(root, 2)                          # before "dirty": half an update is not the user's change
        if left:
            return Check(left)
        git = lambda *a: _git(root, *a)                 # noqa: E731
    try:
        if not _on_main(git):
            return Check("branch")
        if git("status", "--porcelain", "--untracked-files=no"):
            return Check("dirty")
        move_origin(git)
        try:
            git("fetch", "--quiet", "origin", "+refs/heads/%s:%s" % (BRANCH, REMOTE))
        except RuntimeError:
            if os.path.lexists(_in_git(root, FETCH_LOCK)):
                return Check("git", detail=FETCH_LOCK)
            raise
        commit = git("rev-parse", "--verify", "--quiet", REMOTE + "^{commit}")
        if not FULL_ID.fullmatch(commit):
            return Check("error", detail="commit")
        ahead = int(git("rev-list", "--count", commit + "..HEAD") or 0)
        behind = int(git("rev-list", "--count", "HEAD.." + commit) or 0)
        if fits and behind and not ahead:                # what would not be installed is not offered
            why, detail, _files = _obstacle(root, "HEAD", commit)
            if why:
                return Check("unfit" if why == "error" else why, detail=detail)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as e:
        return Check("error", detail=type(e).__name__)
    if ahead:
        return Check("ahead")
    return Check("behind", behind, commit=commit) if behind else Check("current")


def move_origin(git) -> bool:
    """Point origin from the old account to REPO_URL (only .git/config changes). True if moved."""
    try:
        url = git("config", "--local", "--get", "remote.origin.url")      # as stored, no insteadOf applied
        if not OLD_ORIGIN.match(url.strip()):
            return False
        git("remote", "set-url", "origin", REPO_URL + ".git")
        return True
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False


def _problem(root: str, commit: str) -> str:
    """Why ``commit`` cannot be installed here now ("" = it can): what ``check`` looked at, once more."""
    if not FULL_ID.fullmatch(commit or ""):
        return "moved"
    if not _on_main(lambda *a: _git(root, *a)):
        return "branch"
    if _git(root, "status", "--porcelain", "--untracked-files=no"):
        return "dirty"
    try:                                                 # still what main on GitHub was at the last fetch, or before it
        _git(root, "merge-base", "--is-ancestor", commit, REMOTE)
    except RuntimeError:
        return "moved"
    if int(_git(root, "rev-list", "--count", commit + "..HEAD") or 0):
        return "ahead"
    return ""


# ------------------------------------------------------------------ FTR-0012: whole, or taken back (as in Fog Scout)
# git writes the files of the new version one after the other and only then moves HEAD: when it cannot write one (another
# program has it open) or is ended, the folder holds two versions. So a note says from before the merge until the folder is
# checked which versions are involved. Taken back is only what the update itself did: a file with exactly the content of
# the new version, or one that is missing although the folder was clean right before. A file with only the beginning of the
# new content (or empty) may be what git was writing when it was ended, or somebody's own: that it is git's, the order says
# (``_half_written``); else it stays. No "reset --hard", no "clean": whatever else is there may be the user's.
#
# git locks its index with .git/index.lock, and an ended git leaves the file behind. Whose it is, neither its age nor its
# time can say (a "git commit" with its editor open holds it for hours). So the update makes that file itself, with MARK in
# it, and git's merge works on a copy of the index. A lock with MARK is ours for certain; any other one stays.
def _in_git(root: str, name: str) -> str:
    return os.path.join(root, ".git", name)


def one_at_a_time(root: str, wait: float = 0.0, waiting=None, place: str = ""):
    """The open lock file (closing it, or the end of the process however it comes, gives it back), or None when another
    one kept it for ``wait`` seconds; ``waiting()`` is called once before the first pause. In .venv for a folder without
    .git (ZIP: only deps.py needs it there), or in ``place``. OSError: there can be no such file."""
    place = place or ".git" if os.path.isdir(os.path.join(root, ".git")) else ".venv"
    fh = open(os.path.join(root, place, LOCK_FILE), "a+b")
    end = time.monotonic() + wait
    while True:
        try:
            if sys.platform == "win32":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except OSError:
            if time.monotonic() >= end:
                fh.close()
                return None
        if waiting:
            waiting()
            waiting = None
        time.sleep(0.2)


def pending(root: str = ROOT) -> bool:
    """An update has begun here and nobody has said yet that the folder is whole."""
    return os.path.lexists(_in_git(root, NOTE_FILE))


def start_waits(root: str = ROOT, wait: float = 60.0) -> str:
    """For the start of the program itself, before it loads its files: "" = go on; else an update was at it – "again": it
    is through, start anew with its files; "busy": it still is; "broken": it broke off (start.bat takes it back)."""
    if frozen() or not pending(root):
        return ""
    try:
        lock = one_at_a_time(root, wait)
    except OSError:
        return "broken" if pending(root) else "again"
    if lock is None:
        return "busy"
    with lock:
        return "broken" if pending(root) else "again"


def _fresh(path: str):
    """A file of ours to write, always a new one: one that is there may be another name of somebody's file."""
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    return open(path, "xb")


def _on_disk(path: str, data: bytes) -> None:
    """A file of ours with this content, on the disk before anything that follows."""
    with _fresh(path) as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def _patiently(act, still=None) -> bool:
    """``act()``, a few times: a virus scanner holds a file just written for a moment. ``still()`` is asked before every
    try whether it is the thing to act on: somebody may have saved it, or taken the lock, during the pause."""
    for pause in (0.1, 0.3, 0.6, 1, 0):
        try:
            if still and not still():
                return False
            act()
            return True
        except FileNotFoundError:
            return False
        except OSError:
            time.sleep(pause)
    return False


def _write_note(root: str, note: dict) -> bool:
    """The note – and before it this very file beside it: it loads nothing of the program, so it can put back a damaged
    __init__.py or update.py too (start.bat takes it when there is a note)."""
    path = _in_git(root, NOTE_FILE)
    try:
        with open(os.path.abspath(__file__), "rb") as fh:
            _on_disk(_in_git(root, REPAIR_FILE), fh.read())
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(note, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(path + ".tmp", path)
        return True
    except OSError:
        return False


def _read_note(root: str):
    """What the note says; None: there is none; {}: there is one, but it cannot be used."""
    try:
        with open(_in_git(root, NOTE_FILE), encoding="utf-8") as fh:
            note = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}
    good = (isinstance(note, dict)
            and all(isinstance(note.get(k), str) and FULL_ID.fullmatch(note[k]) for k in ("old", "new"))
            and all(isinstance(note.get(k), list) and all(isinstance(x, str) for x in note[k]) for k in ("had", "no_dirs")))
    return note if good else {}


def _drop_note(root: str) -> bool:
    gone = _patiently(lambda: os.remove(_in_git(root, NOTE_FILE))) or not pending(root)
    if gone:
        _patiently(lambda: os.remove(_in_git(root, REPAIR_FILE)))
    return gone


def _clean(root: str) -> bool:
    """Files and index as in HEAD (files git does not know do not count). Not "diff": it writes the index all the same."""
    return _run(root, "status", "--porcelain", "--untracked-files=no") == (0, "")


def _at(root: str, commit: str) -> bool:
    return (_run(root, "symbolic-ref", "--quiet", "HEAD") == (0, "refs/heads/" + BRANCH)
            and _run(root, "rev-parse", "HEAD") == (0, commit))


def _changed_files(root: str, old: str, new: str):
    """[(path, its id in old, its id in new)] – "" where the version has no such file, "?" for a link or submodule; None:
    git could not say, or a name is no UTF-8 (as bytes: nothing in a name is taken for a line end or replaced)."""
    code, out = _run(root, "diff-tree", "-r", "-z", "--raw", "--no-abbrev", "--no-renames", old, new, raw=True)
    if code != 0:
        return None
    if not out:
        return []
    try:
        parts, files = out.decode("utf-8").split("\0"), []
    except UnicodeDecodeError:
        return None
    for info, path in zip(parts[::2], parts[1::2]):
        modes, ids = info.lstrip(":").split()[:2], info.split()[2:4]
        if len(ids) != 2 or not all(FULL_ID.fullmatch(i) for i in ids) or not path:
            return None
        if any(m not in ("000000", "100644", "100755") for m in modes):          # a link, a submodule: not ours to redo
            ids = ["?", "?"]
        files.append((path, *("" if not i.strip("0") else i for i in ids)))
    return files


def _parents(paths) -> set:
    """All folders the paths lie in."""
    return {path[:at] for path in paths for at, char in enumerate(path) if char == "/"}


def _new_dirs(files) -> set:
    """The folders the files only the new version has lie in."""
    return _parents(path for path, old_id, _new in files if not old_id)


def _in_the_way(root: str, files) -> list:
    """What is there although only the new version has a file or folder of that name: git's merge stops at it."""
    gone = {path for path, old_id, _new in files if old_id}                       # "Readme" may become "README",
    gone |= _parents(path for path, _old, new_id in files if not new_id)          # a folder of the program a file
    gone = {path.lower() for path in gone}
    there = [path for path, old_id, _new in files if not old_id and os.path.lexists(os.path.join(root, path))]
    there += [d for d in sorted(_new_dirs(files)) if os.path.lexists(os.path.join(root, d))
              and not os.path.isdir(os.path.join(root, d))]
    return [path for path in there if path.lower() not in gone]


def _same_names(root: str, commit: str) -> str:
    """Two names of the version ("" = none) that are one in this folder: they differ only in upper and lower case. Of the whole
    version, folders too: one of the two may be a file that stays as it is. Only one could be there – never whole again."""
    if _run(root, "config", "--type=bool", "--get", "core.ignorecase") != (0, "true"):
        return ""
    code, out = _run(root, "ls-tree", "-r", "-z", "--name-only", commit, raw=True)
    if code != 0:
        return "ls-tree"
    names, seen = [n for n in out.decode("utf-8", "surrogateescape").split("\0") if n], {}
    for name in sorted({*names, *_parents(names)}):
        other = seen.setdefault(name.lower(), name)
        if other != name:
            return "%r, %r" % (other, name)
    return ""


def _ours(root: str, path: str) -> bool:
    """``path`` lies in the program folder as written: not outside, not in .git, not behind a link or junction."""
    parts = path.split("/")
    if any(NO_NAME.search(p) for p in parts):
        return False
    here = os.path.join(os.path.realpath(root), *parts[:-1])
    real = os.path.realpath(os.path.join(root, *parts[:-1]))
    return os.path.normcase(real) == os.path.normcase(here)


def _read(root: str, path: str, most: int):
    """The bytes of the file as it is now, one more than ``most`` at the utmost; None = there is none. OSError: it cannot be
    read, is no file, or is not ours to touch."""
    full = os.path.join(root, path)
    if not _ours(root, path) or os.path.islink(full):
        raise OSError(path)
    if not os.path.lexists(full):
        return None
    if not os.path.isfile(full):
        raise OSError(path)
    try:
        with open(full, "rb") as fh:
            return fh.read(most + 1)
    except FileNotFoundError:
        return None


def _contents(root: str, commit: str, wanted) -> dict:
    """{path: its content in ``commit`` as git would write it here} for ``wanted``, [(path, id)], all from one git; {} when
    its answer is not exactly that (then each is asked for alone). The size it tells is the one before the line ends are
    changed, so a word nobody can know is asked for after each file, and git says that it has no such thing."""
    if not wanted:
        return {}
    word = secrets.token_hex(24)
    asked = "".join("%s %s\n%s%d -\n" % (known_id, path, word, i) for i, (path, known_id) in enumerate(wanted))
    code, out = _run(root, "cat-file", "--batch=%(objectname)", "--filters", raw=True, rules=commit, data=asked.encode())
    if code != 0:
        return {}
    found, at = {}, 0
    for i, (path, known_id) in enumerate(wanted):
        head, end = b"%s\n" % known_id.encode(), b"\n%s%d missing\n" % (word.encode(), i)
        stop = out.find(end, at + len(head))
        if not out.startswith(head, at) or stop < 0:
            return {}
        found[path], at = out[at + len(head):stop], stop + len(end)
    return found if at == len(out) else {}


def _known(root: str, note: dict, files) -> dict:
    """The contents of ``files`` in both versions, for ``_content``."""
    files = [f for f in files if "?" not in f[1:] and _ours(root, f[0])]
    return {what: _contents(root, note[what], [(f[0], f[i]) for f in files if f[i]]) for i, what in ((1, "old"), (2, "new"))}


def _content(root: str, note: dict, what: str, path: str, known: dict):
    """The file as git would write it for the version ``what``; None: git does not say."""
    if path in known.get(what, ()):
        return known[what][path]
    code, out = _run(root, "cat-file", "--filters", "%s:%s" % (note[what], path), raw=True, rules=note[what])
    return out if code == 0 else None


def _look(root: str, note: dict, path: str, old_id: str, new_id: str, known: dict):
    """(what is there, its bytes when it may be the update's) – all from one reading of the file: "old" | "new" (whole, by
    what git would write or, with other line ends, by its id) | "same" (whole, but it is the same in both) | "begun" (the
    first bytes of the new one, or none yet) | "zeros" (nothing else, as after a power cut: nobody's work; not where the
    update only deletes) | "gone" |
    "other" | "?" (nobody can say). Each version is compared by its own .gitattributes, whatever lies in the folder by now."""
    if not old_id and path in note["had"]:
        return "old", None                                   # there before the update: nobody reads it
    if "?" in (old_id, new_id) or not _ours(root, path):
        return "?", None
    if not os.path.lexists(os.path.join(root, path)):
        return "gone", None                                  # before git is asked for a content it may not have
    whole = {}
    for what, there in (("old", old_id), ("new", new_id)):
        out = _content(root, note, what, path, known) if there else None
        if out is not None:
            whole[what] = out
    other = "other" if len(whole) == bool(old_id) + bool(new_id) else "?"    # not compared with each: nobody can say
    most = 2 * max(map(len, whole.values()), default=0) + 1024               # with other line ends; more is another file
    try:
        data = _read(root, path, most)
    except OSError:
        return "?", None
    if data is None:
        return "gone", None
    if len(data) > most:
        return other, None
    fits = [what for what in whole if data == whole[what]]
    for what in () if fits else whole:
        code, out = _run(root, "hash-object", "--stdin", "--path=" + path, raw=True, rules=note[what], data=data)
        if code != 0:
            other = "?"
        elif out.strip().decode("ascii", "replace") == {"old": old_id, "new": new_id}[what]:
            fits.append(what)
    if fits:
        return ("same", None) if len(fits) == 2 or whole.get("old") == whole.get("new") else (fits[0], data)
    if new_id and data and not data.strip(b"\0") and other == "other":
        return "zeros", data
    return ("begun", data) if "new" in whole and whole["new"].startswith(data) else (other, None)


def _half_written(files, looks):
    """Which of ``files`` (in the order git works in) git was ended in, or None. It deletes first, then writes one after the
    other: all before that one is through, at least one file, and nothing behind it has begun. A file that is the "same" in
    both versions says nothing. Anything else leaves a doubt – also when git could not write one before it (held open) and
    was ended later: then it stays."""
    through = [what in ("new", "zeros") if new_id else what == "gone"
               for (_path, _old, new_id), (what, _data) in zip(files, looks)]
    waiting = [what in ("old", "same") or what == "gone" and not old_id
               for (_path, old_id, _new), (what, _data) in zip(files, looks)]
    for i, (what, _data) in enumerate(looks):
        before = [done for done, (other, _data) in zip(through[:i], looks) if other != "same"]
        if what == "begun" and before and all(before) and all(waiting[i + 1:]):
            return i
    return None


def _set(root: str, path: str, data: bytes, still, missing: bool = False) -> bool:
    """The file gets this content in one step, while ``still()``; ``missing``: only where there is none."""
    full, new_file = os.path.join(root, path), _in_git(root, OWN_INDEX + ".file")
    try:
        _on_disk(new_file, data)                             # the note goes after it
        os.makedirs(os.path.dirname(full), exist_ok=True)
    except OSError:
        return False
    # a missing one: rename never replaces a file on Windows
    done = _patiently(lambda: os.rename(new_file, full) if missing else os.replace(new_file, full), still)
    if not done:
        _patiently(lambda: os.remove(new_file))
    return done


def _put_back(root: str, note: dict, path: str, old_id: str, what: str, seen, known: dict) -> bool:
    """One file as the old version has it. False = it is not. ``what``, ``seen``: from ``_look``; it is looked at again before
    every try to change it."""
    if what in ("old", "same"):
        return True
    if what in ("begun", "other", "?"):                      # in doubt it stays; one only the new version has does no
        return not old_id                                    # harm: the old one is whole beside it
    full = os.path.join(root, path)

    def still():
        return _read(root, path, len(seen or b"")) == seen
    if not old_id:
        if what == "zeros" and len(seen) != len(_content(root, note, "new", path, known) or b""):
            return True                                      # git gives it another length: somebody else made it
        return what == "gone" or _patiently(lambda: os.remove(full), still)
    data = _content(root, note, "old", path, known)
    return data is not None and _set(root, path, data, still, what == "gone")


def _marked(root: str) -> bool:
    try:
        with open(_in_git(root, "index.lock"), "rb") as fh:
            return fh.read(len(MARK) + 1) == MARK
    except OSError:
        return False


def other_git(root: str = ROOT) -> str:
    """The lock in .git another git holds, or left behind ("" = none): it stays, only the user can know which."""
    for name in LOCKS:
        if os.path.lexists(_in_git(root, name)) and not (name == LOCKS[0] and _marked(root)):
            return name
    return ""


def _hold(root: str) -> bool:
    """git's lock on the index is ours now, or still is (an update that broke off); False: another git has it. Only with
    ``one_at_a_time`` held, so there is no second updater. The file appears whole or not at all, and never over one."""
    if _marked(root):
        return True
    new, lock = _in_git(root, OWN_INDEX + ".mark"), _in_git(root, "index.lock")
    try:
        with open(new, "wb") as fh:
            fh.write(MARK)
            fh.flush()
            os.fsync(fh.fileno())
        if sys.platform == "win32":
            os.rename(new, lock)                             # never replaces a file there
        else:
            os.link(new, lock)
    except OSError:
        pass
    try:
        os.remove(new)
    except OSError:
        pass
    return _marked(root)


def _let_go(root: str) -> None:
    if _marked(root):
        _patiently(lambda: os.remove(_in_git(root, "index.lock")), lambda: _marked(root))


def _run_merge(root: str, new: str):
    """git's merge on the copy of the index. It gets RUN_FILE as its input, which it never reads: Windows does not let
    anybody delete a file that is open, so ``_git_ended`` sees whether it – or the git behind cmd\\git.exe, which goes on
    when only that one is ended – still runs, even when this updater does not any more."""
    index = _in_git(root, OWN_INDEX)
    try:
        shutil.copy2(_in_git(root, "index"), index)          # with its time: git compares files with it
        with open(_in_git(root, RUN_FILE), "wb") as fh:
            if sys.platform != "win32":
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return _run(root, "merge", "--ff-only", "--quiet", "--no-overwrite-ignore", new,     # else over ignored files
                        timeout=MERGE_TIMEOUT_S, index=index, stdin=fh)
    except OSError as e:
        return 1, str(e)


def _git_ended(root: str) -> bool:
    """No git of a merge of ours runs any more. In doubt (the file cannot be deleted) it still does."""
    path, end = _in_git(root, RUN_FILE), time.monotonic() + GIT_WAIT_S
    while True:
        try:
            if sys.platform != "win32":
                import fcntl
                with open(path, "rb") as fh:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            os.remove(path)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            if time.monotonic() >= end:
                return False
        time.sleep(0.1)


def _take_index(root: str) -> bool:
    """The copy becomes the index (in one step, as git does it) – while it is locked by us, not by another git."""
    def act():
        with open(_in_git(root, OWN_INDEX), "r+b") as fh:
            os.fsync(fh.fileno())
        os.replace(_in_git(root, OWN_INDEX), _in_git(root, "index"))
    return _patiently(act, lambda: _marked(root))


def _settle(root: str, paths) -> bool:
    """What git wrote is on the disk, not only in Windows' memory: once the note is gone, nothing tells of a power cut. One
    that cannot be opened for writing (read-only, or held open for longer) is left out: else nothing would ever start."""
    left = [os.path.join(root, p) for p in paths] + [_in_git(root, name) for name in ("HEAD", "refs/heads/" + BRANCH)]
    for pause in (0.1, 0.3, 0.6, 1, 0):
        held = []
        for path in left:
            try:
                with open(path, "r+b") as fh:                # nothing is written: its time stays
                    os.fsync(fh.fileno())
            except FileNotFoundError:
                pass
            except PermissionError:
                held.append(path)
            except OSError:
                return False
        left = held
        if not left:
            break
        time.sleep(pause)
    return True


def _drop_index(root: str) -> None:
    """The copy and the lock beside it, which an ended git leaves behind."""
    for end in ("", ".lock"):
        _patiently(lambda: os.remove(_in_git(root, OWN_INDEX + end)))


def _index(root: str, *args) -> None:
    """git ``args`` on a copy of the index, which then takes its place: .git/index itself is locked, by us."""
    _drop_index(root)
    try:
        shutil.copy2(_in_git(root, "index"), _in_git(root, OWN_INDEX))
    except OSError:
        return
    if _run(root, *args, index=_in_git(root, OWN_INDEX))[0] == 0 or args[0] == "update-index":   # 1 there: a file differs
        _take_index(root)
    _drop_index(root)


def _restore(root: str, note: dict) -> bool:
    """Back to the old version of ``note``, with the index held: is the folder exactly that now?"""
    old, new = note["old"], note["new"]
    files = _changed_files(root, old, new) if _at(root, old) else None    # moved on or switched: not for us to turn back
    if files is None:
        return False
    files.sort(key=lambda f: (bool(f[2]), f[0].encode()))    # as git works: what goes, then what comes, by its name
    known = _known(root, note, files)
    looks = [_look(root, note, *f, known) for f in files]
    half = _half_written(files, looks)
    if half is not None:                                     # first of all: the others are what says that it is git's
        if not _put_back(root, note, *files[half][:2], "new", looks[half][1], known):
            return False
        looks[half] = ("old", None)
    done = [_put_back(root, note, path, old_id, *look, known) for (path, old_id, _new), look in zip(files, looks)]
    for name in sorted(_new_dirs(files) & set(note["no_dirs"]), key=len, reverse=True):
        if _ours(root, name + "/x"):
            try:
                os.rmdir(os.path.join(root, name))          # only an empty one
            except OSError:
                pass
    _index(root, "update-index", "-q", "--refresh")
    return False not in done and _clean(root) and _at(root, old)


def _untouched(root: str, note: dict) -> bool:
    """The folder is whole at the old version, and no new file came: git's merge had not begun to write, or all of it is taken
    back. By git's status, and by the files themselves: a file git was told not to look at (skip-worktree) is in no status.
    There an own content stays, and says nothing against it – what is, or may be, the update's does."""
    files = _changed_files(root, note["old"], note["new"]) if _at(root, note["old"]) else None
    known = _known(root, note, files or [])
    return (files is not None and _clean(root)
            and not any(os.path.lexists(os.path.join(root, p)) for p, old_id, _new in files
                        if not old_id and p not in note["had"])
            and all(_look(root, note, *f, known)[0] in ("old", "same", "other") for f in files if f[1]))


def _overlooked(root: str) -> dict:
    """{file git was told not to look at: "S" (skip-worktree) or a small letter (assume-unchanged)}"""
    code, out = _run(root, "ls-files", "-v", "-z", raw=True)
    lines = out.decode("utf-8", "surrogateescape").split("\0") if code == 0 else []
    return {x[2:]: x[:1] for x in lines if x[:1] == "S" or x[:1].islower()}


def _arrived(root: str, note: dict, held: bool) -> bool:
    """HEAD is the new version: are the files of the update as it has them? By their content – after a power cut a file may
    be nothing but zeros, with the size and time git remembers. Such a one is written again; any other content may be
    somebody's. Files the update has nothing to do with do not count."""
    every = _changed_files(root, note["old"], note["new"])
    if every is None:
        return False
    files = [f for f in every if f[2]]                       # one it deletes may stay – but not in the index
    known, note = _known(root, note, files), {**note, "had": []}               # what was there before is written by now
    for pause in (0.1, 0.3, 0.6, 1, 0):
        looks = {f[0]: _look(root, note, *f, known) for f in files}
        if "?" not in (what for what, _data in looks.values()):
            break
        time.sleep(pause)                                    # perhaps only held open right now
    else:
        return False                                         # the next time
    zeros = {path: seen for path, (what, seen) in looks.items() if what == "zeros"}
    for path, seen in zeros.items():
        data = _content(root, note, "new", path, known)
        if not held or data is None or not _set(root, path, data, lambda: _read(root, path, len(seen)) == seen):
            return False
    if zeros:
        _index(root, "update-index", "-q", "--refresh")
    strange = {path: what for path, (what, _data) in looks.items() if what not in ("new", "same", "zeros")}
    if strange:                                              # an own content git was told not to look at may stay, and in a
        told = _overlooked(root)                             # sparse checkout a file git leaves out may be missing
        sparse = "gone" if _run(root, "config", "--type=bool", "--get", "core.sparseCheckout") == (0, "true") else ""
        strange = {p for p, what in strange.items()
                   if not (p in told and what == "other" or told.get(p) == "S" and what == sparse)}
    if strange:
        if held and _clean(root):                            # else git, and the way out in the message, would never see it
            _index(root, "read-tree", "HEAD")
            _index(root, "update-index", "-q", "--refresh")
        return False
    code, out = _run(root, "diff-index", "--cached", "--name-only", "-z", "HEAD", raw=True)
    if code != 0 or out and {f[0] for f in every} & set(out.decode("utf-8", "surrogateescape").split("\0")):
        return False
    return _settle(root, looks)


def _finish_earlier(root: str) -> bool:
    """With ``one_at_a_time`` held: an update that never got to its end is taken back, or found to be whole. False = the
    folder is still not one version for certain."""
    note = _read_note(root)
    if note is None:
        if _marked(root) and _git_ended(root):               # it ended between its last two steps
            _drop_note(root)                                 # what lay beside it
            _let_go(root)
        return True
    if not _git_ended(root):                                 # nothing is touched under its hands, its lock least of all
        return False
    held = _hold(root)
    try:
        return _tidy(root, note, held) and _drop_note(root)
    finally:
        if held:
            _let_go(root)


def _tidy(root: str, note: dict, held: bool) -> bool:
    """``_finish_earlier`` with the index held – or not, when another git has it: then only looked at."""
    code, at = _run(root, "rev-parse", "HEAD")
    if code != 0 or not FULL_ID.fullmatch(at):
        return False
    if not note or at != note["old"]:
        if note and held and at == note["new"] and _run(root, "diff", "--cached", "--quiet", note["old"])[0] == 0:
            _index(root, "read-tree", at)                    # ended after the last file, before the index took its place
            _index(root, "update-index", "-q", "--refresh")
        return _arrived(root, note, held) if note and at == note["new"] else _clean(root)
    if held and _restore(root, note) or _untouched(root, note):
        return True
    # the user works on a branch of their own there
    return _run(root, "symbolic-ref", "--quiet", "HEAD") != (0, "refs/heads/" + BRANCH) and _clean(root)


def repair(root: str = ROOT, wait: float = 0.0, waiting=None) -> str:
    """Finish what an earlier update left: "" = the folder is whole (or there was nothing), "busy" = another one is at
    it right now, "broken" = it is not certain to be one version – nothing may start or be installed from it."""
    if not pending(root) and not _marked(root):
        return ""
    try:
        lock = one_at_a_time(root, wait, waiting)
    except OSError:
        return "broken" if pending(root) else ""
    if lock is None:
        return "busy"
    with lock:
        return "" if _finish_earlier(root) else "broken"


def _obstacle(root: str, old: str, commit: str):
    """(why the update from ``old`` cannot be installed here now, as ``Applied`` says it: reason, detail; its files) – ""
    = nothing is against it. Only looked at: for the offer, and once more before the update begins."""
    files = _changed_files(root, old, commit)
    if files is None:
        return "error", "diff-tree", []
    odd = [path for path, *ids in files if "?" in ids or not _ours(root, path)]
    if odd:                                              # could not be written, or not be taken back: not begun either
        return "error", "%r" % odd[0], files
    same = _same_names(root, commit)
    if same:
        return "error", same, files
    in_the_way = _in_the_way(root, files)
    if in_the_way:                                       # git would stop at it too – but only once there is a note
        return "in the way", in_the_way[0], files
    lock = other_git(root)                               # else all would be written, and taken back again
    return ("git" if lock else ""), lock, files


def _merge(root: str, commit: str) -> Applied:
    """Fast-forward to ``commit``. What counts is the folder afterwards, not what git says: whole at the new version =
    done; else back to the old one; else broken."""
    old = _git(root, "rev-parse", "HEAD")
    why, detail, files = _obstacle(root, old, commit)
    if why:
        return Applied("kept", why, detail)
    note = {"old": old, "new": commit,
            "had": [p for p, old_id, _new in files if not old_id and os.path.lexists(os.path.join(root, p))],
            "no_dirs": sorted(d for d in _new_dirs(files) if not os.path.lexists(os.path.join(root, d)))}
    if not _write_note(root, note):
        _drop_note(root)
        return Applied("kept", "error", NOTE_FILE)
    if not _hold(root):
        return Applied("kept" if _drop_note(root) else "broken", "git", other_git(root) or LOCKS[0])
    try:
        r = _merge_held(root, note)
        if (r.state, r.reason) == ("kept", "error"):
            in_the_way, lock = _in_the_way(root, files), other_git(root)           # it came meanwhile
            if in_the_way or lock:
                return Applied("kept", *(("in the way", in_the_way[0]) if in_the_way else ("git", lock)))
        return r
    finally:
        if not os.path.lexists(_in_git(root, RUN_FILE)):     # else its git still runs: the lock stays with it
            _let_go(root)


def _merge_held(root: str, note: dict) -> Applied:
    new = note["new"]
    problem = _problem(root, new)                            # nobody changes the index any more: the last look
    if not problem and not _at(root, note["old"]):
        problem = "moved"
    if problem:
        return Applied("kept" if _drop_note(root) else "broken", problem)
    _drop_index(root)
    _code, out = _run_merge(root, new)
    if not _git_ended(root):
        return Applied("broken", "running", out)
    if _run(root, "rev-parse", "HEAD") == (0, new):          # whatever the branch: the index belongs to this commit
        _take_index(root)
        if _at(root, new) and _arrived(root, note, True):
            return Applied("done" if _drop_note(root) else "broken")
    _drop_index(root)
    whole = _restore(root, note) or _untouched(root, note)
    return Applied("kept" if whole and _drop_note(root) else "broken", "error", out)


def apply(root: str, commit: str) -> Applied:
    """Fast-forward to ``commit``, the one ``check`` found – or the folder stays, or becomes again, what it was."""
    if not os.path.isdir(os.path.join(root, ".git")):        # a worktree: its index and locks lie elsewhere
        return Applied("kept", "error", ".git")
    try:
        lock = one_at_a_time(root, 2)
        if lock is None:
            return Applied("kept", "busy")
        with lock:
            if not _finish_earlier(root):
                return Applied("broken")
            problem = _problem(root, commit)
            if problem:
                return Applied("kept", problem)
            if _at(root, commit):                            # someone else brought it: only the start is missing
                return Applied("done")
            return _merge(root, commit)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as e:
        return Applied("broken" if pending(root) else "kept", "error", "%s: %s" % (type(e).__name__, e))


def _fetch_version_text() -> str:
    import urllib.request
    with urllib.request.urlopen(VERSION_URL, timeout=15) as r:        # fixed https host, read only
        return r.read(MAX_BYTES).decode("utf-8", "replace")


def _check_zip(fetch_version=None) -> Check:
    try:
        text = (fetch_version or _fetch_version_text)()
    except (OSError, ValueError) as e:
        return Check("error", detail=type(e).__name__)
    m = re.search(r'__version__\s*=\s*"([0-9][0-9.]*)"', text)
    if not m:
        return Check("error", detail="version")
    remote = m.group(1)
    if version_tuple(remote) > version_tuple(__version__):
        return Check("newer", remote_version=remote)
    return Check("current", remote_version=remote)


def restart(root: str = ROOT) -> bool:
    """Start the program again through start.bat (it installs changed packages first). Windows only."""
    bat = os.path.join(root, "start.bat")
    if sys.platform != "win32" or not os.path.isfile(bat):
        return False
    try:
        os.startfile(bat)                                # noqa: S606 – our own start.bat, absolute path
    except OSError:                                      # e.g. nothing may open .bat files here
        return False
    return True


def main(argv) -> int:
    """``--repair``: called by start.bat when an update broke off (NOTE_FILE is there), before anything else starts."""
    if argv != ["--repair"]:
        print("usage: python -m fogtranslate.update --repair")
        return 2
    left = repair(ROOT, 60, lambda: print("Another Fog Translate is updating this folder - waiting ...", flush=True))
    lock = left and other_git(ROOT)
    if lock:
        print("Another git program is working in this folder. Please end it first. "
              "If none is running: restart the PC, then delete .git\\%s." % lock.replace("/", "\\"))
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
