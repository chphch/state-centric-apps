"""The shared parts' stages, in order: the 34 virtual users and their four weeks of records (users/, steps 1-4) and
the requests and expected values of the to-do request set (requests/, steps 5-6, with step 6's checks 7 and 8). What
each step must give is in users/README.md and requests/README.md; this file is how it runs (../../REQUIREMENTS.md
§평가, the line on experiment files). Built on stages.py:

    python3 run.py                  # the stages in order
    python3 run.py show STAGE       # its commands, what it reads and writes, and its notes
    python3 run.py repro-check      # recompute the reported users and request counts from the stored files

Where the outputs go. Steps 1-4 write users/data/, steps 5-6 the to-do request set of hypothesis 1 in
requests/data/ (requests/scripts/common.py: USERS, DATA; a copy of the archived
../archived/feature_coverage/requests/data/). Hypothesis 2 writes its request set with
the same step 5-6 code from its own scripts (../archived/feature_expansion/scripts/s3_requests.py and s3_expected.py). requests/scripts/needs.py (step 1's grid of twelve purposes x action x time x people) and values.py (the short values; the grader reads
answers with it too) are modules, not steps. TODOLIST_DATA=<folder> points steps 1-6, and the runner, grader and log
converter, at one other folder for a trial with a few users: put design.json, personas.jsonl and app_features.json
there.

App categories. The stages below are the to-do category's. DATAACT_CATEGORY=<name> runs steps 1-6 with the same
commands for another app category (categories/<name>.py; categories/__init__.py lists what a category gives): its own
folders and feature list, purposes (none: step 1 then deals no request types), persona axes, lead users (none
allowed), counts and the prompts' words and examples. Unset, it is todo. repro-check always checks the to-do
category.

Re-running. Every step 1-6 resumes: it skips what its output already holds, so a stopped step is run again with the
same command, and a run from scratch first empties that step's outputs (check/ too), since a row left there is used as
it is. Steps 2-6 call claude -p, so a re-run writes other sentences; what repeats is the procedure and its checks, and
the reported numbers come from the stored outputs (repro-check). personas.jsonl, the request set, its hand decisions
and the user databases are frozen by a pre-registration (../*/prereg*.sha256): rewriting one stops the frozen runs
from starting.

The effort of the recorded calls. Steps 2-6, the log conversion and its check, and hypothesis 1's request groups ran
before effort was named in code (to 2026-10-26), at medium, and the code that runs them again passes medium
(requests/scripts/common.py and eval/convert_logs.py, EFFORT). An unnamed effort is the server's feature flag
(tengu_witty_wand, absent from the cache then) or else the model catalog's default_effort, and the three catalogs
cached 2026-10-22 to 10-25 all give claude-opus-5-5 medium. --safe-mode also leaves out the user's effortLevel setting
(xhigh on this machine): the same problem run at each effort used fewer thinking tokens without the flag than at
xhigh. A call's isolation was checked once: its input beyond the prompt is about 1,000 tokens.

What an app's folder gives the framework, in its app.py (Tasks.org's is ../conversion/tasksorg/app.py; hypothesis 3's
new app gives the same); runner.py, grade.py and convert_logs.py take that folder as --app:
  - names and zone: NAME, TITLE, ZONE, ZONE_TEXT (how the prompts name the zone), USERDB (the user databases' folder);
  - conversion: fresh_db (a fresh install's database), writer and reopen (the write layer), utc_text, docs_text (the
    table docs the converter reads), state_text (what the user has in the app at a time), export (the database the
    app opens);
  - runs: ARMS, user_db(pid), prompt_path(arm), make_apis(arm, db, work, supervisor, now_local, port), which returns
    the agent's apis, the record of its calls and a function that closes them;
  - grading: end_tables(run_dir, arm, work) (the tables before the run and at its end), checks_for(cid) (a change
    request's check SELECTs and the to-dos the reference change touches), check_rows(tables, statements, now_utc,
    work) (SELECTs run at the request's moment), touched(before, after) (the to-dos and rows the user sees changed),
    change(run_dir, arm, work) (what a run changed, in the user's terms). Grading's rules A and B count with the
    module's CHECKS (the reference statements of every request), reopen(tables, now_utc) and _rows(tables) (the rows
    the user sees; for to-dos, tasks). Hypothesis 2's app module carries Tasks.org's as `tasksorg`.
An app after Tasks.org makes these names with eval/appframe.py (LayerApp: its ExoApp side is the layer the generator
builds, over the app's own database or new) and names there its items, the unit the person sees that rules A and B
count (Items). The frozen runner.py takes the person's name and its default request set from the to-do category, so
such an app's runs set TODOLIST_DATA to its category's users folder and pass --requests; it grades through
eval/grade_app.py --category <name>: rule B on every change request and the category's answer judge (eval/judges.py).
Its aggregation without the requests no agent is graded on is eval/exclude_view.py (the frozen
../archived/feature_coverage/exclude_requests.py with the app's request set and plan given), and its pre-registration is a
freeze.py of its own that lists its files for eval/prereg.py, as ../archived/new_app/freeze.py does.

Running the framework (eval/README.md). Each hypothesis's run.py has the stages that run and grade its requests
(../archived/feature_coverage/run.py, ../archived/feature_expansion/run.py), and ../conversion/tasksorg/run.py has those that turn the
records into Tasks.org's user databases (convert, convert-check, convert-fix). What holds for every hypothesis's runs:
  - one job per arm, each on its own GPU: two arms on one GPU nearly halve each run's generation speed, and the API
    runs' long tool results at 32 at once dropped the model server's prefix-cache hit rate from 85% to 47% and made
    model calls past ten minutes;
  - the workload checks prereg.sha256 and the prompts before it starts, and runs an arm again while its runs are
    missing (three passes);
  - runner.py needs SQLite 3.38 or later for ExoApp's write layer; where the system Python's is older, uv run
    --python-preference only-managed runner.py ...;
  - a dry run uses the fake model (eval/fake_model/), and EXOAPP_DRAFT=1 builds a draft layer for a dry run only,
    never a measured one; a draft's rules may refuse the probe task, which is then the artifact's failure, not the
    wiring's;
  - grading runs beside the runs with the staged copy's code and Python; the LLM judge reads only the answers code
    could not read, on macmini; aggregate.py stops with the list of what is missing until every planned run is graded;
  - raw runs and job logs go to casablanca's trace archive 2-traces/dataact/ (its rules are that folder's README.md),
    with a MANIFEST.sha256 per tag folder holding every other file's sha256, under the names the run's code used
    (dataapp, DataApp-<year>).

Not a stage yet: hypothesis 3's development agent (../archived/new_app/README.md §개발 agent). It is to run in a copy of the app
outside this repo as
    claude -p --safe-mode --restricted --tools "Read,Edit,Write,Glob,Grep,Bash" \
        --allowedTools "Bash(python3 validate.py)" --permission-mode acceptEdits --permission-prompts none \
        --model claude-opus-5-5 --effort <to decide> --output-format json --max-budget-usd <budget>
so its file tools reach only that copy and its only shell command checks the app. A trial on 2026-10-24 found that
reads outside the copy and other shell commands are refused on their own. No code calls it yet; dataact commit 2d35db1
has the same call in experiments/archived/feature_expansion/e2e/devagent.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stages import Stage, main  # noqa: E402

TODO_SET = "requests/data"  # the to-do request set (requests/scripts/common.py DATA)

STAGES = [
    # ── the virtual users (users/README.md) ──────────────────────────────────────────────────────────────────
    Stage(
        name="users-design",
        host="macmini",
        cmds=("python3 users/scripts/s1_design.py",),
        reads=("requests/scripts/needs.py",),
        writes=("users/data/design.json",),
        notes="Step 1 and the fixed parts of step 2: the 34 users' attributes, the request types each gets and each "
              "user's today. Seeded (20261019), so it writes the same bytes again; repro-check confirms it.",
    ),
    Stage(
        name="users-profiles",
        host="macmini",
        cmds=("python3 users/scripts/s2_personas.py",),
        reads=("users/data/design.json",),
        writes=("users/data/personas.jsonl",),
        llm=True,
        notes="Step 2: one profile card at a time, each call shown the cards already written. personas.jsonl is "
              "frozen by both pre-registrations.",
    ),
    Stage(
        name="users-records",
        host="macmini",
        cmds=("python3 users/scripts/s3_logs.py --workers 6",),
        reads=("users/data/design.json", "users/data/personas.jsonl", "users/data/app_features.json"),
        writes=("users/data/logs/<pid>.txt", "users/data/logs.jsonl"),
        llm=True,
        notes="Step 3: four weeks of said/did/app lines per user. A log with a malformed line, a line outside the "
              "four weeks, lines out of order or fewer than 90 or more than 180 lines is written again (three tries). "
              "--pids P01 ... for some users. The cost of the six logs redone for running past 180 lines was not "
              "kept (users/results.md §만든 것).",
    ),
    Stage(
        name="users-moments",
        host="macmini",
        cmds=("python3 users/scripts/s4_scenes.py --workers 6",),
        reads=("users/data/design.json", "users/data/personas.jsonl", "users/data/logs/"),
        writes=("users/data/scenes.jsonl",),
        llm=True,
        notes="Step 4: 15 independent moments of each user's today.",
    ),
    # ── the requests and expected values (requests/README.md) ────────────────────────────────────────────────
    Stage(
        name="requests-write",
        host="macmini",
        cmds=("python3 requests/scripts/s5_requests.py --workers 6",),
        reads=("users/data/", "requests/scripts/needs.py", "requests/scripts/values.py"),
        writes=(f"{TODO_SET}/requests.jsonl",),
        llm=True,
        notes="Step 5: one request per (user, request type), with one common to-do app feature drawn with the "
              "request's id as seed. A draft that breaks the short values is asked again with its problems (three "
              "tries); an awkward one is kept with its reason and skipped by step 6.",
    ),
    Stage(
        name="requests-settle",
        host="macmini",
        cmds=("python3 requests/scripts/s6_expected.py --workers 8",),
        reads=(f"{TODO_SET}/requests.jsonl", "users/data/logs/", f"{TODO_SET}/check/fixed.jsonl"),
        writes=(f"{TODO_SET}/check/written.jsonl", f"{TODO_SET}/check/settled.jsonl",
                f"{TODO_SET}/check/reviewed.jsonl", f"{TODO_SET}/check/runs.jsonl", f"{TODO_SET}/request_set.jsonl"),
        llm=True,
        notes="Step 6, checks 1-6. It prints each flagged result with its base (the sha256 of the result); write a "
              "hand decision for each into check/fixed.jsonl by reading the records (cid, base, reason, and the "
              "corrected answer or checks, excluded, or keep) and run it again. request_set.jsonl is written only "
              "when every flagged result has a decision, and a decision applies only while its base is the result. "
              "A row is redone when its prompt's sha256 changes (an earlier phase's result or the prompt text), "
              "older rows stay and the last one counts. To redo step 6 alone, delete check/ but fixed.jsonl, and "
              "request_set.jsonl. --only CID ... is a trial and writes no request_set.jsonl, but its rows stay in "
              "the outputs. request_set.jsonl and fixed.jsonl are frozen by hypothesis 1's pre-registration, and so is "
              "step 7's split (../archived/feature_coverage/run.py split), which is not run again.",
    ),
    Stage(
        name="requests-either-or",
        host="macmini",
        cmds=("python3 requests/scripts/answer_forms.py scan",
              "python3 requests/scripts/answer_forms.py confirm",
              "python3 requests/scripts/answer_forms.py apply"),
        reads=(f"{TODO_SET}/request_set.jsonl", f"{TODO_SET}/check/answer_forms.jsonl"),
        writes=(f"{TODO_SET}/check/either_or_read.jsonl", f"{TODO_SET}/check/either_or_calls.jsonl",
                f"{TODO_SET}/request_set.jsonl"),
        llm=True,
        notes="Step 6, check 7. confirm reads each either-or candidate's question alone, ten at a time; then write a "
              "hand decision for every candidate, either-or and role, into check/answer_forms.jsonl (cid, kind, base, "
              "reason, and the new answer or keep) before apply, which stops on a candidate without one. Run apply "
              "again whenever requests-settle writes request_set.jsonl anew. answer_forms.jsonl is frozen.",
    ),
    Stage(
        name="requests-two-readings",
        host="macmini",
        cmds=("python3 requests/scripts/readings.py",),
        reads=(f"{TODO_SET}/request_set.jsonl",),
        writes=(f"{TODO_SET}/check/readings.jsonl", f"{TODO_SET}/check/readings_calls.jsonl"),
        llm=True,
        notes="Step 6, check 8: each kept request with what is graded, ten at a time, no records. Decide each flagged "
              "request by hand against the records: keep it, or leave it out of the experiments that use the set. "
              "The to-do set's decisions are in ../archived/feature_expansion/pipeline/exclusion_review.jsonl with the audits' "
              "flags, and a request left out goes to ../archived/feature_coverage/excluded.jsonl; another category's are in "
              "its set's check/exclusion_review.jsonl. Like steps 1-6, both checks read the set DATAACT_CATEGORY "
              "names (requests/scripts/common.py DATA).",
    ),
    Stage(
        name="requests-gradable",
        host="macmini",
        cmds=("python3 requests/scripts/gradable.py judge",
              "python3 requests/scripts/gradable.py apply --exclude <the experiment's exclusion list>"),
        reads=(f"{TODO_SET}/request_set.jsonl", f"{TODO_SET}/check/gradable_decisions.jsonl"),
        writes=(f"{TODO_SET}/check/gradable.jsonl", f"{TODO_SET}/check/gradable_calls.jsonl",
                "the experiment's exclusion list (rows found_by gradable.py)"),
        llm=True,
        notes="Step 6, check 9 (../eval/README.md §요청, 채점할 수 있는 요청): two separate calls judge each kept request, "
              "with what is graded and no records, on whether the app's state settles its result. Both not gradable: "
              "left out of every config with both reasons. Split: write a hand decision (keep or exclude, with the "
              "reason) into check/gradable_decisions.jsonl before apply. apply rewrites the list it is given, so an "
              "exclusion list a pre-registration froze gets a list of its own that the reported view joins: the "
              "to-do set's, for hypothesis 1, ../archived/feature_coverage/excluded_gradable.jsonl (run.py aggregate_15.13 "
              "there); hypothesis 2's set (--data ../archived/feature_expansion/data), ../archived/feature_expansion/pipeline/"
              "excluded_gradable.jsonl (pipeline/grading_fixes.py there); the personal-finance set, its own "
              "excluded.jsonl. The hand decisions on the to-do and personal-finance sets judged the app's kind in "
              "general, as the two calls do.",
    ),
]


def repro() -> bool:
    """Recompute, from the stored files and in a temporary folder, what the paper (Section 4.2.1–4.2.2) and the
    results files report about the virtual users and the to-do request set, and compare."""
    import contextlib
    import io
    import json
    import os
    import re
    import shutil
    import tempfile
    from collections import Counter
    from datetime import date

    here = Path(__file__).resolve().parent
    users, todo = here / "users" / "data", (here / TODO_SET).resolve()
    ok = True

    def check(what: str, got, want) -> None:
        nonlocal ok
        ok = ok and got == want
        print(f"{'ok  ' if got == want else 'DIFF'} {what}: {got}" + ("" if got == want else f" (expected {want})"))

    def rows(path: Path) -> list[dict]:
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    with tempfile.TemporaryDirectory(prefix="shared-repro-") as tmp_name:
        tmp = Path(tmp_name)
        for name in ("personas.jsonl", "scenes.jsonl", "app_features.json", "logs.jsonl"):
            shutil.copy2(users / name, tmp / name)
        shutil.copytree(users / "logs", tmp / "logs")
        shutil.copy2(todo / "requests.jsonl", tmp / "requests.jsonl")
        shutil.copytree(todo / "check", tmp / "check")
        os.environ["TODOLIST_DATA"] = str(tmp)  # every step's USERS and DATA, read when its module is imported
        os.environ["DATAACT_CATEGORY"] = "todo"  # the category these files are; read the same way
        sys.path[:0] = [str(here / "requests" / "scripts"), str(here / "users" / "scripts")]

        def quiet() -> contextlib.AbstractContextManager:
            return contextlib.redirect_stdout(io.StringIO())

        # The users (paper: "The 34 virtual users"; users/results.md §만든 것, §사용 목적, §흔한 할 일 앱 기능).
        import needs
        import s1_design
        import s3_logs
        with quiet():
            s1_design.main()
        check("design.json written again from its seed is the stored file",
              (tmp / "design.json").read_bytes() == (users / "design.json").read_bytes(), True)
        design = json.loads((users / "design.json").read_text())["personas"]
        check("virtual users (regular, lead)", (len(design), sum(p["group"] == "regular" for p in design),
                                                sum(p["group"] == "lead" for p in design)), (34, 30, 4))
        pids = sorted(p["pid"] for p in design)
        check("users with a profile, a log and moments",
              [sorted(r["pid"] for r in rows(users / f)) == pids for f in ("personas.jsonl", "logs.jsonl",
                                                                           "scenes.jsonl")], [True] * 3)
        check("moments per user", {len(r["scenes"]) for r in rows(users / "scenes.jsonl")}, {15})
        check("usage purposes, request types",
              (len(needs.NEEDS), len(needs.NEEDS) * len(needs.ACTIONS) * len(needs.TIMES) * len(needs.PEOPLE)),
              (12, 288))
        check("request types dealt (regular, lead)", (sum(len(p["cells"]) for p in design if p["group"] == "regular"),
                                                      sum(len(p["cells"]) for p in design if p["group"] == "lead")),
              (480, 64))
        who = re.compile(r"^.{21}\| (said|did|app): ")
        per_user, kinds, flagged = {}, Counter(), []
        for p in design:
            text = (users / "logs" / f"{p['pid']}.txt").read_text()
            lines = [line for line in text.splitlines() if line.strip()]
            per_user[p["pid"]] = Counter(m.group(1) if (m := who.match(line)) else "malformed" for line in lines)
            kinds.update(per_user[p["pid"]])
            if s3_logs.check(text, date.fromisoformat(p["log_start"]), date.fromisoformat(p["log_end"])):
                flagged.append(p["pid"])
        check("logs that fail step 3's own check (form, window, order, 90-180 lines)", flagged, [])
        totals = [sum(c.values()) for c in per_user.values()]
        check("log lines (all, said, did, app)", (sum(totals), kinds["said"], kinds["did"], kinds["app"]),
              (5412, 3120, 1681, 611))
        check("log lines per user (fewest, most)", (min(totals), max(totals)), (132, 180))
        check("said, did, app lines per user (fewest, most)",
              [(min(c[k] for c in per_user.values()), max(c[k] for c in per_user.values()))
               for k in ("said", "did", "app")], [(54, 133), (15, 111), (2, 38)])
        features = json.loads((users / "app_features.json").read_text())
        apps = [a["code"] for a in features["apps"]]
        documented = [sum(f["apps"].get(a) in ("yes", "paid") for a in apps) for f in features["features"]]
        check("apps, features, fewest apps documenting a feature, features in all six",
              (len(apps), len(documented), min(documented), documented.count(len(apps))), (6, 29, 2, 10))

        # The to-do request set (paper: "Dropping the 17 requests ... leaves 493 of the 510";
        # ../archived/feature_coverage/requests/results.md §만든 것, §기대 결과 검사).
        drafts = rows(todo / "requests.jsonl")
        check("requests written, awkward", (len(drafts), sum(r["awkward"] for r in drafts)), (544, 34))
        check("requests written per action", Counter(r["cell"]["action"] for r in drafts),
              Counter({"ask": 179, "change_one": 185, "change_many": 180}))
        stored = rows(todo / "request_set.jsonl")
        check("request set: through step 6, left out, kept",
              (len(stored), sum(r["excluded"] for r in stored), sum(not r["excluded"] for r in stored)), (510, 17, 493))
        decisions = rows(todo / "check" / "fixed.jsonl")
        check("hand decisions (fixed, kept, left out)",
              (sum(not d.get("keep") and not d.get("excluded") for d in decisions), sum(bool(d.get("keep"))
                                                                                       for d in decisions),
               sum(bool(d.get("excluded")) for d in decisions)), (61, 53, 8))

        import answer_forms
        import common
        import s6_expected as s6
        from values import request_problems
        reqs = [r for r in common.read_jsonl(tmp / "requests.jsonl") if not r.get("awkward")]
        last = {name: {x["cid"]: x for x in common.read_jsonl(tmp / "check" / f"{name}.jsonl")}
                for name in ("written", "settled", "reviewed")}
        written, settled, reviewed = last["written"], last["settled"], last["reviewed"]
        keep, stale = [], [r["cid"] for r in reqs
                           if written.get(r["cid"], {}).get("prompt_sha256") != s6.sha(s6.write_prompt(r))]
        for r in reqs:
            w = written.get(r["cid"])
            if w is None or (s6.differences(r, w) and r["cid"] not in settled):
                continue
            if s6.differences(r, w) and settled[r["cid"]].get("prompt_sha256") != s6.sha(s6.settle_prompt(r, w)):
                stale.append(r["cid"])
            result = s6.chosen(r, w, settled)
            if result is not None and not request_problems(r["cell"]["action"], r["request"],
                                                           *s6.with_values(r, result)):
                keep.append((r, result))
        stale += [r["cid"] for r, result in keep
                  if reviewed.get(r["cid"], {}).get("prompt_sha256") != s6.sha(s6.review_prompt(r, result))]
        check("requests whose step 6 rows were not made from the prompt today's code and records give",
              sorted(set(stale)), [])
        with quiet():
            try:
                s6.assemble(reqs, written, settled, reviewed, {"new_rows": {}, "cost_usd": {}})
                answer_forms.apply(tmp, dry=False)
            except SystemExit as e:
                print(f"DIFF the request set could not be assembled: {e}", file=sys.stderr)
        made = tmp / "request_set.jsonl"
        check("request_set.jsonl assembled again from step 6's stored calls, the hand decisions and the answer forms "
              "is the stored file", made.exists() and made.read_bytes() == (todo / "request_set.jsonl").read_bytes(),
              True)
    print("all reproduced" if ok else "SOME DIFFER")
    return ok


if __name__ == "__main__":
    main(STAGES, Path(__file__).resolve().parent, repro)
