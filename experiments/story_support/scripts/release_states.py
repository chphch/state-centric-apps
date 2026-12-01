"""The state schema of every measured release ported to ExoApp (../README.md, 지원되는 story 의 궤적, 측정 릴리스마다 가진
state), put into ../inputs/<app>/releases/<tag>/exoapp/state_schema/<tag>.md, where the first and the latest one already
are.

    python3 release_states.py <app> [<app> ...]

The ports of the measured releases come from the earlier release comparison, as the first and the latest one did:
  dated    a release of ../inputs/<app>/versions.json: its port as committed at PORTS_COMMIT, read with git show
           (experiments/release_coverage/apps/<app>/releases/<tag>/exoapp/state_schema/<tag>.md);
  added    the release add_release.py added (../apps/<app>/api_set/added.json): its port in the worktree of commit
           describe_added.COMMIT, where describe_added.py ran that commit's exoapp_port.py for the added releases whose
           interfaces hand outside code the app's objects; for the others this runs the same exoapp_port.py with the
           same settings, so every added release is ported by that commit's code (claude-opus-5-5 · high).
Each copy is recorded in ../inputs/<app>/origin.json. The calls of a port run here are added to the release's
../inputs/<app>/releases/<tag>/api/calls.jsonl, beside the calls that made its API description: the port's sessions
from that commit's calls file and one row per call of its basis reader, as describe_added.py records them. A release
whose copy is in ../inputs/ is skipped, so a rebuild from the frozen files (../run.py repro-check) needs neither git,
the worktree nor a model.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys

import describe_added as da
import stories as st

PORTS_COMMIT = "04b3a811d9bb09fdb0a8c46453e0faffd40d7055"  # the commit the first and latest releases' ports came from
NOT_PORTED = {"tasksorg": {"4.6.9": "the port stopped at a usage limit before it was done (2026-11-24); feasible.py "
                                    "takes this release to hold what 4.6.8, eleven days older, holds"}}
"""Measured releases left without a port, and why: skipped here, so that a rebuild from the frozen files needs no
model for them (feasible.py map_ says how the count treats them)."""


def schema_path(app: str, tag: str):
    return st.INPUTS / app / "releases" / tag / "exoapp" / "state_schema" / f"{tag}.md"


def port_calls(app: str, tag: str) -> list[str]:
    """The calls of the added release's port in the worktree: its sessions and one row per basis call (describe_added)."""
    stem = "".join(c if c.isalnum() or c in "._-" else "_" for c in tag)
    calls = [line for line in (da.RC / "apps" / app / "calls.sequences.jsonl").read_text().splitlines() if line.strip()
             and (c := json.loads(line))["step"].split(".")[0] == "exoapp_port"
             and (c.get("tag") == tag or c.get("cwd", "").rstrip("/").endswith("/" + stem))
             and c.get("commit") == da.COMMIT]
    basis = da.RC / "apps" / app / "releases" / tag / "exoapp" / "state_schema" / f"{stem}.basis.jsonl"
    if basis.exists():
        calls += [json.dumps({"step": "exoapp_port.basis", "kind": "basis_call", "tag": tag, "id": j["id"],
                              **j["made_by"]}, ensure_ascii=False)
                  for j in map(json.loads, filter(str.strip, basis.read_text().splitlines()))
                  if "cost_usd" in j["made_by"] and j["made_by"].get("commit") == da.COMMIT]
    return calls


def put(app: str) -> None:
    st.set_app(app)
    added = json.loads((st.OUT / "added.json").read_text())["tag"]
    origin = st.origin(app)
    save = lambda: (st.INPUTS / app / "origin.json").write_text(json.dumps(origin, ensure_ascii=False, indent=1) + "\n")
    # The added release last, so that the copies of the dated ones do not wait for its port.
    for v in sorted(st.measured(app), key=lambda v: v["tag"] == added):
        tag = v["tag"]
        dst = schema_path(app, tag)
        if dst.exists():
            continue
        if tag in NOT_PORTED.get(app, {}):
            print(f"{app} {tag}: not ported ({NOT_PORTED[app][tag]})", flush=True)
            continue
        rel = f"releases/{tag}/exoapp/state_schema/{tag}.md"
        dst.parent.mkdir(parents=True, exist_ok=True)
        if tag != added:
            src = f"experiments/release_coverage/apps/{app}/{rel}"
            text = subprocess.run(["git", "-C", str(da.REPO), "show", f"{PORTS_COMMIT}:{src}"], capture_output=True,
                                  text=True, check=True).stdout
            dst.write_text(text)
            origin[rel] = {"from": src, "commit": PORTS_COMMIT}
            save()
            print(f"{app} {tag}: copied from {PORTS_COMMIT[:8]}", flush=True)
            continue
        da.worktree()
        src = da.RC / "apps" / app / rel
        ported_here = not src.exists()
        if ported_here:
            da.run(["python3", "exoapp_port.py", app, "--tags", tag])
        shutil.copyfile(src, dst)
        origin[rel] = {"from": f"experiments/release_coverage/apps/{app}/{rel}", "commit": da.COMMIT,
                       "run": "release_states.py: that commit's exoapp_port.py with this tag added to its versions.json"
                       if ported_here else "describe_added.py: that commit's code with this tag added to its "
                                           "versions.json"}
        if ported_here:
            calls_path = st.INPUTS / app / "releases" / tag / "api" / "calls.jsonl"
            have = set(calls_path.read_text().splitlines()) if calls_path.exists() else set()
            new = [c for c in port_calls(app, tag) if c not in have]
            with calls_path.open("a") as f:
                f.write("".join(c + "\n" for c in new))
            cost = sum(json.loads(c).get("cost_usd") or 0 for c in new)
            print(f"{app} {tag}: ported, {len(new)} calls ${cost:.2f}")
        else:
            print(f"{app} {tag}: copied from the worktree's earlier port", flush=True)
        save()


if __name__ == "__main__":
    for a in sys.argv[1:]:
        put(a)
