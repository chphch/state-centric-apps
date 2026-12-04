"""Figure fig:story-support (Section 2.2): for each app, the share of its user stories that are supported as the
stories are implemented one at a time with state-centric development, starting from the state of the stories that the
first measured release's API supports and counting an implemented story as supported (as the red line does; @user
2026-12-04), in three kinds of order and in the order the API took the stories, and the share that the API of each
measured release supports.

Reads experiments/story_support/apps/<app>/api_set/trajectory.json (scripts/trajectory.py of that experiment, the story
set built from the latest API's features, with the release added to the measured ones) for every app in that
experiment's inputs/apps.json, and writes paper/figures/fig_story_support.tex, as TikZ so the figure uses the paper's
fonts: the apps four per row, from the largest gap between the median of the random orders and the API (the areas
under the two curves) to the smallest. Both axes are shares of the app's stories, since the apps' story counts
differ by more than tenfold (trajectory.json n). The API's curve and the red one (state-centric development that takes,
release by release, every story the measured releases' APIs have supported so far and adds the state each needs on the
latest version, trajectory.json steps[].exoapp_grow) are straight lines between their values at the measured releases;
the other state-centric curves are drawn through every story.
Standard library only; run from anywhere: python3 scripts/figures/fig_story_support.py [--out DIR]
"""
import argparse
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "experiments" / "story_support"
APPS = ROOT / "experiments" / "story_support" / "inputs" / "apps.json"
OUT = ROOT / "paper" / "figures"

KIND = {"tasksorg": "to-do list", "firefly": "personal finance", "zotero": "reference manager",
        "immich": "photo library", "wger": "workout log", "listenbrainz": "listening history",
        "joplin": "notes", "grocy": "household"}
COLS = 4
MARK = 0.05
# (key in trajectory.json, TikZ style, legend label); drawn in this order, so the order that takes the stories with the most-shared state first (trajectory.json earliest, the fastest order; legend: shared state first) ends on top
CURVES = [("latest", "sideData!70, line width=0.7pt, dash pattern=on 0.6pt off 1.2pt", "shared state last"),
          ("median", "sideData!55, line width=0.6pt", "random: median and 95\\%"),
          ("earliest", "sideData!80!black, line width=0.8pt", "shared state first")]


def gap(t: dict) -> float:
    return t["area"]["random_median"] - t["area"]["api"]


def load(app: str) -> dict:
    t = json.loads((EXP / "apps" / app / "api_set" / "trajectory.json").read_text())
    t["name"] = json.loads(APPS.read_text())[app]["name"]
    t["kind"] = KIND[app]
    return t


def order() -> list[str]:
    """Every app, from the largest gap to the smallest."""
    apps = {a: load(a) for a in json.loads(APPS.read_text())}
    return sorted(apps, key=lambda a: -gap(apps[a]))


