"""Makes the two collected license texts in ``installer/licenses`` – run again when PySide6 (Qt) or Python changes:

    python tools/license_texts.py FOLDER QT_VERSION PYTHON_VERSION

``FOLDER`` holds the sources of that version: ``qtbase``, ``qtsvg``, ``qtimageformats``, ``pyside`` (git tag v<Qt version>)
and ``py-license.rst`` (Doc/license.rst of CPython). Qt names the code of others in ``qt_attribution.json`` files, each
with its copyright and license text; PySide6's packages on PyPI contain none of them.
"""
import json
import os
import sys

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "installer", "licenses")
# not in the Windows package: other systems, Qt's own tests and tools, modules the program does not bring
ELSEWHERE = ("/wayland/", "/testlib/", "/testinternal/", "/android", "/wasm", "/gradle", "/cmake/", "/cocoa", "/xcb",
             "/forkfd", "/sqlite", "src/dbus", "/pixman", "/examples/", "/tests/")
ELSEWHERE_IDS = ("qeventdispatcher_cf",)
LINE = "=" * 78 + "\n"


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read().replace("\r\n", "\n").strip("\n") + "\n"


def _texts(folder, repo, entry):
    """The license files an entry names, else Qt's own copy of each license in its SPDX expression."""
    named = entry.get("LicenseFiles") or entry.get("LicenseFile") or []
    paths = [os.path.join(folder, n) for n in ([named] if isinstance(named, str) else named)]
    if not paths:
        ids = [w for w in entry["LicenseId"].replace("(", " ").replace(")", " ").split() if w not in ("AND", "OR", "WITH")]
        paths = [os.path.join(repo, "LICENSES", i + ".txt") for i in ids]
    if entry.get("CopyrightFile"):
        paths.append(os.path.join(folder, entry["CopyrightFile"]))
    return [_read(p) for p in paths]


def qt(source, version):
    parts = []
    for name in ("qtbase", "qtsvg", "qtimageformats", "pyside"):
        repo = os.path.join(source, name)
        for folder, dirs, files in os.walk(repo):
            dirs.sort()
            where = os.path.relpath(folder, source).replace("\\", "/")
            if "qt_attribution.json" not in files or any(x in "/" + where + "/" for x in ELSEWHERE):
                continue
            data = json.loads(_read(os.path.join(folder, "qt_attribution.json")), strict=False)
            for e in data if isinstance(data, list) else [data]:
                if e["Id"] in ELSEWHERE_IDS:
                    continue
                who = e.get("Copyright") or ""
                who = "\n".join(who) if isinstance(who, list) else who
                head = "%s %s\n%s\nLicense: %s\n\n%s\n" % (e["Name"], e.get("Version", ""), where,
                                                          e.get("LicenseId") or e.get("License"), who.strip())
                texts = _texts(folder, repo, e)
                if name == "pyside" and e["LicenseFile"].endswith(".h"):        # the text is a comment in the source
                    texts = [t.split("/*", 1)[1].split("*/", 1)[0].strip("\n") + "\n" for t in texts]
                parts.append(LINE + head.replace(" \n", "\n", 1) + "\n" + "\n".join(texts))
    intro = ("Code of others inside Qt %s and Qt for Python %s, as far as it can be in the libraries Fog Translate brings\n"
             "(Qt Core, Gui, Widgets, Network, Svg and their plugins for Windows). Collected from the files\n"
             "qt_attribution.json of the sources by tools/license_texts.py. Qt itself: LGPL-3.0.txt and GPL-3.0.txt.\n\n"
             % (version, version))
    return intro + "\n".join(parts), len(parts)


def python(source, version):
    text = _read(os.path.join(source, "py-license.rst"))
    start = text.index("Licenses and Acknowledgements for Incorporated Software")
    return ("Software of others inside Python %s, from its documentation (Doc/license.rst). Python's own license is in\n"
            "the folder Python.\n\n" % version) + text[start:]


def main(source, qt_version, python_version):
    text, count = qt(source, qt_version)
    for name, content in (("Qt-third-party.txt", text), ("Python-third-party.txt", python(source, python_version))):
        with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
    print("%d parts of Qt" % count)


if __name__ == "__main__":
    main(*sys.argv[1:])
