"""The license texts that go into the setup (folder ``licenses``) – used by ``fogtranslate.spec`` and the tests.

What a package brings itself is copied at build time from the installed package (``*.dist-info``); what it does not bring
lies in ``installer/licenses`` (``FIXED``). A packaged distribution without any text stops the build.
"""
from __future__ import annotations

import importlib.metadata
import os
import re
import sys

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "licenses")
FOLDER = "licenses"
_QT = ("LGPL-3.0.txt", "GPL-3.0.txt", "Qt-third-party.txt")
FIXED = {"pyside6-essentials": _QT, "shiboken6": _QT}       # their packages bring only the text of the paid Qt license
PYTHON = "Python-third-party.txt"
BUILD = ("pyinstaller", "pyinstaller-hooks-contrib")        # the start code of the .exe and the hooks run at its start
_TEXT = re.compile(r"(^|/)(licen[cs]es?|copying|notice|authors)\b[^/]*$|/licenses/", re.I)
_NOT_OURS = "LicenseRef-Qt-Commercial"


class Missing(Exception):
    """A part of the program without a license text."""


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def of_package(name: str) -> list[tuple[str, str]]:
    """[(path in the program folder, source file)] for one installed distribution; ``Missing`` when there is none."""
    out = [(FOLDER + "/" + n, os.path.join(HERE, n)) for n in FIXED.get(norm(name), ())]
    dist = importlib.metadata.distribution(name)
    for f in dist.files or []:
        path = str(f).replace("\\", "/")
        info, _, rest = path.partition(".dist-info/")
        if rest and "/" not in info and _TEXT.search("/" + rest) and _NOT_OURS not in rest:
            out.append(("%s/%s/%s" % (FOLDER, norm(name), rest.removeprefix("licenses/")), str(dist.locate_file(f))))
    out = [(to, src) for to, src in out if os.path.isfile(src) and os.path.getsize(src)]
    if not out:
        raise Missing(name)
    return out


def of_python(prefix: str = sys.base_prefix) -> list[tuple[str, str]]:
    """Python's own license (on Windows with OpenSSL, libffi, bzip2 …) and that of the code inside it."""
    lib = "python%d.%d" % sys.version_info[:2]
    for path in (os.path.join(prefix, "LICENSE.txt"), os.path.join(prefix, "lib", lib, "LICENSE.txt")):
        if os.path.isfile(path):
            return [(FOLDER + "/Python/LICENSE.txt", path), (FOLDER + "/" + PYTHON, os.path.join(HERE, PYTHON))]
    raise Missing("Python")


def packaged(*tocs) -> set[str]:
    """The distributions whose files PyInstaller put into the program (``a.pure``, ``a.binaries``, ``a.datas``)."""
    owner = {}
    for dist in importlib.metadata.distributions():
        for f in dist.files or []:
            owner[os.path.normcase(os.path.abspath(str(dist.locate_file(f))))] = norm(dist.metadata["Name"])
    paths = (os.path.normcase(os.path.abspath(entry[1])) for toc in tocs for entry in toc if entry[1])
    return {owner[p] for p in paths if p in owner}


def everything(names) -> list[tuple[str, str]]:
    """All texts for these distributions, Python and PyInstaller's parts, each once."""
    found = dict(of_python())
    for name in sorted({norm(n) for n in names} | set(BUILD)):
        found.update(of_package(name))
    return sorted(found.items())
