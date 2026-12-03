# /// script
# requires-python = ">=3.10"
# dependencies = ["matplotlib"]
# ///
"""The trajectory figure of one app (../README.md, 지원되는 story 의 궤적).

    uv run plot_api_set.py <app> [--slide]   # reads ../apps/<app>/api_set/trajectory.json; --slide leaves the title
                                             # out (trajectory_slide.png)
    uv run plot_api_set.py <app> --grid      # one cell of a deck slide that gathers several apps
                                             # (trajectory_grid.png)

ExoApp's earliest and latest orders and the middle 95% of the random orders (with their median) are the main lines;
ExoApp that takes, release by release, the stories the APIs have supported so far (Figure 2's red line, steps[].exoapp_grow) and the real API are drawn with them, a point and a release label at each
measured release, the added one (add_release.py) like the rest. Writes trajectory.png in the same folder.
--grid draws the same lines and release labels at the size of one cell of that slide, so that its text shows at its
point size there; the slide gives the title, the legend and the axis names once, so the picture leaves them out.
"""
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.transforms import Bbox


def crosses(box, seg) -> bool:
    """Whether the segment ((x1, y1), (x2, y2)) enters the box (Liang-Barsky clipping), all in display units."""
    (x1, y1), (x2, y2) = seg
    dx, dy, t0, t1 = x2 - x1, y2 - y1, 0.0, 1.0
    for p, q in ((-dx, x1 - box.x0), (dx, box.x1 - x1), (-dy, y1 - box.y0), (dy, box.y1 - y1)):
        if p == 0:
            if q < 0:
                return False
        elif p < 0:
            t0 = max(t0, q / p)
        else:
            t1 = min(t1, q / p)
        if t0 > t1:
            return False
    return True


def place_labels(ax, labels: dict[tuple, str], size: float) -> None:
    """Write each release label {(x, y) in %: text} beside its point, in `size` points, where it crosses no line (the
    axes' frame included), no other point's marker, and neither the legend nor a label put before it: the nearest
    such place, trying 2.5, 6 and 10 points away and at each distance right below first, then right above, left
    above, left below, below and above. A place must keep the label off the tick labels: inside the axes, or above
    or right of them in the picture's top and right margins. When no place is clear, the label goes where it crosses
    the fewest lines and markers; covering the legend or another label is worse than any number of lines, and only
    when every place within 10 points covers one are places 14 and 18 points away tried (two points close together,
    such as Grocy's v3.1.3 and v4.2.0). A label centred under or over its point slides sideways to stay inside the
    axes. The rightmost point is labelled first: its corner leaves it the fewest places."""
    fig = ax.figure
    rend = fig.canvas.get_renderer()
    frame, pad = ax.get_window_extent(rend), rend.points_to_pixels(1)
    corners = [(frame.x0, frame.y0), (frame.x1, frame.y0), (frame.x1, frame.y1), (frame.x0, frame.y1)]
    lines, marks = [list(zip(corners, corners[1:] + corners[:1]))], []  # the axes' frame is a line too
    for line in ax.get_lines():
        p = line.get_transform().transform(line.get_xydata())
        lines.append(list(zip(p[:-1], p[1:])))  # a line's segments: crossing any of them is crossing the line once
        if line.get_marker() not in (None, "None", "", " "):
            marks += [(q, rend.points_to_pixels(line.get_markersize() / 2)) for q in p]
    taken = [ax.get_legend().get_window_extent(rend)] if ax.get_legend() else []
    near = 18  # the places within 10 points: 3 distances x 6 directions
    places = [place for g in (2.5, 6, 10, 14, 18) for place in (((g, -g), "left", "top"), ((g, g), "left", "bottom"),
                                                                 ((-g, g), "right", "bottom"), ((-g, -g), "right", "top"),
                                                                 ((0, -g), "center", "top"), ((0, g), "center", "bottom"))]
    for xy, text in sorted(labels.items(), reverse=True):
        at = ax.transData.transform(xy)
        others = [Bbox.from_extents(q[0] - r, q[1] - r, q[0] + r, q[1] + r) for q, r in marks
                  if abs(q[0] - at[0]) + abs(q[1] - at[1]) > 0.5]
        best = None
        for k, (off, ha, va) in enumerate(places):
            a = ax.annotate(text, xy, textcoords="offset points", xytext=off, ha=ha, va=va, fontsize=size,
                            color="#555555", annotation_clip=False)
            b = a.get_window_extent(rend).padded(pad)
            shift = min(0, frame.x1 - b.x1) + max(0, frame.x0 - b.x0)  # a label centred under or over its point
            if ha == "center" and shift:  # slides sideways to stay inside the frame
                a.xyann = (off[0] + shift / pad, off[1])
                b = a.get_window_extent(rend).padded(pad)
            inside = frame.x0 <= b.x0 and b.x1 <= fig.bbox.x1 and frame.y0 <= b.y0 and b.y1 <= fig.bbox.y1
            covers = sum(b.overlaps(o) for o in taken)
            hits = sum(any(crosses(b, s) for s in segs) for segs in lines) + sum(b.overlaps(o) for o in others)
            score = (not inside, covers > 0, k >= near, covers, hits, k)
            if best is None or score < best[0]:
                if best is not None:
                    best[1].remove()
                best = (score, a, b)
            else:
                a.remove()
        taken.append(best[2])


