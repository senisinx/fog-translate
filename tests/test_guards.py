"""Rules that keep the program safe next to Dead by Daylight (see CLAUDE.md)."""
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fogtranslate")

FORBIDDEN = [
    # input to the game
    "SendInput", "keybd_event", "mouse_event", "PostMessage", "SendMessage", "SetWindowsHookEx",
    "RegisterRawInputDevices", "GetAsyncKeyState", "GetKeyboardState",
    # the game process
    "OpenProcess", "ReadProcessMemory", "WriteProcessMemory", "CreateRemoteThread", "GetWindowThreadProcessId",
    "PrintWindow", "EnumProcessModules",
    # may send the window a message (and block while the game is busy)
    "GetWindowTextLength", "GetWindowTextLengthW",
]


def _sources():
    for name in sorted(os.listdir(ROOT)):
        if name.endswith(".py"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
                yield name, fh.read()


def test_no_input_or_process_apis():
    for name, text in _sources():
        for word in FORBIDDEN:
            assert not re.search(r"\b" + word + r"\b", text), (name, word)


NETWORK = {"claude.py", "gemini.py", "openai.py", "ollama.py", "http.py",     # the services and their HTTP helper
           "update.py", "relupdate.py"}                         # GitHub: on click, the .exe once after the start


def test_only_the_services_talk_to_the_network():
    for name, text in _sources():
        if name in NETWORK:
            continue
        assert not re.search(r"^\s*(import|from)\s+(anthropic|urllib|http|socket|requests)\b", text, re.M), name
        assert not re.search(r"^\s*from\s+\.\s+import\s+.*\bhttp\b", text, re.M), name


def test_each_service_reaches_only_its_own_host():
    import fogtranslate.claude as claude
    import fogtranslate.gemini as gemini
    import fogtranslate.ollama as ollama
    import fogtranslate.openai as openai
    assert claude.HOST == "https://api.anthropic.com" and claude.URL.startswith(claude.HOST + "/")
    assert gemini.HOST == "https://generativelanguage.googleapis.com"
    assert openai.HOST == "https://api.openai.com" and openai.URL.startswith(openai.HOST + "/")
    assert ollama.HOST == "127.0.0.1"
    assert ollama.base_url(99999) == "http://127.0.0.1:11434"


def test_the_key_never_goes_to_the_log():
    for name, text in _sources():
        # an API key: "api_key", "…_key" or the word "key" – not "hotkey" (a key combination, no secret)
        assert not re.search(r"log\w*\.\w+\(.*(api_key|_key\b|\bkey\b)", text.replace("hide_hotkey", "")), name


def test_every_package_is_listed_in_third_party():
    root = os.path.dirname(ROOT)
    with open(os.path.join(root, "requirements.txt"), encoding="utf-8") as fh:
        names = [re.split(r"==", line)[0].strip() for line in fh if re.match(r"^[A-Za-z]", line)]
    with open(os.path.join(root, "THIRD_PARTY.md"), encoding="utf-8") as fh:
        listed = fh.read().lower().replace("_", "-")
    missing = [n for n in names if n.lower().replace("_", "-") not in listed]
    assert not missing, missing


def test_the_license_keeps_modifying_behind_permission():
    root = os.path.dirname(ROOT)
    with open(os.path.join(root, "LICENSE"), encoding="utf-8") as fh:
        text = fh.read()
    assert "written permission" in text and "schriftlicher Erlaubnis" in text


WORKFLOWS = os.path.join(os.path.dirname(ROOT), ".github", "workflows")


def _workflow(name):
    with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as fh:
        return fh.read()


def test_every_action_is_pinned_to_a_full_commit_sha():
    for name in sorted(os.listdir(WORKFLOWS)):
        if not name.endswith((".yml", ".yaml")):
            continue
        uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)(.*)$", _workflow(name), re.M)
        # release-source.yml uses no action at all (it runs nothing of a pull request), see below
        assert uses or name == "release-source.yml", name
        for ref, comment in uses:
            assert re.fullmatch(r"actions/[\w.-]+@[0-9a-f]{40}", ref), (name, ref)   # only GitHub's own actions
            assert re.search(r"#\s*v\d", comment), (name, ref, "the tag belongs in the comment")


def _release_source_script() -> str:
    """The shell lines of the check's one step, as GitHub runs them (they are the end of the file)."""
    text = _workflow("release-source.yml")
    lines = text[text.index("        run: |\n") + len("        run: |\n"):].splitlines()
    assert lines and all(not x.strip() or x.startswith(" " * 10) for x in lines)
    return "\n".join(x[10:] for x in lines) + "\n"


