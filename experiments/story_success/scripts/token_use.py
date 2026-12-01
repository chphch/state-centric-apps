"""The model tokens the API agent (c1) and the agent on the ported app (c2) spend on the stories both complete, for
the paper's token paragraph (§6.2): a breakdown of the graded runs, not part of the pre-registered analysis (it is
not hashed by inputs/prereg.<app>.json and changes no grade). Run it where the outputs are (casablanca), or on a copy
of the files it reads.

    python3 -I scripts/token_use.py --runs-dir RUNS --date D [--apps ...] [--out JSON]

Over the stories the paper keeps (sg.paper_set, analysis without_load_mismatch, the same set as story_gains.py), the
stories that both c1 and c2 complete (per_story rate 1 in RUNS/<app>-all-<D>/aggregate.json) are paired, and from each
run's RUNS/<app>-<c>-<D>/input/<cid>/seed100/run.json it reads, summed over the run's model calls (model_steps, the
counts vLLM returned):
  total:     prompt + completion tokens;
  prompt:    prompt tokens (each call's prompt holds the conversation so far, so they grow with the steps);
  uncached:  prompt tokens minus the prefix-cached ones;
  generated: completion tokens (the thinking channel included: vLLM counts it in completion_tokens);
  steps:     model calls; first: the first call's prompt tokens (instructions and, for c2, the state documentation);
  observed:  characters of the outputs returned to the agent (every user message after the first);
  doc_lookups: the agent's code blocks that call apis.api_docs (c1 reads an API's documentation this way).
Per app and for all apps together: each measure's mean and median per condition, the median of the per-story ratio
c2/c1 of total tokens, and the stories on which c2 spends fewer total and fewer generated tokens.
STORY_SUCCESS_OUT is the output root that holds <app>/requests/request_set.jsonl. Standard library.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import story_aggregate as agg  # noqa: E402  (the plan)
import story_groups as sg  # noqa: E402  (jl, out_root, paper_set)

ANALYSIS = "without_load_mismatch"
APPS = ["immich", "listenbrainz", "wger", "tasksorg", "zotero", "joplin"]
MEASURES = ("total", "prompt", "uncached", "generated", "steps", "first", "observed", "doc_lookups")


def measures(run: dict) -> dict[str, int]:
    steps = run.get("model_steps") or []
    prompt = sum(s.get("prompt_tokens") or 0 for s in steps)
    generated = sum(s.get("completion_tokens") or 0 for s in steps)
    messages = run.get("messages") or []
    return {"total": prompt + generated, "prompt": prompt,
            "uncached": prompt - sum(s.get("cached_tokens") or 0 for s in steps),
            "generated": generated, "steps": len(steps),
            "first": (steps[0].get("prompt_tokens") or 0) if steps else 0,
            "observed": sum(len(m.get("content") or "") for m in messages[1:] if m.get("role") == "user"),
            "doc_lookups": sum(1 for m in messages
                               if m.get("role") == "assistant" and "apis.api_docs" in (m.get("content") or ""))}


def summary(pairs: list[tuple[dict, dict]]) -> dict:
    out: dict = {"stories": len(pairs)}
    if not pairs:
        return out
    for k in MEASURES:
        a, b = [p[0][k] for p in pairs], [p[1][k] for p in pairs]
        out[k] = {"c1": {"mean": statistics.mean(a), "median": statistics.median(a)},
                  "c2": {"mean": statistics.mean(b), "median": statistics.median(b)}}
    out["total_ratio_median"] = statistics.median(p[1]["total"] / p[0]["total"] for p in pairs if p[0]["total"])
    out["c2_fewer_total"] = sum(p[1]["total"] < p[0]["total"] for p in pairs)
    out["c2_fewer_generated"] = sum(p[1]["generated"] < p[0]["generated"] for p in pairs)
    return out


def app_pairs(app: str, runs: Path, date: str, plan: dict) -> list[tuple[dict, dict]]:
    a = json.loads((runs / f"{app}-all-{date}" / "aggregate.json").read_text(encoding="utf-8"))
    requests = sg.jl(sg.out_root() / app / "requests" / "request_set.jsonl")
    _, kept, _ = sg.paper_set(app, a, plan, ANALYSIS, requests)
    cid = {r["sid"]: r["cid"] for r in requests if not r.get("excluded")}
    both = sorted(s for s in kept
                  if all(a["conditions"][c]["per_story"][s]["rate"] == 1 for c in ("c1", "c2")))

    def run(c: str, s: str) -> dict:
        path = runs / f"{app}-{c}-{date}" / "input" / cid[s] / "seed100" / "run.json"
        return measures(json.loads(path.read_text(encoding="utf-8")))

    return [(run("c1", s), run("c2", s)) for s in both]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--runs-dir", type=Path, required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--apps", nargs="+", default=APPS)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    plan = json.loads(agg.PLAN.read_text(encoding="utf-8"))
    pairs = {app: app_pairs(app, args.runs_dir, args.date, plan) for app in args.apps}
    doc = {"date": args.date, "analysis": ANALYSIS, "apps": {app: summary(v) for app, v in pairs.items()},
           "all": summary([x for v in pairs.values() for x in v])}
    if args.out:
        args.out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name, s in [*doc["apps"].items(), ("all", doc["all"])]:
        if not s["stories"]:
            print(name, "no story both complete")
            continue
        print(f"{name}: {s['stories']} stories both complete; c2 fewer total on {s['c2_fewer_total']}, fewer generated "
              f"on {s['c2_fewer_generated']}; median per-story total ratio c2/c1 {s['total_ratio_median']:.2f}")
        for k in MEASURES:
            m = s[k]
            print(f"  {k:11s} mean c1 {m['c1']['mean']:>10.1f} c2 {m['c2']['mean']:>10.1f} | "
                  f"median c1 {m['c1']['median']:>10.1f} c2 {m['c2']['median']:>10.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
