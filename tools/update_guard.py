"""FTR-0012: no release brings what an update of a ``git clone`` cannot take back when it breaks off halfway.

    git fetch --depth=1 origin +refs/heads/main:refs/remotes/origin/main
    python tools/update_guard.py [OLD [NEW]]

Compares what the users have (OLD, by default origin/main) with what they would get (NEW, by default HEAD). Red:
* another ``.gitattributes``, in any folder: by it git writes – and update.py knows – the lines of all other files;
* names that differ only in upper and lower case, folders too, in NEW or from OLD to NEW: one file on Windows;
* a file that becomes a folder, or a folder a file;
* a link or a submodule, and a name update.py refuses (NO_NAME there, or no UTF-8), in OLD or NEW: it installs neither, nor
  a version that takes one away;
* a name longer than MAX_NAME: with a long program folder before it Windows cannot make the file.

Renaming only in case takes two releases (another name first). What has to be all the same goes into ALLOWED, with the id
of the content it is about – so the next change of that file is red again.

Only main is compared with. Who leaves out a release comes from an older version, and what lies between that one and NEW is
not looked at – two harmless steps can be one of the above together.

Exit code 0 = fine; 1 = not, or OLD is not there to compare with – each reason as an ``::error::`` line. Reads git's lists
of files only, no network. Standard library only."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fogtranslate.update import NO_NAME  # noqa: E402 – standard library only, too

OLD = "refs/remotes/origin/main"
MAX_NAME = 120
ALLOWED = {
    # new after v0.16, for the license texts alone; who comes from there still updates with the updater of that version
    ".gitattributes": "fb1920b18733f553e123bd1ca2e11788c17f03a9",
}


def files_of(version: str, root: str = ".") -> dict:
    """{path: id} of every file of ``version``, "?" for a link or submodule. ValueError: git does not know it, or it has none."""
    out = subprocess.run(["git", "-C", root, "ls-tree", "-r", "-z", "--full-tree", version], capture_output=True,
                         timeout=60)
    if out.returncode != 0 or not out.stdout:
        raise ValueError(f"{version!a} fehlt hier oder ist leer – ohne Vergleich kein grüner Check")
    entries = (e.split("\t", 1) for e in out.stdout.decode("utf-8", "surrogateescape").split("\0") if e)
    return {path: info.split()[2] if info.startswith("100") else "?" for info, path in entries}


def _same(name: str) -> str:
    """Equal for names Windows may take for one (it compares some rare letters in its own way: better one too many)."""
    return name.upper().casefold()


def _spelled(paths) -> dict:
    """{name as Windows compares it: (all spellings, is one of them a folder, is one of them a file)}"""
    found = {}
    for path in paths:
        parts = path.split("/")
        for n in range(1, len(parts) + 1):
            name = "/".join(parts[:n])
            spellings, kinds = found.setdefault(_same(name), (set(), set()))
            spellings.add(name)
            kinds.add("Datei" if n == len(parts) else "Ordner")
    return found


def problems(old: dict, new: dict) -> list:
    """What is wrong with an update from ``old`` to ``new`` ({path: id}), one text each."""
    def allowed(path):
        return path in new and ALLOWED.get(path) == new[path]
    found = []
    for path in sorted(old.keys() | new.keys()):
        if _same(path.split("/")[-1]) == ".gitattributes" and old.get(path) != new.get(path) and not allowed(path):
            found.append(f"{path!a} ist anders als vorher")
        if "?" in (old.get(path), new.get(path)):
            found.append(f"{path!a} ist ein Link oder Submodul, das lehnt update.py ab")
        if any(map(NO_NAME.search, path.split("/"))) or path.encode("utf-8", "replace").decode() != path:
            found.append(f"{path!a} ist ein Name, den update.py ablehnt")
        if path in new and len(path) > MAX_NAME:
            found.append(f"{path!a} ist länger als {MAX_NAME} Zeichen")
    before, after = _spelled(old), _spelled(new)
    for key, (names, kinds) in sorted(after.items()):
        was, was_kinds = before.get(key, (names, kinds))
        if len(names) > 1:
            found.append("nur in Gross/Klein verschieden: " + ", ".join(map(ascii, sorted(names))))
        elif names != was and not all(map(allowed, names)):
            found.append("nur in Gross/Klein anders als vorher: " + ", ".join(map(ascii, sorted(names | was))))
        if len(kinds | was_kinds) > 1 and not all(map(allowed, names)):
            found.append(f"{sorted(names)[0]!a}: aus einer Datei wird ein Ordner oder umgekehrt")
    return found


def main(argv) -> int:
    old, new = (argv + [OLD, "HEAD"][len(argv):])[:2]
    try:
        found = problems(files_of(old), files_of(new))
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        found = [str(e) if type(e) is ValueError else type(e).__name__]
    for text in found:                                       # names only as ascii(): no line end, so no command to the runner
        print(f"::error::Update: {text}")
    if not found:
        print(f"Update von {old} nach {new}: nichts, was sich nicht zurückholen liesse")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
