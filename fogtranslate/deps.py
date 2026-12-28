"""Called by start.bat before each start: reinstalls the packages when requirements.txt changed (after an
update). Standard library only. The SHA-256 of the installed requirements.txt is kept in .venv. FTR-0012: no two pips in
one .venv (a second start waits for the first), and none while the folder may hold two versions – or where no lock can be
had for that."""
from __future__ import annotations

import contextlib
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQ = os.path.join(ROOT, "requirements.txt")
STAMP = os.path.join(ROOT, ".venv", "requirements.sha256")
WAIT_S = 900                             # for the packages of another start: a first installation loads some 100 MB
NO_PLACE = ("Es wurden keine Pakete installiert: In diesem Ordner kann nichts geschrieben werden.\n"
            "No packages were installed: nothing can be written in this folder.")


def digest(path: str = REQ) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def needed(req: str = REQ, stamp: str = STAMP) -> bool:
    try:
        with open(stamp, encoding="ascii") as fh:
            return fh.read().strip() != digest(req)
    except OSError:
        return True


def main() -> int:
    from . import update
    if not needed() and not update.pending(ROOT):
        return 0
    with contextlib.ExitStack() as held:
        for place in (".git", ".venv"):  # always in this order; pip writes in .venv, so that one there has to be
            if not os.path.isdir(os.path.join(ROOT, place)) and place == ".git":
                continue
            try:
                lock = update.one_at_a_time(ROOT, WAIT_S, lambda: print("Another start is at it - waiting ...", flush=True),
                                            place)
            except OSError:
                if place == ".git":
                    continue
                print(NO_PLACE)
                return 1
            if lock is None:
                print("Another start is still at it. Please try again later.")
                return 1
            held.enter_context(lock)
        if update.pending(ROOT):
            print("An update is not complete.")
            return 1
        return install() if needed() else 0


def install() -> int:
    from . import update
    new = STAMP + ".new"
    try:                                 # first of all: without it every start would install them again
        with update._fresh(new) as fh:
            fh.write(digest().encode("ascii"))
        if os.path.lexists(STAMP):
            os.remove(STAMP)
    except OSError:
        print(NO_PLACE)
        return 1
    print("Updating packages ...", flush=True)
    code = subprocess.call([sys.executable, "-m", "pip", "install", "--isolated", "--index-url",
                            "https://pypi.org/simple", "--require-hashes", "--only-binary=:all:", "-r", REQ])
    update._patiently(lambda: os.replace(new, STAMP) if code == 0 else os.remove(new))
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (AttributeError, ImportError, SyntaxError, TypeError) as e:   # update.py is of another version
        print("Die Programmdateien passen gerade nicht zusammen. Bitte gleich noch einmal starten.\n"
              "The program files do not fit together right now. Please start again in a moment. (%s)" % type(e).__name__)
        sys.exit(1)
