"""The download counts outlive their releases: tools/release_downloads.py carries them on in the text of the newest."""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "tools", "release_downloads.py")
sys.path.insert(0, os.path.join(ROOT, "tools"))

import release_downloads as rd  # noqa: E402


def _release(version, setup, sha=0, *more):
    name = "FogTranslate-Setup-%s.exe" % version
    return {"tag_name": "v" + version, "assets": [{"name": name, "download_count": setup},
                                                  {"name": name + ".sha256", "download_count": sha}, *more]}


def test_the_counts_of_deleted_releases_go_on_in_the_next_ones():
    first = rd.combine([_release("0.14", 5, 3), _release("0.15", 1)], [], "v0.15")
    assert first == {"format": rd.FORMAT, "versions": {"v0.14": {"setup": 5, "sha256": 3}}, "total": 5}
    # v0.14 was deleted; v0.15 counted on meanwhile
    second = rd.combine([_release("0.15", 7, 0, {"name": "downloads.json", "download_count": 90}), _release("0.16", 0)],
                        [first], "v0.16")
    assert second["versions"] == {"v0.14": {"setup": 5, "sha256": 3}, "v0.15": {"setup": 7, "sha256": 0}}
    assert second["total"] == 12


def test_a_count_never_goes_down_or_counts_twice_and_versions_sort_by_number():
    kept = {"format": rd.FORMAT, "versions": {"v0.10.0": {"setup": 4, "sha256": 0}, "v0.9.8": {"setup": 40, "sha256": 2}}}
    out = rd.combine([_release("0.9.8", 30, 9)], [kept, kept], "v0.11")
    assert list(out["versions"]) == ["v0.9.8", "v0.10.0"] and out["total"] == 44
    assert out["versions"]["v0.9.8"] == {"setup": 40, "sha256": 9}


def test_only_our_own_releases_and_clean_values_count():
    odd = [{"tag_name": "build-1", "assets": []}, "nonsense", _release("0.2", -3), _release("0.3", True),
           {"tag_name": "v0.4", "assets": [{"name": "other.exe", "download_count": 50}]}]
    kept = {"format": rd.FORMAT, "versions": {"../x": {"setup": 7}, "v0.1": {"setup": "9"}}}
    out = rd.combine(odd, [kept], "v0.5")
    assert out["total"] == 0 and list(out["versions"]) == ["v0.1", "v0.2", "v0.3", "v0.4"]
    with pytest.raises(ValueError):
        rd.combine([], [{"format": "other"}], "v0.5")          # never go on without the earlier counts


def _run(folder, releases, new="v0.3", files=None):
    (folder / "kept").mkdir(exist_ok=True)
    for tag, data in (files or {}).items():
        (folder / "kept" / (tag + ".json")).write_text(json.dumps(data), encoding="utf-8")
    (folder / "releases.json").write_text(json.dumps(releases), encoding="utf-8")
    out = folder / "counts.md"
    out.unlink(missing_ok=True)
    r = subprocess.run([sys.executable, SCRIPT, str(folder / "releases.json"), str(folder / "kept"), str(out), new],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout.strip(), out.read_text(encoding="utf-8") if out.exists() else ""


EARLIER = {"format": rd.FORMAT, "versions": {"v0.1": {"setup": 8, "sha256": 1}}, "total": 8}


def test_the_counts_go_from_text_to_text_in_a_line_nobody_sees(tmp_path):
    """28.12.2026: downloads.json stood first among the files of a release, and people downloaded it."""
    code, total, line = _run(tmp_path, [_release("0.2", 2)], files={"v0.2": EARLIER})         # the last one that has the file
    assert (code, total) == (0, "10") and line.startswith("<!-- ") and line.endswith(" -->\n") and line.count("\n") == 1
    assert "--" not in line[4:-5] and ">" not in line[4:-5]                          # nothing in it ends the comment early
    for text in ("What is new\n\n" + line, ("What is new\n\n" + line).replace("\n", "\r\n"), line.strip() + "\n\nadded by hand"):
        shutil.rmtree(tmp_path / "kept")
        code, total, after = _run(tmp_path, [dict(_release("0.2", 2), body=text)])
        assert (code, total) == (0, "10") and after == line


@pytest.mark.parametrize("body", [None, "", "What is new", "<!-- %s {} -->" % rd.FORMAT, "<!-- %s {broken} -->" % rd.FORMAT,
                                  "<!-- %s [] -->" % rd.FORMAT, rd.line(EARLIER) * 2, "<!-- %s" % rd.FORMAT])
def test_a_release_that_does_not_hand_its_counts_over_stops_the_job(tmp_path, body):
    """It is deleted afterwards, and GitHub's own counts with it."""
    assert _run(tmp_path, [dict(_release("0.2", 2), body=body)])[0] == 1
    assert _run(tmp_path, [dict(_release("0.2", 2), body=rd.line(EARLIER))])[0] == 0
    assert _run(tmp_path, [dict(_release("0.2", 2), body=body)], new="v0.2")[0] == 0              # the new one itself has none yet


def test_another_tag_is_refused():
    assert subprocess.run([sys.executable, SCRIPT, "a", "b", "c", "build-3"], capture_output=True).returncode == 2


def test_the_release_job_publishes_the_counts():
    with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as fh:
        job = fh.read().split("\n  release:", 1)[1]
    assert job.index("release_downloads.py ") < job.index("gh release create")
    assert '"$setup" "$setup.sha256" --target' in job and job.index("cat counts.md") < job.index("} > notes.md")
    assert job.index("gh release create") < job.index("gh release delete")                         # the new one exists first
