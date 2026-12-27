"""FTR-0012 (as in Fog Scout, FSC-0024): only a tested commit is released (.github/workflows/build.yml, job ``release``).

    GH_REPO=owner/name GITHUB_SHA=<commit> python tools/release_checks.py

Finds the run of ``tests.yml`` for exactly this commit – by the workflow's file, a push, on main – waits for it while it
is still going and wants every job in JOBS of that run to have succeeded. Before, the checks of the commit were read once
and known by their names alone: a release started too early stopped, and a check of the same name from another workflow or
event would have counted. GitHub's own word "success" for a run is not enough: a run with a skipped job has it too.

Exit code 0 = tested; 1 = no pass, with the reason as an ``::error::`` line. Reads through ``gh api`` (the job needs
``actions: read``), writes nothing. Standard library only."""
import json
import os
import re
import subprocess
import sys
import time

WORKFLOW = ".github/workflows/tests.yml"
JOBS = ("test (ubuntu-latest)", "test (windows-latest)")        # tests/test_release_checks.py compares them
# How long to wait at most: the jobs of tests.yml run side by side and take about two minutes; the rest is for a runner to
# become free. After that something hangs, and waiting on helps nobody.
LIMIT = 15 * 60
PAUSE = 30                # s between two questions
PER_PAGE = 100            # the most GitHub gives
MAX_PAGES = 20
TRIES = 5                 # so many failed questions in a row end it


class NotTested(Exception):
    """This commit must not be released; the text says why."""


class ApiError(Exception):
    """No usable answer this time."""


