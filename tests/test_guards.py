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


def test_nothing_is_typed_pasted_or_brought_to_the_game():
    """FTR-0032: a suggested answer goes into the clipboard, on a click or a key – the user does the rest. The clipboard is
    written in two places and never read, keys come from ``RegisterHotKey`` alone, and the game's window is never brought
    to the front."""
    boards = {}
    for name, text in _sources():
        for word in ("SetForegroundWindow", "SetFocus", "SetActiveWindow", "BringWindowToTop", "AttachThreadInput", "SwitchToThisWindow",
                     "WM_CHAR", "WM_PASTE", "WM_KEYDOWN", "VkKeyScan", "pyautogui", "pynput", "QTest", "QKeyEvent"):
            assert not re.search(r"\b" + word, text), (name, word)
        assert name == "hotkey.py" or not re.search(r"RegisterHotKey\(", text), name
        assert not re.search(r"(clipboard\(\)|board)\.(text|mimeData|image|pixmap)\b|GetClipboardData|dataChanged", text), name
        if "clipboard()" in text:
            boards[name] = text.count("clipboard()")
    assert boards == {"app.py": 1, "wizard.py": 1}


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


RELEASE_SOURCE_SHAPE = """\
name: Release source
on:
  pull_request:
    types: [opened, synchronize, reopened, edited]
    branches: [main]
permissions: {}
concurrency:
  group: ${{ github.workflow }}-${{ github.event.pull_request.number }}
  cancel-in-progress: false
jobs:
  release-source:
    name: release-source
    runs-on: ubuntu-latest
    timeout-minutes: 2
    steps:
      - name: Nach main nur von develop oder hotfix/<Name>
        env:
          BASE: ${{ github.base_ref }}
          HEAD: ${{ github.head_ref }}
          HEAD_REPO: ${{ github.event.pull_request.head.repo.full_name }}
          BASE_REPO: ${{ github.repository }}
        run: |
"""


def _bare(text: str) -> str:
    """A workflow without its comments and its empty lines."""
    lines = (re.sub(r"(^| +)#.*$", "", x).rstrip() for x in text.splitlines())
    return "".join(x + "\n" for x in lines if x)


def test_main_takes_only_releases_from_develop_or_a_hotfix():
    """Branch model (26.12.2026): every reviewed change goes to develop; main gets only what the owner releases – a pull
    request from develop or hotfix/<name> of this repository. The check is the job "release-source"; that main requires
    it is a setting of the repository, which no test here can see. start.bat follows main: with the merge the source
    is there for those users, that push builds the installer, publishing it starts by hand on main alone.
    Second review: the check is a workflow of its own, for pull requests into main only (also when a base is changed
    to main), without a condition on the job or its step (a skipped job passes as a required check), and a started
    run is not cancelled. Everything of that workflow outside its script is pinned here word for word – another
    shell, a condition, the names moved to another step, more rights: whoever changes the gate changes this as well.
    Both other workflows run on every pull request and on pushes to develop."""
    tests, build, source = (_workflow(n) for n in ("tests.yml", "build.yml", "release-source.yml"))
    for wf in (tests, build):
        on = re.sub(r" +#.*", "", wf[wf.index("\non:\n"):wf.index("\npermissions:") + 1])   # without the comments
        assert "\n  pull_request:\n  push:\n    branches: [main, develop]\n" in on          # every pull request, both branches
        assert "types:" not in on and "branches-ignore" not in on
        assert "paths-ignore" not in on and "paths:" not in on      # "exe" is required: a run left out would block
    for name in sorted(os.listdir(WORKFLOWS)):                      # that check name comes from one job, nowhere else
        if name.endswith((".yml", ".yaml")) and name != "release-source.yml":
            assert "release-source" not in _bare(_workflow(name)), name
    cut = source.index("        run: |\n") + len("        run: |\n")
    assert _bare(source[:cut]) == RELEASE_SOURCE_SHAPE
    script = _release_source_script()
    assert script.splitlines()[:2] == ["set -euo pipefail", "export LC_ALL=C"]     # an error ends it; plain ASCII classes
    assert "${{" not in script                                   # names of branches only through the environment
    assert "github.ref == 'refs/heads/main'" in build and "refs/heads/develop" not in build     # publishes: main only
    from fogtranslate import update
    assert update.BRANCH == "main"                                        # start.bat: main


