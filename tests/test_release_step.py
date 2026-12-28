"""FTR-0012 (as in Fog Scout, FSC-0024): the look before a release (.github/workflows/build.yml, job ``release``) run as the runner runs it – bash
and jq, with a made-up ``gh`` and ``python3`` before everything else on the PATH. Nothing goes out."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHA, OTHER = "a" * 40, "b" * 40


TOOLS = ("jq", "cat", "awk", "sha256sum", "cut", "mkdir", "sort", "tail", "tr")     # what the steps use besides bash


def _tool(name):
    """The program ``name`` – on Windows from Git's own folder (a bash.exe in System32 would be the one of WSL)."""
    if sys.platform != "win32" or name == "jq":
        return shutil.which(name)
    git = shutil.which("git")                       # <Git>/cmd/git.exe or <Git>/mingw64/bin/git.exe
    for up in range(2, 4):
        exe = os.path.join(git or "", *[".."] * up, "usr", "bin", name + ".exe")
        if git and os.path.isfile(exe):
            return os.path.normpath(exe)
    return None


def _need_tools():
    """Where the release itself runs (Linux in the CI), a missing bash or jq is a failure – all of these tests
    could be skipped there and nobody saw it. On a developer's Windows without jq they are skipped."""
    missing = [name for name in ("bash", *TOOLS) if not _tool(name)]
    if missing and sys.platform == "linux" and os.environ.get("CI"):
        pytest.fail("missing: " + ", ".join(missing))
    if missing:
        pytest.skip("missing: " + ", ".join(missing))


def _steps():
    with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as fh:
        job = fh.read().split("\n  release:\n", 1)[1]
    return re.split(r"\n(?=      - )", re.sub(r"\n +#[^\n]*(?=\n      - )", "", job.split("\n    steps:\n", 1)[1]))


def _check_step():
    return next(s for s in _steps() if "run: |" in s)


SETUP = "FogTranslate-Setup-%s.exe"


COUNTS = '<!-- fogtranslate-downloads {"format":"fogtranslate-downloads","versions":{%s}} -->\n'


def _release(tag, **kw):
    """A release as GitHub lists it, finished, with its two files and the counts in its text."""
    setup = SETUP % tag[1:]
    return {"tag_name": tag, "draft": False, "prerelease": False,
            "body": "text\n\n" + COUNTS % '"v0.5":{"setup":20,"sha256":0}',
            "assets": [{"name": n, "state": "uploaded", "download_count": 3}
                       for n in (setup, setup + ".sha256")], **kw}


def _checkout(folder):
    """The files the job has: exactly those its checkout names."""
    step = next(t for t in _steps() if "sparse-checkout: " in t)
    for name in step.split("sparse-checkout: ", 1)[1].split("sparse-checkout-cone-mode", 1)[0].split():
        if name != "|":
            (folder / name).parent.mkdir(exist_ok=True)
            shutil.copy(os.path.join(ROOT, *name.split("/")), folder / name)


# every question for the releases gets the next answer, the last one stays; anything not named here ends with 9
GH = r'''#!/usr/bin/env bash
printf '%s\n' "gh $*" >> "$FAKE/calls"
case "$*" in
  "release view "*) echo "$3" >&2; exit "$(cat "$FAKE/view")" ;;
  "release download "*) echo '{"format": "fogtranslate-downloads", "versions": {"v0.4": {"setup": 100}}}' > "$7"; exit ;;
  "release create "*) cat notes.md > "$FAKE/notes"; : > "$FAKE/made"; exit ;;
  "release delete "*) [ ! -f "$FAKE/keeps-$3" ]; exit ;;
  "api repos/$GH_REPO/releases?per_page=100")
    n=$(cat "$FAKE/asked" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$FAKE/asked"
    if [ -f "$FAKE/made" ] && [ -f "$FAKE/after1" ]; then
      while [ ! -f "$FAKE/after$((n - 2))" ]; do n=$((n - 1)); done; cat "$FAKE/after$((n - 2))"; exit
    fi
    while [ ! -f "$FAKE/releases$n" ]; do n=$((n - 1)); done; f="$FAKE/releases$n" ;;
  "api repos/$GH_REPO/git/matching-refs/tags/v$VERSION") f="$FAKE/refs" ;;
  "api repos/$GH_REPO/commits/$GITHUB_SHA/check-runs?per_page=100") f="$FAKE/checks" ;;
  *) exit 9 ;;
esac
cat "$f"
[ ! -f "$f.fails" ]
'''
# before FTR-0012 the step asked for the checks by their names alone: green ones, whatever the run says
CHECKS = {"check_runs": [{"name": "test (%s)" % x, "status": "completed", "conclusion": "success", "started_at": "1"}
                         for x in ("ubuntu-latest", "windows-latest")]}