def test_main_takes_only_releases_from_develop_or_a_hotfix():
    """Branch model (26.12.2026): every reviewed change goes to develop; main gets only what the owner releases – a pull
    request from develop or hotfix/<name> of this repository (check "release-source", required on main). start.bat
    follows main: the merge into main is the release of the source, the installer is built by hand right after it.
    Round 1 of the second review: the check is a workflow of its own that runs again when the base of a pull request
    changes and is never skipped (a skipped job passes as a required check); both other workflows run on every pull
    request and on pushes to develop, and the release still starts by hand on main alone."""
    tests, build, source = (_workflow(n) for n in ("tests.yml", "build.yml", "release-source.yml"))
    for wf in (tests, build):
        on = re.sub(r" +#.*", "", wf[wf.index("\non:\n"):wf.index("\npermissions:") + 1])   # without the comments
        assert "\n  pull_request:\n  push:\n    branches: [main, develop]\n" in on          # every pull request, both branches
        assert "types:" not in on and "branches-ignore" not in on
        assert "paths-ignore" not in on and "paths:" not in on      # "exe" is required: a run left out would block
        assert "\n  release-source:" not in wf and "release-source.yml" in build     # the check is not a job of these
    head, job = source[:source.index("\njobs:")], source[source.index("\njobs:"):]
    on = head[head.index("\non:\n"):head.index("\npermissions:")]
    assert on.split() == ["on:", "pull_request:", "types:", "[opened,", "synchronize,", "reopened,", "edited]"]
    assert "\npermissions: {}\n" in head                       # the job needs nothing, not even to read the repository
    assert job.count("\n  release-source:\n    name: release-source\n") == 1 and job.count("\n  ") - job.count("\n   ") == 1
    assert "\n    if:" not in job and "continue-on-error" not in source      # always runs, and a failure counts
    assert "uses:" not in source and "checkout" not in job.replace("# no checkout", "")   # nothing of the pull request runs
    for name, value in (("BASE", "github.base_ref"), ("HEAD", "github.head_ref"),
                        ("HEAD_REPO", "github.event.pull_request.head.repo.full_name"),
                        ("BASE_REPO", "github.repository")):
        assert job.count("          %s: ${{ %s }}\n" % (name, value)) == 1, name     # each name gets its own value
    assert "${{" not in _release_source_script()               # names of branches only through the environment
    for line in _release_source_script().splitlines():       # … and never printed: a name could be a workflow command
        assert "echo" not in line or "$" not in line.split("echo", 1)[1], line
    assert "github.ref == 'refs/heads/main'" in build and "refs/heads/develop" not in build     # publishes: main only
    from fogtranslate import update
    assert update.BRANCH == "main"                                        # start.bat: main


OWN = "senisinx/fog-translate"
RELEASE_SOURCES = [                                           # base, head, the head's repository, passes
    ("develop", "feature/x", OWN, True), ("develop", "feature/x", "someone/fork", True),      # not into main
    ("main", "develop", OWN, True), ("main", "hotfix/crash", OWN, True), ("main", "hotfix/1.59.3_fix-a", OWN, True),
    ("main", "feature/x", OWN, False), ("main", "fix/x", OWN, False), ("main", "main", OWN, False),
    ("main", "Develop", OWN, False), ("main", "develop2", OWN, False), ("main", "develop/x", OWN, False),
    ("main", "hotfix", OWN, False), ("main", "hotfix/", OWN, False), ("main", "hotfix/a/b", OWN, False),
    ("main", "xhotfix/a", OWN, False), ("main", "Hotfix/a", OWN, False), ("main", "hotfix/a b", OWN, False),
    ("main", "hotfix/a\nb", OWN, False), ("main", "hotfix/$(exit 0)", OWN, False), ("main", "hotfix/*", OWN, False),
    ("main", "", OWN, False), ("main", "develop", "", False),
    ("main", "develop", "someone/fork", False), ("main", "hotfix/a", "someone/fork", False),  # a fork's branch names
    ("main", "develop", OWN.upper(), False),
    ("", "develop", OWN, False),                              # no base: nothing can be said, so it does not pass
]


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="the script runs in bash, as on GitHub")
@pytest.mark.parametrize("base, head, head_repo, passes", RELEASE_SOURCES)
def test_the_release_source_script_lets_through_only_what_it_says(base, head, head_repo, passes):
    """The real script of the workflow with a pull request's four names: 0 = may be merged, 1 = refused, nothing else."""
    env = {"PATH": os.environ["PATH"], "BASE": base, "HEAD": head, "HEAD_REPO": head_repo, "BASE_REPO": OWN}
    r = subprocess.run(["bash", "-c", _release_source_script()], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == (0 if passes else 1), r.stdout + r.stderr


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="the script runs in bash, as on GitHub")
def test_the_release_source_script_fails_without_its_names():
    """An unset name is an error (set -u), never a pass."""
    r = subprocess.run(["bash", "-c", _release_source_script()], env={"PATH": os.environ["PATH"]}, capture_output=True,
                       text=True, timeout=60)
    assert r.returncode != 0


