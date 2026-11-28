"""The API description of the release added to an app's measured releases (../README.md, 측정 릴리스 더하기), made by
the same code and prompts as the other measured releases' descriptions (../inputs/README.md, API 설명).

    python3 describe_added.py <app> [<app> ...]   # after add_release.py has written added.json

The other releases' descriptions were copied from release_coverage at commit COMMIT, now kept in
../../archived/release_coverage/ and not run from there (this experiment does not read the archive). So this runs that
commit in a git worktree of the dataact repo (WORKTREE, outside the repository), with the added tag put into that
commit's measured releases (experiments/release_coverage/apps/<app>/versions.json, after the release it follows):
  1. api_docs.py <app> --tags <tag>: the read and the verify of that one release;
  2. api_docs.py <app> --only cross: the cross look, which every other release has already done, so it runs for the
     added release alone. That commit's verify takes the answer as JSON without asking again, so when the cross look
     has written its operations (from_cross) but the verify of them failed on an answer that was not JSON, only that
     verify is run again (RESUME), and the cross look is recorded as done with a note;
  3. when an interface of the added release hands outside code the app's own objects (interfaces.json's
     hands_app_objects), exoapp_port.py <app> --tags <tag>, the port that writes that release's minimal library: the
     API judgment counts those functions as tools of such an interface (api_support.py, api_docs()), as it does for
     every measured release that has one.
Then it copies the release's api/ (and exoapp/library/ after a port) into ../inputs/<app>/releases/<tag>/, its calls
into calls.jsonl beside them (the api_docs.* and exoapp_port.* sessions, and one row per call of the port's basis
reader, whose meta that commit keeps in each judgment's made_by), and adds the folders to ../inputs/<app>/origin.json.
A step that has finished (the release's stages.json, the port's library) is not run again, and an app whose
calls.jsonl is in ../inputs/ already is skipped whole: that copy is all the later steps read, so a rebuild from the
frozen files (../run.py repro-check) needs neither the worktree nor a model. The worktree keeps its own clones and
checkouts in ~/.cache/release_coverage and ~/work/release-coverage-port, as that commit's code does.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import stories as st

COMMIT = "149ba466d516f2bca81c530c9a8ea204daecdf2b"  # the commit the other releases' descriptions were copied from
REPO = st.HERE.parents[1]  # the dataact repository
WORKTREE = Path.home() / "work" / "dataact-added-docs"
RC = WORKTREE / "experiments" / "release_coverage"
SLOTS = "8"  # claude -p sessions at once over all apps (that commit's RC_MAX_SESSIONS)
RESUME = """
import json, sys
import api_docs as ad
from common import versions
from exoapp_port import Release
app, tag = sys.argv[1], sys.argv[2]
r = Release(app, {v["tag"]: v for v in versions(app)}[tag])
ops = ad.read_jsonl(ad.release_dir(app, tag) / "api" / "operations.jsonl")
new = {o["id"] for o in ops if o.get("from_cross")}
info = {"added": len(new), "verify": ad.verify(r, new),
        "note": "the cross look wrote these operations, then the verify of them stopped on an answer that was not JSON; "
                "this is that verify run again (describe_added.py)"}
