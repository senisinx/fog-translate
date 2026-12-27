"""What is new, for the notes of a GitHub release (.github/workflows/build.yml, job ``release``), in English and German.

    python tools/release_notes.py VERSION [PREVIOUS]

prints the lines of HISTORY.md and HISTORY.de.md after PREVIOUS (the newest release so far) up to VERSION as Markdown;
without PREVIOUS only that of VERSION. A file that cannot be read is an error: it stops the job. Standard library only."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fogtranslate import whatsnew  # noqa: E402 – standard library only, too

PARTS = (("en", "What is new"), ("de", "Neu"))


def notes(version: str, previous: str = "", root: str = whatsnew.ROOT) -> str:
    out = ""
    for lang, heading in PARTS:
        rows = whatsnew.read(lang, root)
        rows = whatsnew.since(rows, previous, version) if previous else [r for r in rows if r[0] == version]
        if rows:
            out += "## %s\n\n%s\n\n" % (heading, "\n".join("- **%s %s** – %s" % (t, v, s) for v, t, s in rows))
    return out


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    sys.stdout.buffer.write(notes(*sys.argv[1:]).encode("utf-8"))      # never in the console's own encoding