app = sys.argv[1]
d = Path(__file__).resolve().parents[1] / "apps" / app / "api_set"
t = json.loads((d / "trajectory.json").read_text())
n, s0 = t["n"], t["start"]
xs = [100 * k / n for k in range(0, n + 1)]  # stories implemented, as % of n
pct = lambda ys: [100 * y / n for y in ys]
grid = "--grid" in sys.argv  # one cell of a deck slide of several apps
GRID_CELL = (3.05, 1.18)  # inches: the picture's size on that slide
GRID_MARGINS = dict(left=0.24, right=0.14, bottom=0.17, top=0.13)  # inches around the axes, the same in every cell
if grid:
    fig = plt.figure(figsize=GRID_CELL, dpi=400)
    w, h = GRID_CELL
    m = GRID_MARGINS
    ax = fig.add_axes((m["left"] / w, m["bottom"] / h, 1 - (m["left"] + m["right"]) / w,
                       1 - (m["bottom"] + m["top"]) / h))
else:
    fig, ax = plt.subplots(figsize=(6.4, 4.2), dpi=200)
r = t["random"]
ax.fill_between(xs, pct([s0] + r["lo"]), pct([s0] + r["hi"]), color="#3A68AE", alpha=0.18, lw=0,
                label="ExoApp, random orders (middle 95%)")
ax.plot(xs, pct([s0] + r["median"]), color="#3A68AE", lw=1.4, label="ExoApp, random orders (median)")
ax.plot(xs, pct([s0] + t["earliest"]), color="#1F3F73", lw=1.1, ls=(0, (4, 2)), label="ExoApp, earliest order")
ax.plot(xs, pct([s0] + t["latest"]), color="#7FA3D6", lw=1.1, ls=(0, (4, 2)), label="ExoApp, latest order")
steps = t["steps"]
sx = [100 * z["x"] / n for z in steps]
ax.plot(sx, [100 * z["exoapp_grow"] / n for z in steps], color="#C0504D", lw=1.2, marker="o", ms=3,
        label="ExoApp, the API's stories taken release by release")
ax.plot(sx, [100 * z["api"] / n for z in steps], color="#555555", lw=1.6, marker="s", ms=3.5,
        label="API (real releases)")
tags: dict[tuple, list[str]] = {}
for z in steps[1:]:  # releases that land on the same point share one label instead of printing over each other
    tags.setdefault((z["x"], z["api"]), []).append(z["tag"])
labels = {(100 * x / n, 100 * y / n): ", ".join(names) for (x, y), names in tags.items()}
ax.set_xlim(0, 100)
ax.set_ylim(0, 102)
if grid:
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_yticks([0, 50, 100])
    ax.tick_params(labelsize=6.5, length=2, width=0.5, pad=1.5)
    for spine in ax.spines.values():
        spine.set_linewidth(0.6)
    place_labels(ax, labels, 5.5)
else:
    ax.set_xlabel(f"Stories implemented (% of {n})")
    ax.set_ylabel("Stories supported (%)")
slide = "--slide" in sys.argv or grid  # for a deck: the title goes in the slide, not in the picture
if not slide:
    ax.set_title(f"{app}: {n} stories", fontsize=10)
ax.grid(alpha=0.25, lw=0.5)
if not grid:
    ax.legend(fontsize=7, loc="lower right", frameon=False)
    fig.tight_layout()
    place_labels(ax, labels, 6.5)  # after the layout, so the places are measured where they will be drawn
out = d / ("trajectory" + ("_grid.png" if grid else "_slide.png" if slide else ".png"))
fig.savefig(out)
print(out)
