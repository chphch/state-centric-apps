"""The developer study's two steps that run inside casablanca (session.py sends this file there and runs it in the
deployed app builder's folder, as casablanca.py runs a step, so it imports the app builder of the commit the
participant's session is pinned to). Python 3.10 and the app builder's libraries.

    python3 -I on_casablanca.py seed APP_JSON INPUTS
        step 1's WORK for the participant's app (story_writer.prepare), then one step-1 run, <time>-draft, that holds
        the fixed draft every participant starts from (INPUTS: draft.md, questions.md, list.md, changes.md, as
        session.py start copied them), under the participant's version; then the checks story_writer's fix runs, so
        that the facilitator sees before the session whether the first apply would start a fix session of its own
    python3 -I on_casablanca.py seed2 APP_JSON SOURCE
        one step-2 run, <time>-seed, that holds the translated rules and examples of SOURCE (the draft's step-2 run,
        session.py seed) under the participant's version, as story_writer.py seed starts an extension's step 2 from
        its base's: rule_checker translates a rule again, and writes its examples again, only when its sentence
        changed (its sha256), and runs every example again in the next run
    python3 -I on_casablanca.py ask APP_JSON USER REQUEST_FILE OUT [--session NAME]
        the agent step 4 uses (test_agent.TestAgent: its system prompt, model, effort and turns) solves the request
        on the participant's deployed app, as USER, and OUT gets what it did (JSON)

The agent and the deployed app. TestAgent solves a request on a copy of the database, through our app server that it
starts in its own process for that copy (test_agent.CopyServer), and sets back the copy's sequences after a
transaction that took no effect so that a replay without the agent draws the same ids (test_agent.Sequences). Here the
request goes to the participant's own app: the server step 3 deployed (deploy.py up), with the user's agent token that
step 3 made, so CopyServer is stood in for by that server, and nothing replays the participant's app, so no sequence
is set back. The agent's prompts, the state documentation it reads (step 3's agent_description.md) and its calls are
TestAgent's own. What it commits stays in the app.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

APP_BUILDER = Path.cwd()  # casablanca.py's job script starts every command in the deployed app_builder folder
if not (APP_BUILDER / "story_writer.py").is_file():
    raise SystemExit(f"run in the app builder's folder (casablanca.py's job script does): {APP_BUILDER}")
sys.path[:0] = [str(APP_BUILDER.parent), str(APP_BUILDER)]
import runs  # noqa: E402
import story_writer as SW  # noqa: E402

KST = dt.timezone(dt.timedelta(hours=9))


def now() -> str:
    return dt.datetime.now(KST).isoformat(timespec="seconds")


def retitled(text: str, title: str, version: str) -> str:
    """The state spec under this version's title (spec.retitled, story_writer.prepare's way)."""
    return re.sub(r"^# .*? state schema — .*$", f"# {title} state schema — {version}", text, count=1, flags=re.MULTILINE)


def seed(app_json: str, inputs: str) -> int:
    ext = SW.Extension(app_json)
    if ext.base.kind != "empty":
        raise SystemExit(f"{app_json}: a participant's app is a new app (no base), not {ext.base.kind}")
    v, src = ext.cfg.version, Path(inputs)
    if runs.latest(ext.cfg.name, v, "step1") is not None:
        raise SystemExit(f"{ext.cfg.name} {v}: step 1 has run already; the draft goes in first")
    SW.prepare(ext)
    with runs.Run.open(ext.cfg.name, v, "step1", "draft") as run:
        run.file(f"{v}.md").write_text(retitled((src / "draft.md").read_text(encoding="utf-8"), ext.cfg.title, v),
                                       encoding="utf-8")
        run.file(f"{v}.questions.md").write_text((src / "questions.md").read_text(encoding="utf-8"),
                                                 encoding="utf-8")
        for part in ("list", "changes"):
            if (src / f"{part}.md").is_file():
                run.file(f"{v}.{part}.md").write_text((src / f"{part}.md").read_text(encoding="utf-8"),
                                                       encoding="utf-8")
        run.file(f"{v}.stories.md").write_text(SW.stories_text(ext.stories()), encoding="utf-8")
        run.file(f"{v}.base.json").write_text(json.dumps(ext.base.identity(), indent=1) + "\n", encoding="utf-8")
        print(f"the draft is step 1's latest: {run.folder}")
    SW.to_work(ext)  # what a session of the first apply would start from, and what fix checks
    found, other, listing = SW.checks(ext)
    print(json.dumps({"format_violations": found, "other_findings": other, "findings": listing[:4000]}))
    return 0


SEEDED = (".compiled.json", ".examples.jsonl")  # what story_writer.seed copies: the translations and the examples


def seed2(app_json: str, source: str) -> int:
    ext = SW.Extension(app_json)
    v, src = ext.cfg.version, Path(source)
    if runs.latest(ext.cfg.name, v, "step2") is not None:
        raise SystemExit(f"{ext.cfg.name} {v}: step 2 has run already; the seed goes in first")
    info = json.loads((src / "run.json").read_text(encoding="utf-8"))
    sv = info["version"]
    missing = [f"{sv}{x}" for x in SEEDED if not (src / f"{sv}{x}").is_file()]
    if missing:
        raise SystemExit(f"{src}: no {', '.join(missing)}")
    with runs.Run.open(ext.cfg.name, v, "step2", "seed") as run:
        for suffix in SEEDED:
            shutil.copyfile(src / f"{sv}{suffix}", run.file(f"{v}{suffix}"))
        run.info["seeded_from"] = {"run": str(src), "commit": info.get("commit")}
        print(f"step 2 starts from {src}: {run.folder}")
    return 0


class DeployedServer:
    """Stands in for test_agent.CopyServer: the participant's server that step 3 deployed, as the user's agent."""

    def __init__(self, url: str, token: str, session: str):
        self.url, self.token, self.session = url, token, session

    def sql(self, statement: str, session: str = "agent") -> dict:
        body = json.dumps({"sql": statement, "session": self.session}).encode()
        req = urllib.request.Request(f"{self.url}/sql", data=body, method="POST",
                                     headers={"Authorization": f"Bearer {self.token}",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return {"ok": False, "error": f"HTTP {e.code}: {e.read()[:500].decode(errors='replace')}"}

    def close(self) -> None:
        return None


class KeptSequences:
    """Stands in for test_agent.Sequences: the participant's app is not a copy that a replay compares."""

    def __init__(self, *_args: object):
        return None

    def values(self) -> dict:
        return {}

    def set_back(self, _before: dict) -> None:
        return None

    def close(self) -> None:
        return None