ad.mark(r, "api_cross", info)
print(app, tag, "cross verify resumed:", json.dumps(info))
"""


def worktree() -> None:
    if not WORKTREE.exists():
        subprocess.run(["git", "-C", str(REPO), "worktree", "add", "--detach", str(WORKTREE), COMMIT], check=True)
    head = subprocess.run(["git", "-C", str(WORKTREE), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    if head.strip() != COMMIT:
        raise SystemExit(f"{WORKTREE} is at {head.strip()}, not {COMMIT}")


def add_version(app: str, added: dict) -> None:
    path = RC / "apps" / app / "versions.json"
    d = json.loads(path.read_text())
    if any(v["tag"] == added["tag"] for v in d["versions"]):
        return
    i = next(k for k, v in enumerate(d["versions"]) if v["tag"] == added["after"]) + 1
    d["versions"].insert(i, {"tag": added["tag"], "commit": added["commit"], "date": added["date"], "extra": True})
    path.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n")


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=RC, check=True, env={**os.environ, "RC_MAX_SESSIONS": SLOTS})


def describe(app: str) -> None:
    st.set_app(app)
    added = json.loads((st.OUT / "added.json").read_text())
    tag = added["tag"]
    dst = st.INPUTS / app / "releases" / tag
    if (dst / "api" / "calls.jsonl").exists():
        print(f"{app}: the description of {tag} is in {dst}; skipped")
        return
    worktree()
    add_version(app, added)
    rel = RC / "apps" / app / "releases" / tag
    stages = lambda: json.loads((rel / "api" / "stages.json").read_text()) if (rel / "api" / "stages.json").exists() else {}
    if not {"api_read", "api_verify"} <= set(stages()):
        run(["python3", "api_docs.py", app, "--tags", tag])
    if "api_cross" not in stages():
        ops = [json.loads(x) for x in (rel / "api" / "operations.jsonl").read_text().splitlines() if x.strip()]
        if any(o.get("from_cross") for o in ops):
            run(["python3", "-c", RESUME, app, tag])
        else:
            run(["python3", "api_docs.py", app, "--only", "cross"])
    interfaces = json.loads((rel / "api" / "interfaces.json").read_text())["interfaces"]
    hands = [i["name"] for i in interfaces if i.get("hands_app_objects")]
    if hands and not any((rel / "exoapp" / "library").glob("*.py")):
        run(["python3", "exoapp_port.py", app, "--tags", tag])

    (dst / "api").mkdir(parents=True, exist_ok=True)
    for name in ("interfaces.json", "operations.jsonl", "dropped.jsonl", "stages.json"):
        shutil.copyfile(rel / "api" / name, dst / "api" / name)
    folders = ["api"]
    if hands:
        shutil.rmtree(dst / "exoapp" / "library", ignore_errors=True)
        shutil.copytree(rel / "exoapp" / "library", dst / "exoapp" / "library")
        folders.append("exoapp/library")
    stem = "".join(c if c.isalnum() or c in "._-" else "_" for c in tag)  # exoapp_port.stem(): the work folder's name
    calls = [line for line in (RC / "apps" / app / "calls.sequences.jsonl").read_text().splitlines() if line.strip()
             and (c := json.loads(line))["step"].split(".")[0] in ("api_docs", "exoapp_port")
             and (c.get("tag") == tag or c.get("cwd", "").rstrip("/").endswith("/" + stem))
             and c.get("commit") == COMMIT]
    # The port's basis reader keeps each call's meta in its judgment (made_by), not in the calls file: one row per call.
    basis = rel / "exoapp" / "state_schema" / f"{stem}.basis.jsonl"
    if hands and basis.exists():
        calls += [json.dumps({"step": "exoapp_port.basis", "kind": "basis_call", "tag": tag, "id": j["id"],
                              **j["made_by"]}, ensure_ascii=False)
                  for j in map(json.loads, filter(str.strip, basis.read_text().splitlines()))
                  if "cost_usd" in j["made_by"] and j["made_by"].get("commit") == COMMIT]
    (dst / "api" / "calls.jsonl").write_text("\n".join(calls) + ("\n" if calls else ""))
    origin = st.origin(app)
    for f in folders:
        origin[f"releases/{tag}/{f}"] = {"from": f"experiments/release_coverage/apps/{app}/releases/{tag}/{f}",
                                         "commit": COMMIT,
                                         "run": "describe_added.py: that commit's code with this tag added to its "
                                                "versions.json"}
    (st.INPUTS / app / "origin.json").write_text(json.dumps(origin, ensure_ascii=False, indent=1) + "\n")
    cost = sum(json.loads(c).get("cost_usd") or 0 for c in calls)
    print(f"{app} {tag}: {len(interfaces)} interfaces; hands app objects: {hands or 'no'}; {len(calls)} calls "
          f"${cost:.2f} -> {dst}", flush=True)


if __name__ == "__main__":
    for a in sys.argv[1:]:
        describe(a)
