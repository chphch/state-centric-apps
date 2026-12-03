"""Run the story set built from the latest API (api_features.py) for apps one at a time, through the account's usage
limits (../README.md, 지원되는 story 의 궤적).

    python3 run_api_set.py <app> [<app> ...] [--notify <Happy conversation>]   # the apps in this order
    python3 run_api_set.py <app> ... --start-at 00:02 --wait-lock   # start at a time an account's limit resets, and
                                                                    # after a runner already running has ended

Each app goes through these steps in order (../run.py, stage api-set):

    api_features.py all · stories.py write, classify · matrix.py columns, mark, mark-x · api_support.py for the API,
    for the first release ported to ExoApp, and both again for the X stories · api_support.py --state-only, which
    judges again the first release's stories that used an App code function, for the agent that only writes state
    (S and X) · trajectory.py · add_release.py (the
    release added to the measured ones, picked from the app's git history: code_ops.py) · describe_added.py (that
    release's API description, and its minimal library where an interface hands outside code the app's objects, made
    by the code that made the other releases' into ../inputs/<app>/releases/<tag>/: ../inputs/README.md) ·
    api_support.py again, for the S and the X stories, which judges the added release · trajectory.py again ·
    plot_api_set.py (and --slide for a deck, --grid for a deck slide that gathers several apps)

Every step skips itself when its output exists, and every model answer is saved in ../apps/<app>/api_set/cache/ as it
arrives (stories.ask), so a step run again calls the model only for the answers it does not have yet. A step that
stops on the account's usage limit (stories.LimitReached) is run again once a call goes through: the runner waits
until the reset the CLI named, but checks at least every --wait-cap seconds with one small call (PROBE), because the
account switcher may move to another account with room before that reset. A step that fails for another reason is run
again after --fail-wait seconds, at most FAIL_TRIES times in a row; then the runner stops. Stopping the runner at any
point and starting it again with the same apps carries on from the first step not done.

Progress goes to ../logs/run_api_set.log with each step's own output (the folder keeps itself out of git); one runner
runs at a time (../logs/run_api_set.lock). With --notify, a message goes to that Happy conversation when an app is
done, when all are done, and when the runner stops on a failure. Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import stories as st

HERE = Path(__file__).resolve().parent
LOGS = st.HERE / "logs"
LOG, LOCK = LOGS / "run_api_set.log", LOGS / "run_api_set.lock"
FAIL_TRIES = 6
PROBE = "Answer with the single word OK."  # a call that only shows whether calls go through; its answer is not used
KST = dt.timezone(dt.timedelta(hours=9))  # the CLI names reset times in the machine's zone (Asia/Seoul)
CLIENT = Path.home() / ".claude" / "hooks" / "lib" / "happy-agent-client.js"


def steps(app: str) -> list[tuple[str, list[str]]]:
    py = [sys.executable]
    return [("operations to features", py + ["api_features.py", "all", app]),
            ("stories", py + ["stories.py", "write", "--app", app]),
            ("S, X or U", py + ["stories.py", "classify", "--app", app]),
            ("columns", py + ["matrix.py", "columns", app]),
            ("marks", py + ["matrix.py", "mark", app]),
            ("marks of X stories", py + ["matrix.py", "mark-x", app]),
            ("API support", py + ["api_support.py", app]),
            ("first release on ExoApp", py + ["api_support.py", app, "--way", "exoapp-first"]),
            ("API support of X stories", py + ["api_support.py", app, "--cls", "X"]),
            ("first release on ExoApp, X stories", py + ["api_support.py", app, "--way", "exoapp-first", "--cls", "X"]),
            ("first release on ExoApp, judged again for the state-only agent",
             py + ["api_support.py", app, "--way", "exoapp-first", "--state-only"]),
            ("first release on ExoApp, X stories, judged again for the state-only agent",
             py + ["api_support.py", app, "--way", "exoapp-first", "--cls", "X", "--state-only"]),
            ("trajectory", py + ["trajectory.py", app]),
            ("added release", py + ["add_release.py", app]),
            ("API description of the added release", py + ["describe_added.py", app]),
            ("API support at the added release", py + ["api_support.py", app]),
            ("API support of X stories at the added release", py + ["api_support.py", app, "--cls", "X"]),
            ("trajectory with the added release", py + ["trajectory.py", app]),
            ("state schema of every measured release", py + ["release_states.py", app]),
            ("every later release on ExoApp", py + ["api_support.py", app, "--way", "exoapp-release"]),
            ("every later release on ExoApp, X stories",
             py + ["api_support.py", app, "--way", "exoapp-release", "--cls", "X"]),
            # the S stories the cells left without a mark, judged like the others (feasible.py's count needs a verdict)
            ("API support of the stories without a mark", py + ["api_support.py", app, "--cls", "N"]),
            ("first release on ExoApp, stories without a mark",
             py + ["api_support.py", app, "--way", "exoapp-first", "--cls", "N"]),
            ("first release on ExoApp, stories without a mark, judged again for the state-only agent",
             py + ["api_support.py", app, "--way", "exoapp-first", "--cls", "N", "--state-only"]),
            # judging support by feasible agent action trajectories (feasible.py, ../README.md §feasible 한 trajectory 로 판정)
            ("marks from a SQL trajectory per story", py + ["feasible.py", "mark", app]),
            ("the latest version's items each release holds", py + ["feasible.py", "map", app]),
            ("the first release's state judgments as trajectories",
             py + ["feasible.py", "recheck", app, "--only", "start_support", "start_support_x", "start_support_n"]),
            ("the API judgments as trajectories, the server operator's tools left out",
             py + ["feasible.py", "recheck", app, "--only", "api_support", "api_support_x", "api_support_n"]),
            # with the sorting prompts every sort was made with (feasible.NEVER_PROMPTS)
            ("stories with nowhere in the state to keep what they need",
             py + ["feasible.py", "never", app, "--never-prompt", "2026-11-30"]),
            ("the per-release state judgments the count needs", py + ["feasible.py", "release", app]),
            ("trajectory with the state of every release", py + ["trajectory.py", app]),
            ("the first experiment's points", py + ["feasible.py", "place", app]),
            ("host and plug-in tools of the API descriptions", py + ["feasible.py", "admin", app]),
            ("figure", [shutil.which("uv") or "uv", "run", "plot_api_set.py", app]),
            ("figure for a deck", [shutil.which("uv") or "uv", "run", "plot_api_set.py", app, "--slide"]),
            ("figure for a deck's grid slide", [shutil.which("uv") or "uv", "run", "plot_api_set.py", app, "--grid"])]


def log(msg: str) -> None:
    line = f"{dt.datetime.now(KST):%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with LOG.open("a") as f:
        f.write(line + "\n")


def notify(to: str | None, text: str) -> None:
    if not to:
        return
    try:
        subprocess.run([shutil.which("node") or "node", str(CLIENT), "send", to, "--text", text],
                       capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        log(f"notify failed: {e}")


def reset_time(text: str, now: dt.datetime) -> dt.datetime | None:
    """When the limit the CLI's message names resets: "resets 9:20pm" or "resets Nov 19 at 10am" (its zone)."""
    m = re.search(r"resets (?:([A-Z][a-z]{2}) (\d{1,2}) at )?(\d{1,2})(?::(\d{2}))?\s*([ap]m)", text, re.I)
    if not m:
        return None
    mon, day, hour, minute, half = m.groups()
    t = now.replace(hour=int(hour) % 12 + (12 if half.lower() == "pm" else 0), minute=int(minute or 0), second=0,
                    microsecond=0)
    if mon:
        t = t.replace(month=dt.datetime.strptime(mon, "%b").month, day=int(day))
        if t < now - dt.timedelta(days=1):
            t = t.replace(year=t.year + 1)
    elif t <= now:
        t += dt.timedelta(days=1)
    return t


