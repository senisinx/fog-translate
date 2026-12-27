"""What is new since a version (1.1): the lines of HISTORY.md, or HISTORY.<code>.md in the window's language, written
"- **Title 1.1** – one sentence for users", the newest first. After an update the window shows them until they are closed
(``MainWindow.news_after_start``), the release job puts them into the notes (tools/release_notes.py). Every new version
needs its line in all seven files (tests/test_whatsnew.py). Standard library only, no network: the release job has
nothing else."""
from __future__ import annotations

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # packaged: _internal, where the spec puts them
_LINE = re.compile(r"- \*\*(\S.*) (\d+(?:\.\d+){1,3})\*\* – (\S.*)")


def file_name(lang: str) -> str:
    return "HISTORY.md" if lang == "en" else "HISTORY.%s.md" % lang


def number(version: str) -> tuple:
    """"0.9.8" → (0, 9, 8), () for anything else."""
    return tuple(map(int, version.split("."))) if re.fullmatch(r"[0-9]+(\.[0-9]+)*", version) else ()


def entries(text: str) -> list:
    """[(version, title, sentence)] in the order of the file; a line of another form is left out."""
    return [(m[2], m[1], m[3]) for m in map(_LINE.fullmatch, text.splitlines()) if m]


def since(rows: list, seen: str, now: str) -> list:
    """The rows after version ``seen`` up to ``now``. A ``seen`` that is no version says nothing: []."""
    return [r for r in rows if number(seen) < number(r[0]) <= number(now)] if number(seen) else []


def read(lang: str, root: str = ROOT) -> list:
    with open(os.path.join(root, file_name(lang)), encoding="utf-8") as fh:
        return entries(fh.read())


def load(lang: str, seen: str, now: str, root: str = ROOT) -> list:
    """``since`` for the window; [] when the file is missing or damaged, None when it cannot be read just now (locked)."""
    try:
        return since(read(lang, root), seen, now)
    except (FileNotFoundError, ValueError):
        return []
    except OSError:
        return None