OWN = "senisinx/fog-translate"
RELEASE_SOURCES = [                                           # base, head, the head's repository, this repository, passes
    ("main", "develop", OWN, OWN, True), ("main", "hotfix/crash", OWN, OWN, True),
    ("main", "hotfix/1.59.3_fix-a", OWN, OWN, True), ("main", "hotfix/A-Z.09_x", OWN, OWN, True),
    # the workflow runs for main alone; should it ever run for another base, that is no pass either
    ("develop", "feature/x", OWN, OWN, False), ("develop", "develop", OWN, OWN, False),
    ("develop", "feature/x", "someone/fork", OWN, False), ("release", "hotfix/a", OWN, OWN, False),
    ("Main", "develop", OWN, OWN, False), ("main2", "develop", OWN, OWN, False),
    ("main", "feature/x", OWN, OWN, False), ("main", "fix/x", OWN, OWN, False), ("main", "main", OWN, OWN, False),
    ("main", "Develop", OWN, OWN, False), ("main", "develop2", OWN, OWN, False), ("main", "develop/x", OWN, OWN, False),
    ("main", "hotfix", OWN, OWN, False), ("main", "hotfix/", OWN, OWN, False), ("main", "hotfix/a/b", OWN, OWN, False),
    ("main", "xhotfix/a", OWN, OWN, False), ("main", "Hotfix/a", OWN, OWN, False), ("main", "hotfix/a b", OWN, OWN, False),
    ("main", "hotfix/a\nb", OWN, OWN, False), ("main", "hotfix/$(exit 0)", OWN, OWN, False),
    ("main", "hotfix/*", OWN, OWN, False),
    ("main", "hotfix/a+b", OWN, OWN, False), ("main", "hotfix/a@b", OWN, OWN, False),     # Git takes these, the rule not
    ("main", "", OWN, OWN, False), ("main", "develop", "", OWN, False), ("main", "develop", OWN, "", False),
    ("main", "develop", "", "", False),                       # two empty names are not "the same repository"
    ("main", "develop", "someone/fork", OWN, False), ("main", "hotfix/a", "someone/fork", OWN, False),
    ("main", "develop", OWN.upper(), OWN, False),
    ("", "develop", OWN, OWN, False), ("", "", "", "", False),  # no base: nothing can be said, so it does not pass
]
REFUSALS = {"::error::No base branch – nothing can be checked", "::error::This check is for pull requests into main only",
            "::error::Pull requests into main come from this repository only",
            "::error::Pull requests into main come from develop or hotfix/<name> only – open it against develop"}


def _run_release_source(env):
    return subprocess.run(["bash", "-c", _release_source_script()], env=dict(env, PATH=os.environ["PATH"]),
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="the script runs in bash, as on GitHub")
@pytest.mark.parametrize("base, head, head_repo, base_repo, passes", RELEASE_SOURCES)
def test_the_release_source_script_lets_through_only_what_it_says(base, head, head_repo, base_repo, passes):
    """The real script of the workflow with the four names of a pull request: 0 = this check accepts it, 1 = it refuses.
    It says one of its own fixed lines or nothing – never a name it was given (a name could be a workflow command)."""
    r = _run_release_source({"BASE": base, "HEAD": head, "HEAD_REPO": head_repo, "BASE_REPO": base_repo})
    assert r.returncode == (0 if passes else 1), r.stdout + r.stderr
    assert r.stderr == "" and (r.stdout == "" if passes else r.stdout.strip() in REFUSALS), r.stdout + r.stderr


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="the script runs in bash, as on GitHub")
@pytest.mark.parametrize("missing", ["BASE", "HEAD", "HEAD_REPO", "BASE_REPO", "all"])
def test_the_release_source_script_refuses_when_a_name_is_missing(missing):
    """A pull request into main that would pass, with one of its names (or all) not set at all: refused."""
    env = {"BASE": "main", "HEAD": "develop", "HEAD_REPO": OWN, "BASE_REPO": OWN}
    assert _run_release_source(env).returncode == 0
    for name in (list(env) if missing == "all" else [missing]):
        del env[name]
    r = _run_release_source(env)
    assert r.returncode != 0 and OWN not in r.stdout + r.stderr