PYTHON = r'''#!/usr/bin/env bash
printf '%s\n' "python3 $*" >> "$FAKE/calls"
exit "$(cat "$FAKE/tested")"
'''


@pytest.fixture
def shell(tmp_path):
    """``shell(step, stubs, **env)`` runs the script of a step → its result. The PATH is one folder with nothing in it but
    the stubs and TOOLS (the real gh lies next to jq on GitHub's machines), the environment is made here: no BASH_ENV, no
    exported function, no token."""
    _need_tools()
    bash = _tool("bash")
    there = "/usr/bin/bash" if sys.platform == "win32" else bash

    def go(step, stubs, **env):
        bin_ = tmp_path / "bin"
        shutil.rmtree(bin_, ignore_errors=True)
        bin_.mkdir()
        for name in ("env", "bash", *TOOLS):
            stubs = {name: f'#!{there}\nexec "{_tool(name).replace(os.sep, "/")}" "$@"\n', **stubs}
        if sys.platform == "win32":                   # jq ends its lines there with CR LF, the runner's (Linux) does not
            stubs["jq"] = f'#!{there}\nset -o pipefail\n"{_tool("jq").replace(os.sep, "/")}" "$@" | tr -d "\\r"\n'
            # there it marks the name with "*" unless told that the file is text
            stubs["sha256sum"] = f'#!{there}\nexec "{_tool("sha256sum").replace(os.sep, "/")}" -t "$@"\n'
        for name, text in stubs.items():
            (bin_ / name).write_text(text.replace("#!/usr/bin/env bash", "#!" + there), encoding="utf-8", newline="\n")
            (bin_ / name).chmod(0o755)
        keep = {k: os.environ[k] for k in ("SYSTEMROOT", "TEMP", "TMP", "TMPDIR") if k in os.environ}
        script = textwrap.dedent(step.split("run: |\n", 1)[1])
        # the runner's own way for "run:" without a shell named
        return subprocess.run([bash, "--noprofile", "--norc", "-e", "-c", script], cwd=tmp_path, capture_output=True,
                              text=True, encoding="utf-8", timeout=60, env={**keep, "PYTHONUTF8": "1", **env, "PATH": str(bin_)})      # the runner is UTF-8
    return go


@pytest.fixture
def look(tmp_path, shell):
    """``look(...)`` runs the step for version 1.2 at SHA → (exit code, lines for later steps, output, calls)."""
    fake = tmp_path / "fake"
    _checkout(tmp_path)

    def go(releases=("v1.1",), later=None, refs=(), tested=0, fails=(), raw=None, version="1.2"):
        shutil.rmtree(fake, ignore_errors=True)
        fake.mkdir()

        def put(name, value):
            (fake / name).write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8", newline="\n")
        put("releases1", [_release(t) if isinstance(t, str) else t for t in releases])
        if later is not None:
            put("releases2", [_release(t) for t in later])
        put("refs", [{"ref": f"refs/tags/{t}", "object": {"type": kind, "sha": sha}} for t, kind, sha in refs])
        put("checks", CHECKS)
        put("tested", str(tested))
        put("view", "0" if any((t if isinstance(t, str) else t["tag_name"]) == "v" + version for t in releases) else "1")
        for name in fails:
            put(name + ".fails", "")
        for name, value in (raw or {}).items():
            put(name, value)
        out = fake / "output"
        put("output", "")
        r = shell(_check_step(), {"gh": GH, "python3": PYTHON}, FAKE=fake.as_posix(), GH_REPO="o/r", VERSION=version,
                  GITHUB_SHA=SHA, GITHUB_OUTPUT=out.as_posix(), GITHUB_WORKSPACE=tmp_path.as_posix())
        calls = (fake / "calls").read_text(encoding="utf-8").splitlines() if (fake / "calls").exists() else []
        return r.returncode, out.read_text(encoding="utf-8").splitlines(), r.stdout + r.stderr, calls
    return go


