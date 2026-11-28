"""Step 1 and the fixed parts of step 2 (README.md): who the personas are, which need cells each
one gets, and the day each persona's requests happen. Deterministic (seeded); writes data/design.json.

    python3 s1_design.py                           # the to-do category
    DATAACT_CATEGORY=<name> python3 s1_design.py   # another app category (../../categories/)

- N_REGULAR regular personas P01, P02, ... with balanced values on the category's axes, plus one lead user
  L01, L02, ... per lead trait (to-do: 30 and 4; a category may have none).
- Cells: each need gets the same count over the regular personas (to-do: 480 = 12 x 40; every one of a
  need's 24 sub-cells once, then 16 more drawn without replacement); lead users get CELLS_PER each more,
  every need the same number of times and the rest drawn (to-do: 64, five each and four more).
  No persona gets the same need more than twice. A category without needs gets no cells: its design is the
  people, their request day and their record window.
- "today" cycles over one week from the category's first day so requests fall on every weekday; the record
  window is the 28 days before it.
The category (../../categories/, chosen by DATAACT_CATEGORY, default todo) gives the needs, the counts and seed,
the axes and which of their values go together, the lead users' traits and the first day; data/ is its users
folder, whose ids are unique within it.
"""
import datetime as dt
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "requests" / "scripts"))  # common, needs
from common import CATEGORY as C, USERS, save_json  # noqa: E402
from needs import ACTIONS, NEEDS, PEOPLE, TIMES  # noqa: E402

SEED = C.SEED
N_REGULAR, N_LEAD, CELLS_PER = C.N_REGULAR, len(C.LEAD_TRAITS), C.CELLS_PER


def personas(rng: random.Random) -> list[dict]:
    """The first axis dealt in turn over the regular personas, each later axis balanced given it; the lead users'
    first value drawn from the category's LEAD_FIRST, their later ones at random."""
    (first, _, values), *later = C.AXES
    firsts = [values[i % len(values)] for i in range(N_REGULAR)]
    rng.shuffle(firsts)
    counts = {axis: {} for axis, _, _ in later}
    out = []
    for i, value in enumerate(firsts):
        p = {"pid": f"P{i + 1:02d}", "group": "regular", first: value}
        for axis in counts:
            opts = C.allowed(axis, value)
            low = min(counts[axis].get(v, 0) for v in opts)
            pick = rng.choice([v for v in opts if counts[axis].get(v, 0) == low])
            counts[axis][pick] = counts[axis].get(pick, 0) + 1
            p[axis] = pick
        out.append(p)
    for j, trait in enumerate(C.LEAD_TRAITS):
        value = rng.choice(C.LEAD_FIRST)
        p = {"pid": f"L{j + 1:02d}", "group": "lead", first: value, "lead_trait": trait}
        for axis in counts:
            p[axis] = rng.choice(C.allowed(axis, value))
        out.append(p)
    start = dt.date.fromisoformat(C.FIRST_TODAY)
    for k, p in enumerate(out):
        p["habit_desc"] = C.HABIT[p["habit"]]
        today = start + dt.timedelta(days=k % 7)
        p["today"] = today.isoformat()
        p["log_start"] = (today - dt.timedelta(days=28)).isoformat()
        p["log_end"] = (today - dt.timedelta(days=1)).isoformat()
    return out


def sub_cells(need: str) -> list[dict]:
    return [{"need": need, "action": a, "time": t, "people": pp}
            for a in ACTIONS for t in TIMES for pp in PEOPLE]


def deal(cells: list[dict], pids: list[str], rng: random.Random) -> dict:
    """Deal cells to personas, CELLS_PER each, at most two of one need per persona."""
    for _ in range(1000):
        rng.shuffle(cells)
        hands = {p: [] for p in pids}
        ok = True
        for c in cells:
            room = [p for p in pids if len(hands[p]) < CELLS_PER
                    and sum(x["need"] == c["need"] for x in hands[p]) < 2]
            if not room:
                ok = False
                break
            fewest = min(len(hands[p]) for p in room)
            hands[rng.choice([p for p in room if len(hands[p]) == fewest])].append(c)
        if ok:
            return hands
    raise RuntimeError("could not deal cells")


def main() -> None:
    if "habit" not in [axis for axis, _, _ in C.AXES]:
        raise SystemExit("the category needs its tool-habit axis, under the key habit (../../categories/)")
    ids = [n["id"] for n in NEEDS]
    if ids:
        share, rest = divmod(N_REGULAR * CELLS_PER, len(ids))
        lead_each, lead_rest = divmod(N_LEAD * CELLS_PER, len(ids))
        if rest or share < len(ACTIONS) * len(TIMES) * len(PEOPLE):
            raise SystemExit(f"{len(ids)} needs cannot share the {N_REGULAR * CELLS_PER} regular cells equally "
                             f"with each need's {len(ACTIONS) * len(TIMES) * len(PEOPLE)} sub-cells at least once")
    rng = random.Random(SEED)
    people = personas(rng)
    if ids:
        regular_cells = []
        for n in NEEDS:
            subs = sub_cells(n["id"])
            regular_cells += subs + rng.sample(subs, share - len(subs))
        lead_cells = []
        needs_for_lead = ids * lead_each + rng.sample(ids, lead_rest)
        for need in needs_for_lead:
            lead_cells.append(rng.choice(sub_cells(need)))
        hands = deal(regular_cells, [p["pid"] for p in people if p["group"] == "regular"], rng)
        hands |= deal(lead_cells, [p["pid"] for p in people if p["group"] == "lead"], rng)
        for p in people:
            p["cells"] = [dict(c, cid=f"{p['pid']}-C{k + 1:02d}") for k, c in enumerate(hands[p["pid"]])]
    save_json(USERS / "design.json", {"seed": SEED, "personas": people})
    per_need = {}
    for p in people:
        for c in p.get("cells", []):
            per_need[c["need"]] = per_need.get(c["need"], 0) + 1
    print(len(people), "personas,", sum(len(p.get("cells", [])) for p in people), "cells; per need:", per_need)
    for axis, _, _ in C.AXES:
        vals = {}
        for p in people:
            if p["group"] == "regular":
                vals[p[axis]] = vals.get(p[axis], 0) + 1
        print(f"  {axis}: {vals}")


if __name__ == "__main__":
    main()