def ask(app_json: str, user: str, request_file: str, out: str, session: str) -> int:
    import deploy  # noqa: PLC0415
    import test_agent  # noqa: PLC0415
    app = deploy.App(app_json)
    if user not in app.users:
        raise SystemExit(f"{user} is not a user of the app ({', '.join(app.users)})")
    three = runs.latest(app.name, app.version, "step3")
    info = json.loads((three / "run.json").read_text(encoding="utf-8")) if three else {}
    if info.get("command") != "deploy" or info.get("status") != "ok" or deploy.health(app) is None:
        raise SystemExit(f"{app.name} {app.version}: no deployed app answers (step 3's latest run is "
                         f"{three.name if three else 'none'}): build first")
    agent_file = deploy.agent_file(app, user)
    request = Path(request_file).read_text(encoding="utf-8").strip()
    title = json.loads(Path(app_json).read_text(encoding="utf-8"))["title"]
    test_agent.CopyServer = lambda **_kw: DeployedServer(agent_file["url"], agent_file["token"], session)
    test_agent.Sequences = KeptSequences
    agent = test_agent.TestAgent(title, three / "schema.md", three / "rules.compiled.json",
                                 (three / "agent_description.md").read_text(encoding="utf-8"),
                                 device_wait=app.device_wait)
    started, t0 = now(), time.time()
    solved = agent.solve(admin="", user_password=None, db=app.db, user=user, request=request, name=session)
    result = {"title": title, "request": request, "user": user, "session": session, "started": started,
              "finished": now(), "seconds": round(time.time() - t0, 1), "answer": solved["answer"],
              "ended": solved["ended"], "turns": solved["turns"], "statements": solved["statements"],
              "committed": solved["committed"], "calls": solved["calls"],
              "cost_usd": round(sum((c.get("cost_usd") or 0) for c in solved["calls"]), 4), "step3_run": three.name,
              "code": (APP_BUILDER.parents[2] / "COMMIT").read_text(encoding="utf-8").strip()
              if (APP_BUILDER.parents[2] / "COMMIT").is_file() else None}
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(out + ".part")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    tmp.replace(out)
    print(json.dumps({k: result[k] for k in ("answer", "ended", "turns", "cost_usd")}, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("seed")
    s.add_argument("app_json")
    s.add_argument("inputs")
    s = sub.add_parser("seed2")
    s.add_argument("app_json")
    s.add_argument("source")
    s = sub.add_parser("ask")
    s.add_argument("app_json")
    s.add_argument("user")
    s.add_argument("request_file")
    s.add_argument("out")
    s.add_argument("--session", default="ask")
    a = ap.parse_args(argv)
    if a.command == "seed":
        return seed(a.app_json, a.inputs)
    if a.command == "seed2":
        return seed2(a.app_json, a.source)
    return ask(a.app_json, a.user, a.request_file, a.out, a.session)


if __name__ == "__main__":
    sys.exit(main())