def test_only_the_release_job_may_write_and_attest():
    wf = _workflow("build.yml")
    head, release = wf[:wf.index("\njobs:")], wf[wf.index("\n  release:"):]
    assert "permissions:\n  contents: read" in head and "permissions:\n  contents: read" in _workflow("tests.yml")
    assert "if: github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'" in release
    for right in ("contents: write", "id-token: write", "attestations: write"):
        assert len(re.findall(r"^ +%s\b" % right, wf, re.M)) == 1 and right in release, right
    assert "actions/attest-build-provenance@" in release
    assert release.index("attest-build-provenance") < release.index("gh release create")


def test_a_release_is_only_made_when_the_workflow_is_started_by_hand():
    """As in Fog Scout (wish of the user, 26.12.2026): a merge builds and checks, it never publishes. Before 0.16's
    successor every push to main with a new version number was a release at once."""
    wf = _workflow("build.yml")
    head, release = wf[:wf.index("\njobs:")], wf[wf.index("\n  release:"):]
    assert re.search(r"^  workflow_dispatch:", head, re.M)
    conditions = re.findall(r"^    if: (.+)$", release, re.M)
    assert conditions == ["github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'"]
    assert "'push'" not in release
    # a run started by hand never shares its group with the merges on main, which would replace it while it waits
    assert re.search(r"^  group: .*github\.event_name", head, re.M)
    # nothing is published before the version and the tests of this commit were checked
    before = release[:release.index("attest-build-provenance")]
    assert "check-runs" in before and "sort -V" in before
    for name in re.findall(r"os: \[(.+)\]", _workflow("tests.yml"))[0].split(", "):
        assert '"test (%s)"' % name in before, name
    assert len(re.findall(r"^ +checks: read\b", wf, re.M)) == 1 and "checks: read" in release


def test_the_updater_reaches_only_this_repository_on_github():
    import fogtranslate.relupdate as r
    assert r.API == "https://api.github.com/repos/senisinx/fog-translate/releases/latest"
    assert r.DOWNLOAD_PREFIX == "https://github.com/senisinx/fog-translate/releases/download/"
    with open(os.path.join(ROOT, "relupdate.py"), encoding="utf-8") as fh:
        text = fh.read()
    assert set(re.findall(r"https://[^\s\"']+", text)) <= {r.API.replace(r.REPO, "%s"), r.DOWNLOAD_PREFIX.replace(r.REPO, "%s")}


def test_the_setup_waits_for_the_program_by_the_same_mutex_name():
    import fogtranslate.relupdate as r
    with open(os.path.join(os.path.dirname(ROOT), "installer", "fogtranslate.iss"), encoding="utf-8") as fh:
        iss = fh.read()
    assert "MutexName = '%s';" % r.MUTEX_NAME in iss
    assert "Check: IsUpdate" in iss and "/update=1" in r.install_args()
    for lang in ("Italian", "Russian", "ChineseSimplified", "Japanese", "Korean"):
        assert "compiler:Languages\\%s.isl" % lang in iss


def test_the_setup_shows_the_terms_in_the_chosen_language():
    """en/de are exactly the two halves of LICENSE; every other language is a complete translation that names the
    English text as the one that applies. All are UTF-8 with BOM (Inno Setup reads them as ANSI otherwise)."""
    root = os.path.dirname(ROOT)
    with open(os.path.join(root, "LICENSE"), encoding="utf-8") as fh:
        de, en = fh.read().split("\nDEUTSCH\n", 1)[1].split("\nENGLISH\n", 1)
    with open(os.path.join(root, "installer", "fogtranslate.iss"), encoding="utf-8") as fh:
        iss = fh.read()
    assert "LicenseFile=" not in iss
    codes = re.findall(r'^Name: "(\w+)"; MessagesFile: "[^"]+"; LicenseFile: "terms\\terms_(\w+)\.txt"$', iss, re.M)
    assert codes == [(c, c) for c in ("en", "de", "it", "ru", "zh", "ja", "ko")]
    for code, _ in codes:
        path = os.path.join(root, "installer", "terms", "terms_%s.txt" % code)
        with open(path, "rb") as fh:
            raw = fh.read()
        assert raw.startswith(b"\xef\xbb\xbf"), code
        text = raw[3:].decode("utf-8").replace("\r\n", "\n")      # a Windows checkout has CRLF line ends
        assert text.startswith("Fog Translate – ") and "Copyright (c) 2026 senisinx." in text.splitlines()[1], code
        assert re.findall(r"^(\d)\. ", text, re.M) == list("12345678"), code
        for name in ("GitHub", "Behaviour Interactive", "Dead by Daylight", "Easy Anti-Cheat", "Anthropic", "Google",
                     "Ollama", "Claude", "Gemini", "OpenAI", "ChatGPT", "THIRD_PARTY.md"):
            assert name in text, (code, name)
        if code == "en":
            assert text.split("\n", 2)[2] == en
        elif code == "de":
            assert text.split("\n", 2)[2].rstrip("\n") == de.rstrip("\n")
        else:
            assert "LICENSE" in text.split("\n8. ", 1)[1], code       # the closing note names the text that applies
            assert len(text) > 0.3 * len(en), code