def test_only_the_release_job_may_write_and_attest():
    wf = _workflow("build.yml")
    head, release = wf[:wf.index("\njobs:")], wf[wf.index("\n  release:"):]
    assert "permissions:\n  contents: read" in head and "permissions:\n  contents: read" in _workflow("tests.yml")
    assert "if: github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'" in release
    for right in ("contents: write", "id-token: write", "attestations: write"):
        assert len(re.findall(r"^ +%s\b" % right, wf, re.M)) == 1 and right in release, right
    assert "actions/attest-build-provenance@" in release
    assert release.index("attest-build-provenance") < release.index("gh release create")


def _rights(text: str) -> list:
    """[(indent, right), …]: every line below every ``permissions:`` of a workflow, however it is written – quoted, after an
    empty line or a comment; what stands behind the word itself counts too („permissions: write-all“)."""
    found, inside = [], None
    for line in text.splitlines():
        words = line.split(" #")[0].strip()
        if not words or words.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if inside is not None and indent > inside:
            found.append((inside, re.sub("[\"' ]", "", words)))
            continue
        inside = None
        if re.match("[\"']?permissions[\"']? *:", words):
            inside, rest = indent, words.split(":", 1)[1].strip()
            if rest:
                found.append((indent, rest))
    return found


RELEASE_RIGHTS = ["actions:read", "attestations:write", "contents:write", "id-token:write"]


def test_the_look_at_the_rights_sees_the_whole_block():
    wf = _workflow("build.yml")
    last = re.search(r"^      attestations: write.*\n", wf, re.M).group(0)
    for more in ('      "issues": write\n', "\n      packages: write\n", "  # a word\n      packages: write\n", "      'pages' : write\n",
                 "        packages: write\n"):
        assert len(_rights(wf.replace(last, last + more))) == len(_rights(wf)) + 1, more
    assert (4, "write-all") in _rights(wf.replace("    steps:\n", "    permissions: write-all\n    steps:\n", 1))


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
    assert before.index("python3 tools/release_checks.py") < before.index("sort -V") < before.index('echo "publish=yes"')
    with open(os.path.join(os.path.dirname(ROOT), "tools", "release_checks.py"), encoding="utf-8") as fh:
        jobs = re.search(r"^JOBS = \((.+?)\)  ", fh.read(), re.M).group(1)
    for name in re.findall(r"os: \[(.+)\]", _workflow("tests.yml"))[0].split(", "):
        assert '"test (%s)"' % name in jobs, name
    # FTR-0012: exactly these rights, and the word of the look is what the steps after it run with (test_release_step.py)
    assert sorted(_rights(release)) == [(4, right) for right in RELEASE_RIGHTS]
    assert _rights(wf[:wf.index("\n  release:")]) == [(0, "contents:read")]                # and no other job has any of its own
    assert release.count("if: steps.look.outputs.publish == 'yes'") == 2


def test_the_files_of_the_updater_are_in_the_privacy_text():
    from fogtranslate import update as up
    with open(os.path.join(os.path.dirname(ROOT), "PRIVACY.md"), encoding="utf-8") as fh:
        german, english = fh.read().split("\n# Privacy Policy", 1)
    for name in (up.NOTE_FILE, up.REPAIR_FILE, ".git\\" + up.LOCK_FILE, ".venv\\" + up.LOCK_FILE, up.OWN_INDEX, up.RUN_FILE, "index.lock"):
        assert name in german and name in english, name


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


@pytest.mark.parametrize("own, expected", [(None, "1"), ("3", "3")])
def test_numpy_sets_no_memory_aside_for_a_thread_per_core(own, expected):
    """FTR-0033: OpenBLAS reserves tens of megabytes per thread when numpy loads – the package limits it first."""
    env = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"}
    if own:
        env["OPENBLAS_NUM_THREADS"] = own
    code = ("import sys, os, fogtranslate; assert 'numpy' not in sys.modules; "
            "print(os.environ['OPENBLAS_NUM_THREADS'])")
    out = subprocess.run([sys.executable, "-c", code], env=env, cwd=os.path.dirname(ROOT), capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == expected