def gh_api(path):
    try:
        r = subprocess.run(["gh", "api", path], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ApiError(type(e).__name__) from e
    if r.returncode != 0:
        raise ApiError((r.stderr or "").strip()[-200:] or f"gh: {r.returncode}")
    try:
        return json.loads(r.stdout)
    except ValueError as e:
        raise ApiError("kein JSON") from e


def _line(text) -> str:
    """``text`` on one line, without control characters: what GitHub sends goes to the job's log, and a line of it
    beginning with ``::`` would be a command to the runner."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())


def _number(value, least=0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= least


def _pages(api, path, name) -> list:
    """Every entry of a list over all its pages: as many different ones (by their id) as GitHub counts, and the same
    count on every page – else it is no answer (a page given twice, a list that changed while it was read)."""
    out, ids, count = [], set(), None
    for page in range(1, MAX_PAGES + 1):
        answer = api(f"{path}&per_page={PER_PAGE}&page={page}")
        part = answer.get(name) if isinstance(answer, dict) else None
        total = answer.get("total_count") if isinstance(answer, dict) else None
        if not isinstance(part, list) or not all(isinstance(x, dict) and _number(x.get("id"), 1) for x in part) \
                or not _number(total):
            raise ApiError("Antwort in unbekannter Form")
        if count not in (None, total):
            raise ApiError(f"Liste hat sich beim Lesen geändert ({count} → {total})")
        out, count = out + part, total
        ids.update(x["id"] for x in part)
        if len(ids) != len(out) or len(out) > total:
            raise ApiError(f"Liste mit doppelten oder überzähligen Einträgen ({len(out)}, {len(ids)} verschiedene)")
        if len(out) == total:
            return out
        if not part:
            break
    raise ApiError(f"Liste unvollständig ({len(out)})")


def _newest_run(api, repo, sha):
    """The newest run of tests.yml for the push of ``sha`` to main, or None. The address already asks for just that;
    what a run is, is read from the run once more. One of them without usable numbers is no answer: passed over, a red
    run would leave the word to an older green one."""
    runs = _pages(api, f"repos/{repo}/actions/workflows/{os.path.basename(WORKFLOW)}/runs"
                       f"?head_sha={sha}&event=push&branch=main", "workflow_runs")
    mine = [r for r in runs if r.get("head_sha") == sha and r.get("event") == "push" and r.get("head_branch") == "main"
            and str(r.get("path")).split("@")[0] == WORKFLOW]
    if not all(_number(r.get("run_number"), 1) and _number(r.get("run_attempt"), 1) for r in mine):
        raise ApiError("Tests-Lauf ohne brauchbare Nummern")
    return max(mine, key=lambda r: r["run_number"], default=None)


def _job_state(job) -> str:
    state = f"{job.get('status')}/{job.get('conclusion')}"
    steps = job.get("steps")
    if state == "completed/success" and not (
            _number(job.get("runner_id"), 1) and isinstance(steps, list)
            and all(isinstance(s, dict) and all(isinstance(s.get(k), str) for k in ("name", "conclusion")) for s in steps)
            and any(s["conclusion"] == "success" for s in steps)):
        return state + ", aber ohne Runner oder Schritte"           # nothing ran (runner_id 0, no steps)
    return state


def _check_jobs(api, repo, run) -> None:
    """The jobs of ``run``; ApiError when one is of another run or commit, or it is not the same attempt any more after
    they were read (restarted meanwhile: the jobs may be those of the other one). A job's own ``run_attempt`` says nothing:
    after "Re-run failed jobs" the others keep the one they ran in."""
    run_id = run["id"]
    jobs = _pages(api, f"repos/{repo}/actions/runs/{run_id}/jobs?filter=latest", "jobs")
    now = api(f"repos/{repo}/actions/runs/{run_id}")
    if not isinstance(now, dict) or any(now.get(k) != run[k] for k in ("id", "run_attempt", "status", "conclusion")):
        raise ApiError(f"Tests-Lauf {run_id} hat sich beim Lesen geändert")
    if not all(_number(j.get("run_id"), 1) and j["run_id"] == run_id and j.get("head_sha") == run["head_sha"] for j in jobs):
        raise ApiError(f"Tests-Lauf {run_id}: Jobs eines anderen Laufs oder Commits")
    for name in JOBS:
        states = [_job_state(j) for j in jobs if j.get("name") == name]
        bad = next((s for s in states if s != "completed/success"), None if states else "fehlt")
        if bad:
            raise NotTested(f"Tests-Lauf {run_id}: Job „{name}“ nicht erfolgreich ({bad})")


def wait_for_tests(repo, sha, api=gh_api, sleep=time.sleep, clock=time.monotonic, say=print) -> int:
    """The id of the green run of tests.yml for ``sha``; raises NotTested."""
    def tell(text):
        say(_line(text))
    end, failed = clock() + LIMIT, 0
    while True:
        try:
            run = _newest_run(api, repo, sha)
            if run is None:
                raise NotTested(f"kein Lauf von tests.yml für {sha} (Push auf main)")
            state = f"{run.get('status')}/{run.get('conclusion')}"
            if run.get("status") == "completed":
                if run.get("conclusion") != "success":
                    raise NotTested(f"Tests-Lauf {run['id']} für {sha} nicht erfolgreich ({state})")
                _check_jobs(api, repo, run)
                last = _newest_run(api, repo, sha)               # right before the yes: none newer meanwhile?
                if last is None or any(last.get(k) != run[k] for k in ("id", "run_attempt", "status", "conclusion")):
                    raise ApiError(f"Tests-Lauf {run['id']} ist nicht mehr der neueste")
                tell(f"Tests-Lauf {run['id']} für {sha}: alle {len(JOBS)} Jobs grün")
                return run["id"]
            failed = 0
            tell(f"Tests-Lauf {run['id']} läuft noch ({state}) – warte")
        except ApiError as e:
            failed += 1
            tell(f"Abfrage fehlgeschlagen: {e}")
            if failed >= TRIES:
                raise NotTested(f"GitHub gibt keine brauchbare Antwort ({e})") from e
        if clock() + PAUSE > end:
            raise NotTested(f"Tests-Lauf für {sha} auch nach {LIMIT // 60} Minuten nicht fertig")
        sleep(PAUSE)


def main() -> int:
    repo, sha = os.environ.get("GH_REPO", ""), os.environ.get("GITHUB_SHA", "")
    try:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise NotTested("GH_REPO oder GITHUB_SHA fehlt")
        wait_for_tests(repo, sha)
    except NotTested as e:
        print(f"::error::{_line(e)} – nichts veröffentlicht")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