def probe() -> str | None:
    """None when a call goes through; otherwise what the CLI said."""
    try:
        st.llm.claude(PROBE, PROBE, effort="low", retries=1)
        return None
    except RuntimeError as e:
        return str(e)


def wait_for_room(text: str, cap: int) -> None:
    """Wait until a call goes through: until the reset the message names, checking at least every cap seconds."""
    while True:
        now = dt.datetime.now(KST)
        reset = reset_time(text, now)
        wait = cap if reset is None else min(cap, max(60, (reset - now).total_seconds() + 60))
        log(f"usage limit: {text.strip().splitlines()[-1][:160]}; next check "
            f"{now + dt.timedelta(seconds=wait):%H:%M}" + (f" (reset {reset:%m-%d %H:%M})" if reset else ""))
        time.sleep(wait)
        said = probe()
        if said is None:
            log("a call goes through again")
            return
        if not st.LIMIT_WORDS.search(said):
            log(f"the check call failed otherwise: {said[:200]}")
        text = said


def run_step(cmd: list[str], env: dict) -> tuple[int, str]:
    """Run one step, copying its output into the log as it comes; its return code and output."""
    p = subprocess.Popen(cmd, cwd=HERE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         bufsize=1)
    lines = []
    with LOG.open("a") as f:
        for line in p.stdout:
            f.write("  | " + line)
            f.flush()
            lines.append(line)
    return p.wait(), "".join(lines)


