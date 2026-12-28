"""Is the release out as it was meant to be? (.github/workflows/build.yml, job ``release``, before older ones are deleted)

    python tools/release_out.py TAG COMMIT RELEASES.json REFS.json FILE...

RELEASES.json: GitHub's list of releases, REFS.json: its answer for the tag, both checked by release_answers.jq. FILE: what was
uploaded, as it lies here. Prints what is wrong and ends with 1, or with 0. Standard library only."""
import hashlib
import json
import os
import sys


def wrong(tag: str, commit: str, releases: list, refs: list, files: list) -> list:
    """What is not as it should be, one line each."""
    out = []
    at = ["%s %s" % (r["object"]["type"], r["object"]["sha"]) for r in refs if r["ref"] == "refs/tags/" + tag]
    if at != ["commit " + commit]:                       # one that came meanwhile: gh hangs the release on it as it is
        out.append("Tag %s: %s" % (tag, ", ".join(at) or "fehlt"))
    there = [r for r in releases if r["tag_name"] == tag]
    if len(there) != 1 or there[0]["draft"] or there[0]["prerelease"]:
        return out + ["Release %s: fehlt, ist doppelt oder nicht veröffentlicht" % tag]
    assets = {a["name"]: a for a in there[0]["assets"]}
    for path in files:
        with open(path, "rb") as fh:
            data = fh.read()
        name, sha = os.path.basename(path), "sha256:" + hashlib.sha256(data).hexdigest()
        a = assets.pop(name, {})
        if (a.get("state"), a.get("size")) != ("uploaded", len(data)) or str(a.get("digest") or sha).lower() != sha:
            out.append("Datei %s: fehlt oder ist nicht die hochgeladene" % name)
    return out + ["Datei %s: gehört nicht dazu" % name for name in assets]


if __name__ == "__main__":
    if len(sys.argv) < 6:
        sys.exit(__doc__)
    lists = []
    for path in sys.argv[3:5]:
        with open(path, encoding="utf-8") as fh:
            lists.append(json.load(fh))
    found = wrong(*sys.argv[1:3], *lists, sys.argv[5:])
    sys.stdout.buffer.write("".join(line + "\n" for line in found).encode("utf-8"))      # never in the console's own encoding
    sys.exit(1 if found else 0)