def test_nothing_is_proven_or_published_without_the_word_of_the_look_before():
    """A release that is there already ended only this one step: the proof of origin and the release step ran on."""
    steps = _steps()
    at = steps.index(_check_step())
    name = re.search(r"^        id: (\w+)$", steps[at], re.M).group(1)
    assert len(steps) == at + 3
    assert "actions/attest-build-provenance" in steps[at + 1] and "gh release create" in steps[at + 2]
    for step in steps[at + 1:]:
        assert re.findall(r"^        if: (.+)$", step, re.M) == [f"steps.{name}.outputs.publish == 'yes'"]


YES, NO = (0, ["publish=yes"]), (0, ["publish=no"])                # anything else is no word at all


@pytest.mark.parametrize("platform, ci, ends", [("linux", "true", "failed"), ("linux", "", "skipped"),
                                                ("win32", "true", "skipped")])
def test_missing_tools_are_an_error_where_the_release_runs(monkeypatch, platform, ci, ends):
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setenv("CI", ci)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises((pytest.fail.Exception, pytest.skip.Exception)) as e:
        _need_tools()
    assert e.type is {"failed": pytest.fail.Exception, "skipped": pytest.skip.Exception}[ends] and "jq" in str(e.value)


def test_the_steps_run_with_nothing_of_the_users_shell_and_never_the_real_gh(look, tmp_path, monkeypatch):
    began = tmp_path / "startup"
    (tmp_path / "rc").write_text(f'echo x >> "{began.as_posix()}"\n', encoding="utf-8")
    monkeypatch.setenv("BASH_ENV", (tmp_path / "rc").as_posix())
    monkeypatch.setenv("BASH_FUNC_gh%%", "() { echo '[]'; }")
    monkeypatch.setenv("GH_TOKEN", "secret")
    real = tmp_path / "real"
    real.mkdir()
    (real / "gh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8", newline="\n")
    (real / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", str(real) + os.pathsep + os.environ["PATH"])
    code, said, out, calls = look()
    assert (code, said) == YES and not began.exists(), out
    assert sum(c.startswith("gh ") for c in calls) == 3                  # every question reached the made-up one


def test_the_harness_has_no_way_to_a_real_gh(shell):
    r = shell("run: |\ncommand -v gh || echo none\necho ${GH_TOKEN-unset}\n", {})
    assert r.stdout.split() == ["none", "unset"], r.stderr


ASKED = "python3 tools/release_checks.py"


def test_a_newer_tested_version_may_be_published(look):
    code, said, out, calls = look()
    assert (code, said) == YES, out
    assert ASKED in calls
    assert look(releases=())[:2] == YES                                  # the first; a tag with a longer name; 1.10 > 1.9
    assert look(refs=[("v1.2.1", "commit", OTHER)])[:2] == YES
    assert look(releases=("v1.9", "other"), version="1.10")[:2] == YES


@pytest.mark.parametrize("version", ["", "1", "1.2-beta", "1.2 ", "1.2\nx", "$(id)", "../1.2"])
def test_only_a_plain_version_number_gets_on(look, version):
    code, said, _out, calls = look(version=version)
    assert code != 0 and said == [] and calls == []


def test_a_version_that_is_out_from_this_commit_publishes_nothing_and_proves_nothing(look):
    code, said, out, calls = look(releases=("v1.2", "v1.1"), refs=[("v1.2", "commit", SHA)])
    assert (code, said) == NO and "nichts veröffentlicht" in out and ASKED not in calls, out


@pytest.mark.parametrize("refs", [[("v1.2", "commit", OTHER)], [("v1.2", "tag", SHA)], [], [("v1.2.1", "commit", SHA)]])
def test_a_version_that_is_out_from_another_commit_is_an_error(look, refs):
    """New work on main under the old number: green would mean that it had come out."""
    code, said, out, calls = look(releases=("v1.2", "v1.1"), refs=refs)
    assert code == 1 and said == [] and "::error::" in out and "Version erhöhen" in out and ASKED not in calls, out


@pytest.mark.parametrize("answer", [{"fails": ["releases1"]}, {"raw": {"releases1": ""}}, {"raw": {"releases1": "{}"}},
                                    {"raw": {"releases1": '{"message": "Bad credentials"}'}},
                                    {"raw": {"releases1": "<html>"}}])
def test_no_answer_is_not_the_answer_that_there_is_no_release(look, answer):
    code, said, out, calls = look(**answer)
    assert code != 0 and said == [], out
    assert ASKED not in calls


def test_an_untested_or_older_version_is_not_published(look):
    assert look(tested=1)[:2] == (1, [])
    for case in ({"releases": ("v1.3",)}, {"releases": ("v1.10",)}, {"releases": ("v1.1",), "later": ("v1.3", "v1.1")},
                 {"releases": ("v1.1",), "later": ("v1.2", "v1.1")}):
        code, said, out, _calls = look(**case)
        assert code == 1 and said == [] and "nicht neuer" in out                # also one that came out during the wait


def test_a_tag_without_a_release_has_to_be_at_this_commit(look):
    """The release would take the tag as it is: another commit than the one tested and built."""
    assert look(refs=[("v1.2", "commit", SHA)])[:2] == YES
    for ref in (("v1.2", "commit", OTHER), ("v1.2", "tag", SHA)):
        code, said, out, _calls = look(refs=[ref])
        assert code == 1 and said == [] and "::error::" in out and "v1.2" in out
    for answer in ({"fails": ["refs"]}, *({"raw": {"refs": text}} for text in ("", "{}", '{"message": "x"}'))):
        code, said, out, _calls = look(**answer)
        assert code != 0 and said == [], (answer, out)


# what GitHub sends has to be one list with the fields that are read – else it does not mean „there is none“
NOT_A_LIST = ["", " \n", "null", "{}", '"x"', "[", "<html>", '{"message": "x"}', "[] []", "[]\n{}", "[null]", "[[]]", "[{}]"]
NOT_RELEASES = [json.dumps([_release("v1.1"), {**_release("v1.0"), **bad}]) for bad in (
    {"tag_name": None}, {"tag_name": 13}, {"draft": None}, {"draft": "false"}, {"prerelease": None}, {"assets": None},
    {"assets": [None]}, {"assets": [{"state": "uploaded"}]}, {"assets": [{"name": "x"}]})]
NOT_REFS = [json.dumps([bad]) for bad in ({"ref": "refs/tags/v1.2.1"},
                                          {"ref": None, "object": {"type": "commit", "sha": SHA}},
                                          {"ref": "refs/tags/v1.2.1", "object": {"type": "commit"}},
                                          {"ref": "refs/tags/v1.2.1", "object": {"type": "commit", "sha": 7}})]


@pytest.mark.parametrize("asked", ["releases1", "releases2", "refs"])
def test_an_answer_of_another_form_never_means_that_there_is_nothing(look, asked):
    for text in NOT_A_LIST + (NOT_REFS if asked == "refs" else NOT_RELEASES):
        code, said, out, calls = look(raw={asked: text})
        assert code != 0 and said == [], (text, out)
        assert (ASKED in calls) == (asked != "releases1")


FILES = _release("v1.2")["assets"]
HALF = {
    "a draft": {"draft": True},
    "a prerelease": {"prerelease": True},
    "no files": {"assets": []},
    "no setup": {"assets": FILES[1:]},
    "no checksum": {"assets": FILES[:1]},
    "the setup of another version": {"assets": _release("v1.1")["assets"]},
    "not loaded up to its end": {"assets": [{**a, "state": "starter"} for a in FILES]},
}


@pytest.mark.parametrize("what", HALF)
def test_a_release_that_is_not_whole_is_no_release_that_is_there(look, what):
    """gh makes a draft, loads the files up and publishes it then. Broken off in between, the second try was green – and
    nothing had come out."""
    code, said, out, calls = look(releases=("v1.1", _release("v1.2", **HALF[what])), refs=[("v1.2", "commit", SHA)])
    assert code == 1 and said == [] and "::error::" in out and "von Hand" in out and "v1.2" in out, out
    assert ASKED not in calls and not [c for c in calls if "delete" in c.lower()]
    assert "zuerst" in out and "nur ein Entwurf ohne Downloads" in out and "löschen" not in out       # the counts go with it


def test_two_releases_of_one_tag_are_nothing_to_go_on_with(look):
    code, said, out, _calls = look(releases=("v1.2", _release("v1.2", draft=True)), refs=[("v1.2", "commit", SHA)])
    assert code == 1 and said == [] and "von Hand" in out


# ------------------------------------------------------------------ the step that publishes, run whole
SLEEP = '#!/usr/bin/env bash\nprintf "%s\\n" "sleep $*" >> "$FAKE/calls"\n'
MADE = {SETUP % "1.2": b"MZ", SETUP % "1.2" + ".sha256": f"{hashlib.sha256(b'MZ').hexdigest()}  {SETUP % '1.2'}\n".encode()}


def _files(**other):
    """The two files of the new release as GitHub lists them; ``setup``, ``sha``: what is different about one."""
    return [{"name": n, "state": "uploaded", "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(), **more}
            for (n, data), more in zip(MADE.items(), (other.get("setup", {}), other.get("sha", {})))]


def _out(**other):
    return _release("v1.2", **{"assets": _files(), **other})


@pytest.fixture
def publish(tmp_path, shell):
    """``publish(first, second, …)``: the releases GitHub lists each time it is asked (the last answer stays); a text is
    sent as it is. From the third on the new release is out and among them, whole; ``new``: what is different about it, for
    each time it is asked, ``at``: where its tag is. → (exit code, output, calls)."""
    fake = tmp_path / "fake"
    _checkout(tmp_path)

    def go(*answers, keeps=(), new=({},), at=("commit", SHA)):
        for folder in (fake, tmp_path / "setup", tmp_path / "kept"):
            shutil.rmtree(folder, ignore_errors=True)
        fake.mkdir()
        (tmp_path / "setup").mkdir()
        (tmp_path / "setup" / (SETUP % "1.2")).write_bytes(b"MZ")
        (fake / "view").write_text("1", encoding="utf-8")
        for n, answer in enumerate(answers, 1):
            text = answer if isinstance(answer, str) else json.dumps([t if isinstance(t, dict) else _release(t) for t in answer])
            (fake / f"releases{n}").write_text(text, encoding="utf-8")
        last = answers[2] if len(answers) > 2 else answers[-1]
        for n, other in enumerate(new, 1):
            text = last if isinstance(last, str) else json.dumps(
                ([] if other is None else [_out(**other)]) + [t if isinstance(t, dict) else _release(t) for t in last if t != "v1.2"])
            (fake / f"after{n}").write_text(text, encoding="utf-8")
        (fake / "refs").write_text(json.dumps([{"ref": "refs/tags/v1.2", "object": dict(zip(("type", "sha"), at))}] if at else []))
        for tag in keeps:
            (fake / f"keeps-{tag}").touch()
        python = f'#!/usr/bin/env bash\nexec "{sys.executable.replace(os.sep, "/")}" "$@"\n'
        r = shell(_steps()[-1], {"gh": GH, "python3": python, "sleep": SLEEP}, FAKE=fake.as_posix(), GH_REPO="o/r", VERSION="1.2",
                  GITHUB_SHA=SHA, GITHUB_REPOSITORY="o/r", GITHUB_WORKSPACE=tmp_path.as_posix())
        calls = (fake / "calls").read_text(encoding="utf-8").splitlines()
        assert not [c for c in calls if "delete" in c.lower() and not re.fullmatch(r"gh release delete v[0-9.]+ --yes", c)]   # no tag
        return r.returncode, r.stdout + r.stderr, calls
    return go


def _made(calls):
    return [c for c in calls if c.startswith("gh release create ")]


def _gone(calls):
    return [c.split()[3] for c in calls if c.startswith("gh release delete ")]


def _with_file(tag):
    """A release from up to 1.0: its counts are a file."""
    r = _release(tag, body="text")
    return {**r, "assets": [*r["assets"], {"name": "downloads.json", "state": "uploaded", "download_count": 1}]}


def test_the_release_comes_out_with_its_two_files_and_the_counts_of_the_others(publish, tmp_path):
    code, out, calls = publish(("v1.1", "v1.0", "other"))
    setup = SETUP % "1.2"
    assert code == 0 and _made(calls) == [f"gh release create v1.2 {setup} {setup}.sha256 --target {SHA} "
                                          "--title Fog Translate 1.2 --notes-file notes.md --latest"], out
    notes = (tmp_path / "fake" / "notes").read_text(encoding="utf-8")
    counts = json.loads(notes.splitlines()[-1][len("<!-- fogtranslate-downloads "):-len(" -->")])
    assert counts["total"] == 26 and list(counts["versions"]) == ["v0.5", "v1.0", "v1.1"] and notes.splitlines()[-2] == ""
    assert "(setup): 26 /" in notes and "downloads.json" not in notes and not [c for c in calls if "release download" in c]
    want = hashlib.sha256((tmp_path / "setup" / setup).read_bytes()).hexdigest()            # not taken from what the step says
    assert (tmp_path / "setup" / (setup + ".sha256")).read_bytes() == f"{want}  {setup}\n".encode()
    assert SHA in notes and re.findall(r"\b[0-9a-f]{64}\b", notes) == [want]


def test_only_older_releases_go_and_only_once_the_new_one_is_out(publish):
    code, out, calls = publish(("v1.1", "v1.0.9", "v0.10", "other", "v2", "v1.x"))
    assert code == 0 and _gone(calls) == ["v1.1", "v1.0.9", "v0.10"], out
    assert max(i for i, c in enumerate(calls) if "release create" in c) < min(i for i, c in enumerate(calls) if "delete" in c)
    code, out, calls = publish(("v1.1",), ("v1.1",), ("v1.10", "v1.2.1", "v1.3", "v1.2", "v1.1"))     # newer ones came out
    assert code == 0 and _gone(calls) == ["v1.1"], out
    code, out, calls = publish(("v1.1", "v1.0"), keeps=("v1.1",))
    assert code == 0 and "Konnte v1.1 nicht entfernen" in out and _gone(calls) == ["v1.1", "v1.0"], out


WRONG = {"not listed": None, "a draft": {"draft": True}, "a prerelease": {"prerelease": True}, "no files": {"assets": []},
         "one file": {"assets": _files()[:1]}, "a file too many": {"assets": _files() + [{"name": "x", "state": "uploaded"}]},
         "not loaded up to its end": {"assets": _files(setup={"state": "starter"})},
         "of another size": {"assets": _files(setup={"size": 1})},
         "another setup": {"assets": _files(setup={"digest": "sha256:" + "0" * 64})},
         "another checksum file": {"assets": _files(sha={"digest": "sha256:" + "0" * 64})}}


@pytest.mark.parametrize("what", WRONG)
def test_no_older_release_goes_when_the_new_one_is_not_out_as_it_should_be(publish, what):
    code, out, calls = publish(("v1.1", "v1.0"), new=(WRONG[what],))
    assert code == 1 and "::error::v1.2" in out and _made(calls) and not _gone(calls), out
    assert [c for c in calls if c.startswith("sleep ")] == ["sleep 5", "sleep 15"]


@pytest.mark.parametrize("at", [("commit", OTHER), ("tag", SHA), None])
def test_no_older_release_goes_when_the_tag_is_somewhere_else(publish, at):
    """It came after the look: gh hangs the release on it as it is."""
    code, out, calls = publish(("v1.1",), at=at)
    assert code == 1 and "Tag v1.2" in out and _made(calls) and not _gone(calls), out


def test_github_may_need_a_moment_to_list_the_new_release(publish):
    code, out, calls = publish(("v1.1",), new=(None, {"assets": _files()[:1]}, {}))
    assert code == 0 and _gone(calls) == ["v1.1"] and "::error::" not in out, out
    plain = {"assets": [{k: v for k, v in f.items() if k != "digest"} for f in _files()]}
    loud = {"assets": [{**f, "digest": f["digest"].upper()} for f in _files()]}
    for new in (plain, loud):                                             # its checksum is not always listed, and only looked at
        code, out, calls = publish(("v1.1",), new=(new,))
        assert code == 0 and _gone(calls) == ["v1.1"], out


def test_the_counts_of_a_release_that_still_has_the_file_go_on(publish, tmp_path):
    code, out, calls = publish((_with_file("v1.0"),))
    assert code == 0 and "gh release download v1.0 --pattern downloads.json --output kept/v1.0.json" in calls, out
    assert "(setup): 103 /" in (tmp_path / "fake" / "notes").read_text(encoding="utf-8") and _gone(calls) == ["v1.0"]


def test_a_release_without_its_counts_stops_the_job_before_anything_goes(publish):
    code, out, calls = publish((_release("v1.1", body="somebody wrote it anew"),))
    assert code != 0 and "::error::" in out and "v1.1" in out and not _made(calls) and not _gone(calls), out


def _history(tmp_path, *versions):
    for name in ("HISTORY.md", "HISTORY.de.md"):
        (tmp_path / name).write_text("".join("- **T%s %s** – $(touch out) `touch out` \"; %%s\\n ü\n" % (v, v) for v in versions),
                                     encoding="utf-8")


def test_the_notes_say_what_is_new_since_the_newest_release_and_run_nothing(publish, tmp_path):
    """1.1: a text of the version history is only ever text, and an older release does not count."""
    _history(tmp_path, "1.2", "1.1.1", "1.1", "1.0")
    code, out, calls = publish(("v1.0", "v1.1", "other"))
    notes = (tmp_path / "fake" / "notes").read_text(encoding="utf-8")
    assert code == 0 and re.findall(r"^## (.+)$", notes, re.M) == ["What is new", "Neu"], out
    assert re.findall(r"^- \*\*T(\S+) ", notes, re.M) == ["1.2", "1.1.1"] * 2
    assert notes.count('$(touch out) `touch out` "; %s\\n ü\n') == 4 and not list(tmp_path.rglob("out"))
    code, out, calls = publish(())                                        # no release yet: this version alone
    assert code == 0 and re.findall(r"^- \*\*T(\S+) ", (tmp_path / "fake" / "notes").read_text(encoding="utf-8"), re.M) == ["1.2"] * 2


def test_a_damaged_version_history_stops_the_job_before_anything_is_published(publish, tmp_path):
    (tmp_path / "HISTORY.de.md").write_bytes(b"\xff")
    code, out, calls = publish(("v1.1",))
    assert code != 0 and not _made(calls), out


def test_the_first_release_of_all_comes_out(publish):
    code, out, calls = publish(())
    assert code == 0 and len(_made(calls)) == 1, out


@pytest.mark.parametrize("meanwhile", ["v1.3", "v1.10", "v1.2"])
def test_a_version_that_came_out_meanwhile_is_not_pushed_out(publish, meanwhile):
    """--latest: the installed programs would be offered the older one."""
    code, out, calls = publish(("v1.1",), (meanwhile, "v1.1"))
    assert code == 1 and "nicht neuer" in out and not _made(calls)


@pytest.mark.parametrize("answer", ["", "{}", "[{}]", "<html>"])
def test_a_list_that_did_not_come_stops_the_job_before_anything_is_published(publish, answer):
    for answers in ((answer,), (("v1.1",), answer)):
        code, out, calls = publish(*answers)
        assert code != 0 and not _made(calls) and not _gone(calls), out
    code, out, calls = publish(("v1.1",), ("v1.1",), answer)
    assert code != 0 and _made(calls) and not _gone(calls), out                          # out, but not tidied up: seen


# ------------------------------------------------------------------ the same look without a shell (jq is not everywhere)
@pytest.mark.parametrize("what, at", [("", ("commit", SHA)), *((w, ("commit", SHA)) for w in WRONG),
                                      ("", ("commit", OTHER)), ("", ("tag", SHA)), ("", None)])
def test_the_look_at_the_new_release_alone(tmp_path, what, at):
    for name, data in MADE.items():
        (tmp_path / name).write_bytes(data)
    new = WRONG[what] if what else {}
    (tmp_path / "out.json").write_text(json.dumps([_release("v1.1")] + ([] if new is None else [_out(**new)])), encoding="utf-8")
    refs = [{"ref": "refs/tags/v1.2.1", "object": {"type": "commit", "sha": OTHER}}]
    refs += [{"ref": "refs/tags/v1.2", "object": dict(zip(("type", "sha"), at))}] if at else []
    (tmp_path / "refs.json").write_text(json.dumps(refs), encoding="utf-8")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "release_out.py"), "v1.2", SHA, "out.json", "refs.json", *MADE],
                       cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    good = not what and at == ("commit", SHA)
    assert (r.returncode, bool(r.stdout), r.stderr) == (0 if good else 1, not good, ""), r.stdout
