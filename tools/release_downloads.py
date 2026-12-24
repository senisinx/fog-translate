"""Keep the download counts of the GitHub releases (.github/workflows/build.yml, job ``release``) – as in Fog Scout.

    python tools/release_downloads.py RELEASES.json KEPT_DIR OUT.json NEW_TAG

Deleting a release loses GitHub's download counts. This script carries them on: RELEASES.json is the answer of
``GET /repos/{owner}/{repo}/releases``, KEPT_DIR holds the ``downloads.json`` of the releases that have one (any file
name), OUT.json becomes the ``downloads.json`` of the release NEW_TAG. Every version keeps the highest count seen for
it (a count only grows); NEW_TAG itself counts on its own page until the next release carries it over. Prints the total
of setup downloads. Standard library only; reads nothing but the given files, never the network."""
import json
import os
import re
import sys

FORMAT = "fogtranslate-downloads"
TAG = re.compile(r"v(\d{1,4}(?:\.\d{1,5}){1,3})")
MAX_COUNT = 10 ** 12


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= MAX_COUNT else 0


def _is_tag(tag) -> bool:
    return isinstance(tag, str) and TAG.fullmatch(tag) is not None


def _merge(versions: dict, tag: str, setup: int, sha256: int) -> None:
    old = versions.get(tag, {"setup": 0, "sha256": 0})
    versions[tag] = {"setup": max(old["setup"], setup), "sha256": max(old["sha256"], sha256)}


def combine(releases, kept, new_tag: str) -> dict:
    """downloads.json for ``new_tag``: the earlier files merged, then every other release's own counts. Anything not
    as this script or the workflow makes it is left out."""
    versions: dict = {}
    for data in kept:
        if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("versions"), dict):
            raise ValueError("not a downloads.json of this program")    # stops the job rather than losing counts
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


def main(argv) -> int:
    if len(argv) != 4 or not _is_tag(argv[3]):
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as fh:
        releases = json.load(fh)
    if not isinstance(releases, list):
        raise ValueError("no list of releases")
    kept = []
    for name in sorted(os.listdir(argv[1])):
        with open(os.path.join(argv[1], name), encoding="utf-8") as fh:
            kept.append(json.load(fh))
    result = combine(releases, kept, argv[3])
    with open(argv[2], "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, indent=1)
        fh.write("\n")
    print(result["total"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
