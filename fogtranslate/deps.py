"""Called by start.bat before each start: reinstalls the packages when requirements.txt changed (after an
update). Standard library only. The SHA-256 of the installed requirements.txt is kept in .venv. FTR-0012: no two pips in
one .venv (a second start waits for the first), and none while the folder may hold two versions."""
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
    try:
        lock = update.one_at_a_time(ROOT, WAIT_S, lambda: print("Another start is at it - waiting ...", flush=True))
    except OSError:                      # no lock to be had: as before there was one
        lock = contextlib.nullcontext()
    if lock is None:
        print("Another start is still at it. Please try again later.")
        return 1
    with lock:
        if update.pending(ROOT):
            print("An update is not complete.")
            return 1
        return install() if needed() else 0


def install() -> int:
    print("Updating packages ...", flush=True)
    code = subprocess.call([sys.executable, "-m", "pip", "install", "--isolated", "--index-url",
                            "https://pypi.org/simple", "--require-hashes", "--only-binary=:all:", "-r", REQ])
    if code == 0:
        with open(STAMP, "w", encoding="ascii") as fh:
            fh.write(digest())
    return code


if __name__ == "__main__":
    sys.exit(main())
