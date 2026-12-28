"""Keep the download counts of the GitHub releases (.github/workflows/build.yml, job ``release``) – as in Fog Scout.

    python tools/release_downloads.py RELEASES.json KEPT_DIR OUT.md NEW_TAG

Deleting a release loses GitHub's download counts. This script carries them on: RELEASES.json is the answer of
``GET /repos/{owner}/{repo}/releases``, OUT.md becomes the last line of the text of the release NEW_TAG: a comment nobody
sees on the page. Up to 1.0 the counts were a file of the release, ``downloads.json``, which people took for something to
download; KEPT_DIR holds those of earlier releases (``<tag>.json``). Every version keeps the highest count seen for
it (a count only grows); NEW_TAG itself counts on its own page until the next release carries it over. Prints the total
of setup downloads. Standard library only; reads nothing but the given files, never the network."""
import json
import os
import re
import sys

FORMAT = "fogtranslate-downloads"
TAG = re.compile(r"v(\d{1,4}(?:\.\d{1,5}){1,3})")
LINE = re.compile(r"^<!-- fogtranslate-downloads (\{[^\r\n]*\}) -->[ \t]*\r?$", re.M)
MAX_COUNT = 10 ** 12


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_COUNT else 0


def _is_tag(tag) -> bool:
    return isinstance(tag, str) and TAG.fullmatch(tag) is not None


def _merge(versions: dict, tag: str, setup: int, sha256: int) -> None:
    old = versions.get(tag, {"setup": 0, "sha256": 0})
    versions[tag] = {"setup": max(old["setup"], setup), "sha256": max(old["sha256"], sha256)}


def combine(releases, kept, new_tag: str) -> dict:
    """The counts for ``new_tag``: the earlier ones merged, then every other release's own counts. Anything not
    as this script or the workflow makes it is left out."""
    versions: dict = {}
    for data in kept:
        if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("versions"), dict):
            raise ValueError("not the counts of this program")    # stops the job rather than losing counts
        for tag, raw in data["versions"].items():
            if _is_tag(tag) and isinstance(raw, dict):
                _merge(versions, tag, _count(raw.get("setup")), _count(raw.get("sha256")))
    for release in releases:
        tag = release.get("tag_name") if isinstance(release, dict) else None
        if not _is_tag(tag):
            continue
        name = "FogTranslate-Setup-%s.exe" % tag[1:]
        counts = {a.get("name"): _count(a.get("download_count")) for a in release.get("assets") or []
                  if isinstance(a, dict)}
        _merge(versions, tag, counts.get(name, 0), counts.get(name + ".sha256", 0))
    versions.pop(new_tag, None)
    order = sorted(versions, key=lambda t: tuple(int(x) for x in t[1:].split(".")))
    return {"format": FORMAT, "versions": {t: versions[t] for t in order},
            "total": sum(versions[t]["setup"] for t in order)}


def from_notes(release):
    """The counts an earlier release carries in its text (``line``); None: it has none. More than one, or one that cannot be
    read, is an error: nothing goes on without the earlier counts."""
    body = release.get("body")
    found = LINE.findall(body) if isinstance(body, str) else []
    if len(found) > 1:
        raise ValueError("more than one line of counts")
    data = json.loads(found[0]) if found else None
    if found and (data.get("format") != FORMAT or not isinstance(data.get("versions"), dict)):
        raise ValueError("not the counts of this program")
    return data


def line(result) -> str:
    """The counts as the last line of the notes of a release: a comment, seen by nobody who reads the page."""
    return "<!-- %s %s -->\n" % (FORMAT, json.dumps(result, separators=(",", ":")))


def carried(releases, files: dict, new_tag: str) -> list:
    """What the earlier releases hand over; ``files``: {tag: the downloads.json of a release from before}. One that hands over
    nothing stops the job: it is deleted afterwards."""
    kept = list(files.values())
    for release in releases:
        tag = release.get("tag_name") if isinstance(release, dict) else None
        if not _is_tag(tag) or tag == new_tag:
            continue
        try:
            data = from_notes(release)
        except (ValueError, AttributeError) as e:
            raise ValueError("%s: %s" % (tag, e)) from None
        if data is None and tag not in files:
            raise ValueError("%s: no counts in its text and no downloads.json" % tag)
        if data is not None:
            kept.append(data)
    return kept


def main(argv) -> int:
    if len(argv) != 4 or not _is_tag(argv[3]):
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as fh:
        releases = json.load(fh)
    if not isinstance(releases, list):
        raise ValueError("no list of releases")
    files = {}
    for name in sorted(os.listdir(argv[1])):
        with open(os.path.join(argv[1], name), encoding="utf-8") as fh:
            files[name[:-len(".json")]] = json.load(fh)       # a broken file stops the job: nothing is deleted then
    try:
        result = combine(releases, carried(releases, files, argv[3]), argv[3])
    except ValueError as e:
        print("::error::Download-Zahlen früherer Releases nicht lesbar (%s) – nichts veröffentlicht, nichts gelöscht" % e,
              file=sys.stderr)
        return 1
    with open(argv[2], "w", encoding="utf-8", newline="\n") as fh:
        fh.write(line(result))
    print(result["total"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
