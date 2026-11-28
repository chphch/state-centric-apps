"""How much a request's runs differ from one another under the same settings (README.md, "agent 실행"): the model
runs at temperature 0, yet the plan's seeds of one request do not give one run. For each grades.jsonl, per arm: the
requests whose seeds' verdicts differ, and those whose seeds agree on the verdict, the step count and the completion
tokens, which is as close to one run repeated as the grades can show. A re-run is compared with a run by the
aggregates and their intervals, not request by request.

    python3 seed_agreement.py <grades.jsonl> [...]
Standard library only.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path


def agreement(path: Path) -> dict[str, dict[str, int]]:
    runs: dict[tuple[str, str], list[tuple]] = defaultdict(list)
    for line in path.read_text().splitlines():
        if line.strip():
            g = json.loads(line)
            runs[(g.get("arm", ""), g["cid"])].append(
                (g.get("verdict"), g.get("steps"), (g.get("tokens") or {}).get("completion_tokens")))
    out: dict[str, dict[str, int]] = {}
    for (arm, _), seeds in runs.items():
        n = out.setdefault(arm, {"requests": 0, "verdict_differs": 0, "identical": 0})
        n["requests"] += 1
        n["verdict_differs"] += len({s[0] for s in seeds}) > 1
        n["identical"] += len(seeds) > 1 and len(set(seeds)) == 1
    return out


def main() -> None:
    for name in sys.argv[1:]:
        for arm, n in agreement(Path(name)).items():
            print(f"{name}  {arm or '-'}: {n['requests']} requests, verdict differs across seeds in "
                  f"{n['verdict_differs']} ({n['verdict_differs'] / n['requests']:.1%}), "
                  f"verdict, steps and completion tokens all the same in {n['identical']}")


if __name__ == "__main__":
    main()