def app_summary(app: str) -> str:
    d = st.app_dir(app)
    t = json.loads((d / "trajectory.json").read_text())
    a = t["area"]
    calls = st.read_jsonl(d / "calls.jsonl")
    return (f"{st.APPS[app]['name']}: story {t['n']} (S {t['n_s']}, X {t['n_x']}), {t['start']} supported at the "
            f"start; area ExoApp earliest {a['earliest']:.3f}, random median {a['random_median']:.3f}, API order "
            f"{a['real']:.3f}, latest {a['latest']:.3f}, API {a['api']:.3f}; {len(calls)} calls, "
            f"${sum(c.get('cost_usd') or 0 for c in calls):.1f} at API list price; figure "
            f"experiments/story_support/apps/{app}/{st.STORY_SET}/trajectory.png")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("apps", nargs="+", choices=list(st.APPS))
    ap.add_argument("--notify", help="a Happy conversation to tell when an app is done or the runner stops")
    ap.add_argument("--wait-cap", type=int, default=600, help="seconds between checks while the limit holds")
    ap.add_argument("--fail-wait", type=int, default=600, help="seconds before a failed step is run again")
    ap.add_argument("--start-at", help="HH:MM (Asia/Seoul): wait until the next such time before starting")
    ap.add_argument("--wait-lock", action="store_true", help="when another runner runs, wait for it to end instead of "
                                                             "stopping")
    a = ap.parse_args()
    LOGS.mkdir(parents=True, exist_ok=True)
    keep_out = LOGS / ".gitignore"  # the folder stays out of git: every model call is in apps/<app>/api_set/calls.jsonl
    if not keep_out.exists():
        keep_out.write_text("# The runner's progress lines (run_api_set.py); every model call is in calls.jsonl\n*\n")
    if a.start_at:
        now = dt.datetime.now(KST)
        hour, minute = map(int, a.start_at.split(":"))
        start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        start += dt.timedelta(days=1) if start <= now else dt.timedelta(0)
        log(f"waiting to start {', '.join(a.apps)} at {start:%m-%d %H:%M} (pid {os.getpid()})")
        time.sleep((start - now).total_seconds())
    lock = LOCK.open("a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.seek(0)
        holder = lock.read().strip() or "?"
        if not a.wait_lock:
            sys.exit(f"another run_api_set.py runs (pid {holder}); {LOCK}")
        log(f"waiting for the runner with pid {holder} to end before starting {', '.join(a.apps)}")
        fcntl.flock(lock, fcntl.LOCK_EX)
    lock.seek(0)
    lock.truncate()
    lock.write(str(os.getpid()))
    lock.flush()
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    log(f"start: {', '.join(a.apps)} ({env.get('STORY_WORKERS', '4')} calls at a time, pid {os.getpid()})")
    for app in a.apps:
        log(f"{app}: start")
        for name, cmd in steps(app):
            fails = 0
            while True:
                started = time.time()
                rc, out = run_step(cmd, env)
                took = f"{(time.time() - started) / 60:.1f} min"
                if rc == 0:
                    log(f"{app}: {name} done ({took})")
                    break
                limit = re.findall(r"LimitReached: (.*)", out)
                if limit:
                    log(f"{app}: {name} stopped on the usage limit ({took}); its answers so far are saved")
                    wait_for_room(limit[-1], a.wait_cap)
                    continue
                fails += 1
                last = out.strip().splitlines()[-1][:300] if out.strip() else f"return code {rc}"
                log(f"{app}: {name} failed ({fails}/{FAIL_TRIES}, {took}): {last}")
                if fails >= FAIL_TRIES:
                    notify(a.notify, f"[run_api_set] {app}: '{name}' failed {fails} times in a row, the runner "
                                     f"stopped. Last line: {last} (log experiments/story_support/logs/run_api_set.log)")
                    sys.exit(1)
                time.sleep(a.fail_wait)
        summary = app_summary(app)
        log(f"{app}: done. {summary}")
        notify(a.notify, f"[run_api_set] {app} done. {summary}")
    log("all done")
    notify(a.notify, f"[run_api_set] all done: {', '.join(a.apps)}")


if __name__ == "__main__":
    main()
