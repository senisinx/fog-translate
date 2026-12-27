"""FTR-0012 (as in Fog Scout, FSC-0024): before a release is published, tools/release_checks.py finds the run of tests.yml for exactly this commit
(a push to main), waits a bounded time for it and wants every job of it green. GitHub's answers are made up here;
nothing goes out."""
import itertools
import json
import os
import re
import sys
import types
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import release_checks as rc  # noqa: E402

REPO, SHA, OTHER = "senisinx/fog-translate", "a" * 40, "b" * 40
LINUX, WINDOWS = JOBS = ("test (ubuntu-latest)", "test (windows-latest)")


def _run(state="success", **kw):
    """A run of tests.yml: ``state`` = its conclusion, or a status while it is not through."""
    waiting = state in ("queued", "in_progress", "waiting", "pending", "requested")
    return dict({"id": 7, "run_number": 70, "run_attempt": 1, "path": ".github/workflows/tests.yml", "event": "push",
                 "head_branch": "main", "head_sha": SHA, "status": state if waiting else "completed",
                 "conclusion": None if waiting else state},
                **kw)


def _job(name, end="success", **kw):
    return dict({"id": next(_ids), "name": name, "run_id": 7, "head_sha": SHA, "run_attempt": 1,
                 "status": "completed", "conclusion": end, "runner_id": 21,
                 "steps": [{"name": "Set up job", "status": "completed", "conclusion": "success"}]}, **kw)


_ids = itertools.count(1000)


def _jobs(**other):
    return [_job(n, other.get(n, "success")) for n in JOBS]


