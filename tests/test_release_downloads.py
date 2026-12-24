"""The download counts outlive their releases: tools/release_downloads.py carries them on in downloads.json."""
import json
import os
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


def test_the_script_writes_the_file_and_prints_the_total(tmp_path):
    (tmp_path / "kept").mkdir()
    (tmp_path / "kept" / "v0.2.json").write_text(json.dumps(
        {"format": rd.FORMAT, "versions": {"v0.1": {"setup": 8, "sha256": 1}}}), encoding="utf-8")
    (tmp_path / "releases.json").write_text(json.dumps([_release("0.2", 2)]), encoding="utf-8")
    args = [str(tmp_path / "releases.json"), str(tmp_path / "kept"), str(tmp_path / "out.json")]
    run = subprocess.run([sys.executable, SCRIPT, *args, "v0.3"], capture_output=True, text=True, check=True)
    assert run.stdout.strip() == "10"
    assert json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["versions"]["v0.2"]["setup"] == 2
    assert subprocess.run([sys.executable, SCRIPT, *args, "build-3"], capture_output=True).returncode == 2


def test_the_release_job_publishes_the_counts():
    with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as fh:
        job = fh.read().split("\n  release:", 1)[1]
    assert job.index("release_downloads.py ") < job.index("gh release create")
    assert '"$setup.sha256" downloads.json' in job