def thin(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Drop the points that lie on the straight line between their neighbours."""
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = out[-1], pts[i], pts[i + 1]
        if abs((y1 - y0) * (x2 - x1) - (y2 - y1) * (x1 - x0)) > 1e-9:
            out.append(pts[i])
    out.append(pts[-1])
    return out


def path(pts: list[tuple[float, float]]) -> str:
    return " -- ".join(f"({x:.3f}, {y:.3f})" for x, y in thin(pts))


def panel(lines: list[str], t: dict, ox: float, oy: float, w: float, h: float, ylabels: bool) -> None:
    """One app's plot with its lower-left corner at (ox, oy), w cm and h cm for 100 percent."""
    n = t["n"]

    def X(k: float) -> float:
        return ox + k / n * w

    def Y(v: float) -> float:
        return oy + v / n * h

    for pct in (0, 50, 100):
        lines.append(f"  \\draw[black!{25 if pct == 0 else 10}, line width=0.4pt] ({ox:.3f}, {oy + pct / 100 * h:.3f}) -- "
                     f"({ox + w:.3f}, {oy + pct / 100 * h:.3f});")
        if pct:
            lines.append(f"  \\draw[black!10, line width=0.4pt] ({ox + pct / 100 * w:.3f}, {oy:.3f}) -- "
                         f"({ox + pct / 100 * w:.3f}, {oy + h:.3f});")
        if ylabels:
            lines.append(f"  \\node[anchor=east, inner sep=0pt, text=black!55] at ({ox - 0.06:.3f}, "
                         f"{oy + pct / 100 * h:.3f}) {{{pct}}};")
        lines.append(f"  \\node[anchor=north, inner sep=0pt, text=black!55] at ({ox + pct / 100 * w:.3f}, {oy - 0.07:.3f}) "
                     f"{{{pct}}};")
    # two lines, so that four titles fit across the page
    lines.append(f"  \\node[anchor=base west, inner sep=0pt] at ({ox:.3f}, {oy + h + 0.45:.3f}) "
                 f"{{\\textbf{{{t['name']}}}, {t['kind']}}};")
    lines.append(f"  \\node[anchor=base west, inner sep=0pt, text=black!55] at ({ox:.3f}, {oy + h + 0.15:.3f}) "
                 f"{{{n} stories}};")
    ks = range(n + 1)
    r = t["random"]
    lo, hi = [t["start"]] + r["lo"], [t["start"]] + r["hi"]
    band = [(X(k), Y(v)) for k, v in zip(ks, lo)] + [(X(k), Y(v)) for k, v in reversed(list(zip(ks, hi)))]
    lines.append(f"  \\fill[sideData!16] {path(band[:n + 1])} -- {path(band[n + 1:])} -- cycle;")
    for key, style, _ in CURVES:
        vals = [t["start"]] + (r["median"] if key == "median" else t[key])
        lines.append(f"  \\draw[{style}, line join=round] {path([(X(k), Y(v)) for k, v in zip(ks, vals)])};")
    steps = t["steps"]
    lines.append(f"  \\draw[sideOrder, line width=0.7pt, line join=round] "
                 + " -- ".join(f"({X(q['x']):.3f}, {Y(q['exoapp_grow']):.3f})" for q in steps) + ";")
    for q in steps:
        lines.append(f"  \\fill[sideOrder] ({X(q['x']):.3f}, {Y(q['exoapp_grow']):.3f}) circle ({MARK:.3f});")
    lines.append(f"  \\draw[sideApi, line width=0.9pt, line join=round] "
                 + " -- ".join(f"({X(q['x']):.3f}, {Y(q['api']):.3f})" for q in steps) + ";")
    for q in steps:
        lines.append(f"  \\filldraw[draw=white, fill=sideApi, line width=0.3pt] ({X(q['x']) - MARK:.3f}, "
                     f"{Y(q['api']) - MARK:.3f}) rectangle ({X(q['x']) + MARK:.3f}, {Y(q['api']) + MARK:.3f});")


def legend(lines: list[str], x: float, y: float) -> None:
    lines.append(f"  \\node[anchor=west, inner sep=0pt] at ({x:.3f}, {y:.3f}) {{\\statelabel:}};")
    lx = x + 1.85
    for key, style, label in reversed(CURVES):
        if key == "median":
            lines.append(f"  \\fill[sideData!16] ({lx:.3f}, {y - 0.08:.3f}) rectangle ({lx + 0.4:.3f}, {y + 0.08:.3f});")
        lines.append(f"  \\draw[{style}] ({lx:.3f}, {y:.3f}) -- ({lx + 0.4:.3f}, {y:.3f});")
        lines.append(f"  \\node[anchor=west, inner sep=0pt] at ({lx + 0.48:.3f}, {y:.3f}) {{{label}}};")
        lx += 0.48 + 0.115 * len(label.replace("\\", "")) + 0.35
    lines.append(f"  \\draw[sideOrder, line width=0.7pt] ({lx:.3f}, {y:.3f}) -- ({lx + 0.4:.3f}, {y:.3f});")
    lines.append(f"  \\fill[sideOrder] ({lx + 0.2:.3f}, {y:.3f}) circle ({MARK:.3f});")
    lines.append(f"  \\node[anchor=west, inner sep=0pt] at ({lx + 0.48:.3f}, {y:.3f}) {{in the API's order}};")
    lx += 0.48 + 0.115 * len("in the API's order") + 0.6
    lines.append(f"  \\draw[sideApi, line width=0.9pt] ({lx:.3f}, {y:.3f}) -- ({lx + 0.4:.3f}, {y:.3f});")
    lines.append(f"  \\filldraw[draw=white, fill=sideApi, line width=0.3pt] ({lx + 0.2 - MARK:.3f}, {y - MARK:.3f}) "
                 f"rectangle ({lx + 0.2 + MARK:.3f}, {y + MARK:.3f});")
    lines.append(f"  \\node[anchor=west, inner sep=0pt] at ({lx + 0.48:.3f}, {y:.3f}) {{API of each release}};")


def grid(names: list[str]) -> list[str]:
    """COLS apps per row across the page."""
    apps = [load(a) for a in names]
    w, h, colw, rowh = 3.55, 2.3, 4.35, 3.65
    lines = ["%% fig_story_support.tex -- \\ref{fig:story-support}. Generated by scripts/figures/fig_story_support.py",
             "%% from experiments/story_support (apps/<app>/api_set/trajectory.json); do not edit by hand.",
             "\\begin{tikzpicture}[x=1cm, y=1cm, font=\\scriptsize]",
             "  \\definecolor{sideData}{HTML}{3A68AE}",
             "  \\definecolor{sideApi}{HTML}{8A8A8A}",
             "  \\definecolor{sideOrder}{HTML}{C0504D}"]
    rows = math.ceil(len(apps) / COLS)
    for i, t in enumerate(apps):
        r, c = divmod(i, COLS)
        panel(lines, t, 0.55 + c * colw, (rows - 1 - r) * rowh, w, h, ylabels=True)
    lines.append(f"  \\node[rotate=90, anchor=south, inner sep=0pt] at (-0.05, {((rows - 1) * rowh + h) / 2:.3f}) "
                 "{stories supported (\\%)};")
    cols = min(len(apps), COLS)
    lines.append(f"  \\node[anchor=north, inner sep=0pt] at ({0.55 + ((cols - 1) * colw + w) / 2:.3f}, -0.4) "
                 "{stories implemented (\\%)};")
    legend(lines, 0.55, (rows - 1) * rowh + h + 1.05)
    lines.append("\\end{tikzpicture}")
    return lines


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=OUT, help="the folder to write fig_story_support.tex to")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    names = order()
    print("from the largest gap:", ", ".join(names))
    (args.out / "fig_story_support.tex").write_text("\n".join(grid(names)) + "\n")
    print(f"wrote {args.out / 'fig_story_support.tex'}")


if __name__ == "__main__":
    main()