class GitHub:
    """Answers as the REST API does, in pages; ``rounds`` = the runs it lists, one entry per time it is asked (the last
    one stays). It ignores the filters of the address: what a run is has to be read from the run itself. ``jobs`` = the
    jobs of every run, or {run id: jobs}; ``again`` = what a run asked for by its id is by then, one entry per time
    (else as it was listed)."""

    def __init__(self, *rounds, jobs=None, again=()):
        self.rounds, self.jobs = list(rounds), _jobs() if jobs is None else jobs
        self.again, self.listed = list(again), {}
        self.asked, self.now = [], 0.0

    def api(self, path):
        self.asked.append(path)
        url = urlsplit(path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        page, per = int(query.get("page", 1)), int(query.get("per_page", 30))
        if url.path == f"repos/{REPO}/actions/workflows/tests.yml/runs":
            assert (query["head_sha"], query["event"], query["branch"]) == (SHA, "push", "main")
            name, found = "workflow_runs", self.rounds[0]
            if len(self.rounds) > 1 and (isinstance(found, Exception) or page * per >= len(found)):
                self.rounds.pop(0)
            if not isinstance(found, Exception):
                self.listed.update({r.get("id"): r for r in found})
        elif one := re.fullmatch(rf"repos/{REPO}/actions/runs/(\d+)", url.path):
            return self.again.pop(0) if self.again else self.listed[int(one[1])]
        else:
            one = re.fullmatch(rf"repos/{REPO}/actions/runs/(\d+)/jobs", url.path)
            assert one, path
            assert query["filter"] == "latest"
            name, found = "jobs", self.jobs[int(one[1])] if isinstance(self.jobs, dict) else self.jobs
            found = [{**j, "run_id": int(one[1])} if j["run_id"] == 7 else j for j in found]      # 7: of the run asked for
        if isinstance(found, Exception):
            raise found
        return {"total_count": len(found), name: found[(page - 1) * per:page * per]}

    def sleep(self, seconds):
        assert seconds > 0
        self.now += seconds

    def check(self):
        return rc.wait_for_tests(REPO, SHA, api=self.api, sleep=self.sleep, clock=lambda: self.now, say=lambda _t: None)


def test_a_green_run_passes_at_once():
    hub = GitHub([_run()])
    assert hub.check() == 7 and hub.now == 0


@pytest.mark.parametrize("state", ["queued", "in_progress", "waiting", "pending", "requested"])
def test_a_run_that_is_still_going_is_waited_for(state):
    hub = GitHub([_run(state)], [_run(state)], [_run()])
    assert hub.check() == 7 and 0 < hub.now < rc.LIMIT


@pytest.mark.parametrize("end", ["failure", "cancelled", "timed_out", "skipped", "neutral", "action_required", "stale",
                                 "startup_failure", None])
def test_a_run_that_ends_any_other_way_than_green_stops_the_release(end):
    done = _run("failure", conclusion=end)
    with pytest.raises(rc.NotTested, match="nicht erfolgreich"):
        GitHub([_run("in_progress")], [done]).check()
    with pytest.raises(rc.NotTested, match="nicht erfolgreich"):
        GitHub([done]).check()


NOT_THE_RUN = {
    "none": [],
    "another event": [_run(event="pull_request")],
    "by hand": [_run(event="workflow_dispatch")],
    "another branch": [_run(head_branch="develop")],
    "another commit": [_run(head_sha=OTHER)],
    "another workflow of the same name": [_run(path=".github/workflows/other.yml", name="Tests")],
}


@pytest.mark.parametrize("what", NOT_THE_RUN)
def test_only_the_push_of_this_commit_to_main_counts(what):
    hub = GitHub(NOT_THE_RUN[what])
    with pytest.raises(rc.NotTested, match="kein Lauf"):
        hub.check()
    assert hub.now == 0                                               # a run that is not there is not waited for


@pytest.mark.parametrize("job", JOBS)
@pytest.mark.parametrize("end", ["skipped", "cancelled", "failure", None])
def test_every_expected_job_has_to_be_green_itself(job, end):
    """GitHub calls a run with a skipped job successful all the same."""
    with pytest.raises(rc.NotTested, match=re.escape(f"„{job}“")):
        GitHub([_run()], jobs=_jobs(**{job: end})).check()


def test_a_job_that_is_missing_stops_the_release():
    with pytest.raises(rc.NotTested, match=r"test \(windows-latest\).*fehlt"):
        GitHub([_run()], jobs=_jobs()[:-1]).check()


def test_two_jobs_of_one_name_both_have_to_be_green():
    twice = _jobs() + [_job(LINUX, "failure")]
    with pytest.raises(rc.NotTested):
        GitHub([_run()], jobs=twice).check()
    with pytest.raises(rc.NotTested):
        GitHub([_run()], jobs=twice[::-1]).check()


def test_the_answer_is_read_to_its_last_page():
    others = [_run("failure", id=1000 + n, run_number=n, event="pull_request") for n in range(rc.PER_PAGE * 2)]
    fill = [_job(f"more {n}") for n in range(rc.PER_PAGE)]
    assert GitHub(others + [_run(run_number=900)], jobs=fill + _jobs()).check() == 7
    with pytest.raises(rc.NotTested, match="windows"):                 # a red job on the second page is seen
        GitHub([_run()], jobs=fill + _jobs(**{WINDOWS: "failure"})).check()


def test_of_several_runs_the_newest_one_counts():
    old, new = _run(id=1, run_number=5), _run("failure", id=2, run_number=6)
    for order in ([old, new], [new, old]):
        with pytest.raises(rc.NotTested):
            GitHub(order).check()
    assert GitHub([_run("cancelled", id=1, run_number=5), _run(id=2, run_number=6)]).check() == 2
    both = [_run(id=1, run_number=5), _run(id=2, run_number=6)]          # and its jobs, not those of the other
    assert GitHub(both, jobs={1: _jobs(**{WINDOWS: "failure"}), 2: _jobs()}).check() == 2
    with pytest.raises(rc.NotTested, match=re.escape("Lauf 2: Job „%s“" % WINDOWS)):
        GitHub(both, jobs={1: _jobs(), 2: _jobs(**{WINDOWS: "failure"})}).check()


def test_the_wait_has_an_end():
    hub = GitHub([_run("in_progress")])
    with pytest.raises(rc.NotTested, match="nach .* Minuten"):
        hub.check()
    assert rc.LIMIT - rc.PAUSE <= hub.now <= rc.LIMIT


def test_a_short_failure_of_github_is_asked_again_a_lasting_one_ends_it():
    assert GitHub(rc.ApiError("502"), [_run("in_progress")], rc.ApiError("502"), [_run()]).check() == 7
    hub = GitHub(rc.ApiError("502"))
    with pytest.raises(rc.NotTested, match="502"):
        hub.check()
    assert hub.now < rc.LIMIT / 2


@pytest.mark.parametrize("answer", [None, [], {}, {"total_count": 1}, {"total_count": 1, "workflow_runs": "x"},
                                    {"total_count": True, "workflow_runs": [_run()]},
                                    {"total_count": -1, "workflow_runs": [_run()]},
                                    {"total_count": 0, "workflow_runs": [_run()]},
                                    {"total_count": 2, "workflow_runs": [_run(), _run()]},
                                    {"total_count": 1, "workflow_runs": [_run(id="7")]},
                                    {"total_count": 1, "workflow_runs": [None]}])
def test_an_answer_of_another_form_is_no_pass(answer):
    hub = GitHub([_run()])
    real = hub.api
    hub.api = lambda path: answer if "/workflows/" in path else real(path)
    with pytest.raises(rc.NotTested, match="keine brauchbare Antwort"):
        hub.check()


def _paged(pages):
    """The list of runs as these pages; every other question as usual."""
    hub = GitHub([_run()])
    real = hub.api

    def api(path):
        if "/workflows/" not in path:
            return real(path)
        page = int(parse_qs(urlsplit(path).query)["page"][0])
        return pages[page - 1] if page <= len(pages) else {"total_count": pages[-1]["total_count"], "workflow_runs": []}
    hub.api = api
    return hub


def test_a_list_is_complete_only_with_as_many_different_entries_as_github_counts():
    def page(total, *ids):
        return {"total_count": total, "workflow_runs": [_run(id=i, run_number=i) for i in ids]}
    hub = _paged([page(2, 6), page(2, 7)])
    hub.listed[7] = _run(run_number=7)
    assert hub.check() == 7
    for pages in ([page(3, 7), page(3, 7), page(3, 7)],                     # the same page again and again
                  [page(3, 7)], [page(2, 7), page(3, 8), page(3, 9)],       # fewer; the count changed on the way
                  [page(1, 7, 8)]):                                         # more than it counts
        with pytest.raises(rc.NotTested, match="keine brauchbare Antwort"):
            _paged(pages).check()


@pytest.mark.parametrize("kw", [{"runner_id": 0}, {"runner_id": None}, {"steps": []}, {"steps": None}, {"runner_id": True}])
def test_a_job_no_runner_worked_on_is_not_green(kw):
    """CLAUDE.md: a job with runner_id 0 and no steps ran nothing, whatever its conclusion says."""
    jobs = _jobs()
    jobs[1].update(kw)
    with pytest.raises(rc.NotTested, match=r"„test \(windows-latest\)“.*ohne Runner"):
        GitHub([_run()], jobs=jobs).check()


def test_run_and_jobs_belong_to_the_same_attempt():
    """Someone restarts the run between the two questions: the jobs read are not those of the run that was judged."""
    going = _run("in_progress", run_attempt=2)
    hub = GitHub([_run()], [going], [_run("failure", run_attempt=2)], again=[going])
    with pytest.raises(rc.NotTested, match="nicht erfolgreich"):
        hub.check()
    hub = GitHub([_run()], [going], [_run(run_attempt=2)], again=[going])
    assert hub.check() == 7 and hub.now > 0
    hub = GitHub([_run()], [_run(run_attempt=2)], jobs=_jobs(), again=[_run(run_attempt=2)])
    assert hub.check() == 7 and hub.now > 0                               # through again already – asked anew all the same
    assert GitHub([_run()], [_run()], again=[None]).check() == 7           # no usable answer: once more
    with pytest.raises(rc.NotTested, match="keine brauchbare Antwort"):
        GitHub([_run(run_attempt=None)]).check()


@pytest.mark.parametrize("bad", [None, "71", True, 0, -1, 1.5])
@pytest.mark.parametrize("field", ["run_number", "run_attempt", "id"])
def test_a_run_of_this_commit_without_usable_numbers_is_not_passed_over(field, bad):
    """The newer red run fell out of the choice, and the older green one let the release through."""
    broken = _run("failure", id=8, run_number=71)
    broken[field] = bad
    for order in ([_run(), broken], [broken, _run()]):
        with pytest.raises(rc.NotTested, match="keine brauchbare Antwort"):
            GitHub(order).check()
    del broken[field]
    with pytest.raises(rc.NotTested, match="keine brauchbare Antwort"):
        GitHub([_run(), broken]).check()
    assert GitHub([_run(), broken], [_run()]).check() == 7                    # usable when asked again
    other = _run("failure", id=8, run_number=71, event="pull_request")          # not a run that matters: no reason to stop
    if field != "id":
        assert GitHub([_run(), {**other, field: bad}]).check() == 7


@pytest.mark.parametrize("kw", [{"run_id": 6}, {"run_id": None}, {"run_id": "7"}, {"head_sha": OTHER}, {"head_sha": None}])
def test_a_job_of_another_run_or_commit_does_not_count(kw):
    jobs = _jobs()
    jobs[1].update(kw)
    with pytest.raises(rc.NotTested, match="keine brauchbare Antwort"):
        GitHub([_run()], jobs=jobs).check()


def test_after_a_restart_of_some_jobs_the_others_keep_their_attempt():
    jobs = _jobs()
    jobs[1]["run_attempt"] = 2
    assert GitHub([_run(run_attempt=2)], jobs=jobs).check() == 7


@pytest.mark.parametrize("steps", [[None], ["x"], [{}], [{"name": "pytest"}], [{"name": 1, "conclusion": "success"}],
                                   [{"name": "pytest", "conclusion": "skipped"}],
                                   [{"name": "pytest", "conclusion": "success"}, None]])
def test_steps_are_entries_with_a_name_and_a_result_and_one_of_them_ran(steps):
    jobs = _jobs()
    jobs[1]["steps"] = steps
    with pytest.raises(rc.NotTested, match=r"„test \(windows-latest\)“.*ohne Runner oder Schritte"):
        GitHub([_run()], jobs=jobs).check()
    jobs[1]["steps"] = [{"name": "pyflakes", "conclusion": "skipped"}, {"name": "pytest", "conclusion": "success"}]
    assert GitHub([_run()], jobs=jobs).check() == 7


def test_a_newer_run_that_begins_while_the_jobs_are_read_counts():
    newer = _run("failure", id=8, run_number=71)
    with pytest.raises(rc.NotTested, match="Tests-Lauf 8 .*nicht erfolgreich"):
        GitHub([_run()], [_run(), newer]).check()
    hub = GitHub([_run()], [_run(), {**newer, "status": "in_progress", "conclusion": None}],
                 [_run(), {**newer, "conclusion": "success"}])
    assert hub.check() == 8


def test_every_line_of_the_output_is_one_line():
    """A line break in GitHub's text could begin a workflow command (``::set-output``…) in the job's log."""
    said = []
    hub = GitHub(rc.ApiError("502\n::error::x\r\n\x1b[31m::add-mask::y\u2028z"), [_run()])
    assert rc.wait_for_tests(REPO, SHA, api=hub.api, sleep=hub.sleep, clock=lambda: hub.now, say=said.append) == 7
    assert len(said) == 2 and all(len(t.splitlines()) == 1 and t.isprintable() and not t.startswith("::") for t in said)
    assert "502 ::error::x" in said[0]


def test_gh_is_asked_as_a_program_and_its_answer_read(monkeypatch):
    calls, answer = [], types.SimpleNamespace(returncode=0, stdout='{"a": "ü"}', stderr="")

    def run(args, **kw):
        calls.append((args, kw))
        if isinstance(answer.returncode, Exception):
            raise answer.returncode
        return answer
    monkeypatch.setattr(rc.subprocess, "run", run)
    assert rc.gh_api("repos/x/y?per_page=1&page=2") == {"a": "ü"}
    (args, kw), = calls
    assert args == ["gh", "api", "repos/x/y?per_page=1&page=2"] and kw["timeout"] == 60 and not kw.get("shell")
    for code, out, err, says in ((1, json.dumps({"a": 1}), "gh: Not Found (HTTP 404)", "404"), (4, "", "", "gh: 4"),
                                 (0, "<html>", "", "JSON"), (0, "", "", "JSON"),
                                 (FileNotFoundError("gh"), "", "", "FileNotFoundError"),
                                 (rc.subprocess.TimeoutExpired("gh", 60), "", "", "TimeoutExpired")):
        answer.returncode, answer.stdout, answer.stderr = code, out, err
        with pytest.raises(rc.ApiError, match=says):
            rc.gh_api("x")


def test_the_expected_jobs_are_those_of_tests_yml():
    with open(os.path.join(ROOT, ".github", "workflows", "tests.yml"), encoding="utf-8") as fh:
        tests = fh.read()
    assert re.findall(r"^  ([\w-]+):$", tests[tests.index("\njobs:\n"):], re.M) == ["test"]                # no job left out
    assert re.findall(r"^      matrix:\n((?: {8}.+\n)+)", tests, re.M) == ["        os: [ubuntu-latest, windows-latest]\n"]
    assert "\n    name:" not in tests                                  # else the jobs would not be called „test (<os>)“
    assert rc.JOBS == JOBS == tuple("test (%s)" % x for x in ("ubuntu-latest", "windows-latest"))


def test_the_job_outlasts_the_wait():
    with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as fh:
        release = fh.read().split("\n  release:\n", 1)[1]
    minutes = int(re.search(r"^    timeout-minutes: (\d+)", release, re.M).group(1))
    assert rc.LIMIT == 15 * 60 and rc.LIMIT + 5 * 60 <= minutes * 60 <= 25 * 60


def test_the_command_ends_with_one_when_it_is_no_pass(monkeypatch, capsys):
    monkeypatch.setenv("GH_REPO", REPO)
    monkeypatch.setenv("GITHUB_SHA", SHA)

    def no(repo, sha):
        assert (repo, sha) == (REPO, SHA)
        raise rc.NotTested("x\ny")
    monkeypatch.setattr(rc, "wait_for_tests", no)
    assert rc.main() == 1
    assert capsys.readouterr().out == "::error::x y – nichts veröffentlicht\n"
    monkeypatch.setattr(rc, "wait_for_tests", lambda repo, sha: 7)
    assert rc.main() == 0
    monkeypatch.setenv("GITHUB_SHA", "main")
    assert rc.main() == 1
