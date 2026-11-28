"""The columns and cells of the story-state matrix of one app (../README.md, 열: app state and 셀).

    python3 matrix.py columns <app>   # the state items of the app's latest version, from its state schema (no model)
    python3 matrix.py mark <app>      # a call marks the state each S story needs; a call that marked none checks it;
                                      # flagged stories are marked once more with the check's notes and checked again
    python3 matrix.py mark-x <app>    # the same for each X story, besides the function of its own it needs (X_NOTE)
    python3 matrix.py all <app>       # the three; <app> may be "all"
    python3 matrix.py summary         # one Markdown table row per app from the saved outputs (no model)

Columns: the latest measured release's state schema, ported to ExoApp from the app's code
(../inputs/<app>/releases/<latest>/exoapp/state_schema/<latest>.md; columns.json names the commit and path it was
copied from). Every column of a stored or runtime table and
every settings key is an item; "App code" (the minimal library) and "Out of scope" are not state. A key family
(one key per list, written with <...>) is one item. Cells: a story's row marks the items the app must read or
change to do what the story wants, and only those it cannot be done without. The marking call sees the story and
the items; the checking call sees the same and the marks, never why they were made. Every answer is kept in
../apps/<app>/cache/ and each call's meta in calls.jsonl (stories.ask). Writes ../apps/<app>/columns.json and
matrix.json. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re

import stories as st

MARK_CHUNK = 8


def latest_schema(app: str) -> tuple[str, str, str, str]:
    """The latest measured release's state schema, the commit and path it was copied from, and the tag."""
    tag = st.versions(app)[-1]["tag"]
    rel = f"releases/{tag}/exoapp/state_schema/{tag}.md"
    o = st.origin(app)[rel]
    return (st.INPUTS / app / rel).read_text(), o["commit"], tag, o["from"]


def strip(text: str, limit: int = 300) -> str:
    text = text.split(" — basis:")[0].strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def parse(text: str) -> tuple[list[dict], dict]:
    """The state items of a state schema: the columns of its stored and runtime tables, and its settings keys."""
    items, tables, table, section, want_desc = [], {}, None, None, False
    for line in text.splitlines():
        m = re.match(r"## [\w-]+\.(\S+) · (stored|runtime)", line)
        if m:
            table, section, want_desc = m.group(1), "columns", True
            tables[table] = {"kind": m.group(2), "desc": ""}
            continue
        if line.startswith("## "):  # App code, Out of scope, or anything else that is not a table
            table, section = None, None
            continue
        if want_desc and line.strip() and not line.startswith("|"):
            tables[table]["desc"], want_desc = strip(line, 400), False
            continue
        if line.startswith(("**Changes**", "**Rules**", "**Access**")):
            section = None
            continue
        if line.startswith("**Keys**") and table:
            section = "keys"
            continue
        if table and section in ("columns", "keys") and line.startswith("| `"):
            cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
            if len(cells) < 4:
                continue
            name = cells[0].split(" or ")[0].strip("`")
            if section == "keys":
                name = re.sub(r"<[^>]*>", "*", name)
                desc = f"{cells[3]} (values: {cells[1]}; default {cells[2]})"
            else:
                desc = cells[3]
            iid = f"{table}.{name}"
            if all(i["id"] != iid for i in items):
                items.append({"id": iid, "table": table, "kind": "setting" if section == "keys" else
                              tables[table]["kind"], "name": name, "desc": strip(desc)})
    return items, tables


def out(app: str):
    return st.app_dir(app)


def columns(app: str) -> None:
    path = out(app) / "columns.json"
    if path.exists():
        print(f"{app}: columns.json exists; skipped")
        return
    text, commit, tag, source = latest_schema(app)
    items, tables = parse(text)
    path.write_text(json.dumps({"version": tag, "commit": commit, "source": source, "tables": tables, "items": items},
                               ensure_ascii=False, indent=1) + "\n")
    kinds = {}
    for i in items:
        kinds[i["kind"]] = kinds.get(i["kind"], 0) + 1
    print(f"{app}: {len(items)} items {kinds} in {len(tables)} tables (version {tag}, commit {commit[:8]}) -> {path}")


MARK_SYSTEM = """You mark which parts of an app's state each user story needs. The app is {name}, {about}. Its state at its latest version is listed below by id: the columns of its tables (stored, or kept only while the app runs), and its settings, each with what it holds.

For each story, list the ids of the state the app must read or change to do what the story wants. Mark an item only when the story cannot be done without it. Mark the columns that hold the information the story reads or changes, and the columns that link rows when the story follows that link. Do not mark columns the app keeps only for its own bookkeeping, or other columns of the same table that the story does not use. If the story needs information that no item holds, write it in missing.

Use only ids from the list. Answer with JSON only: {{"stories": [{{"sid": "<sid>", "needs": ["<id>"], "missing": "<what no item holds, or empty>"}}]}}, with every story given.

State items:

"""
CHECK_SYSTEM = """You check marks that another reader made: for each user story of an app, the parts of the app's state the story needs. The app is {name}, {about}. Its state at its latest version is listed below by id.

A mark is right when the app must read or change that item to do what the story wants, and the story cannot be done without it. For each story, list the marked items it does not need, and the items it needs that are not marked. Columns the app keeps only for its own bookkeeping are not needed; columns that link rows are needed when the story follows that link.

Use only ids from the list. Answer with JSON only: {{"checks": [{{"sid": "<sid>", "not_needed": ["<id>"], "unmarked": ["<id>"], "why": "<one or two sentences, or empty>"}}]}}, with every story given.

State items:

"""


def catalog(cols: dict) -> str:
    lines, seen = [], None
    for i in cols["items"]:
        if i["table"] != seen:
            seen = i["table"]
            t = cols["tables"][seen]
            lines.append(f"\nTable {seen} ({t['kind']}): {t['desc']}")
        lines.append(f"- {i['id']}: {i['desc']}")
    return "\n".join(lines).strip()


X_NOTE = ("Each of these stories also needs something the app's state does not determine (an AI's output, another "
          "service, a device sensor, live voice or video, or logic beyond simple calculation); the app gives that by a "
          "function of its own. Mark only the state the story reads or changes besides that function, and mark nothing "
          "if it reads or changes none.\n\n")


def mark(app: str, cls: str = "S") -> None:
    """cls "S": the S stories, written to matrix.json. cls "X": the X stories, each of which also needs a function of
    its own; the same prompts with X_NOTE before the stories, added to matrix.json under "x"."""
    path = out(app) / "matrix.json"
    if cls == "S" and path.exists():
        print(f"{app}: matrix.json exists; skipped")
        return
    if cls == "X" and "x" in json.loads(path.read_text()):
        print(f"{app}: matrix.json has the X stories; skipped")
        return
    note, sfx = ("", "") if cls == "S" else (X_NOTE, "-x")
    st.set_app(app)
    cols = json.loads((out(app) / "columns.json").read_text())
    known = {i["id"] for i in cols["items"]}
    spec = st.APPS[app]
    cat = catalog(cols)
    msys = MARK_SYSTEM.format(name=spec["name"], about=spec["about"]) + cat
    csys = CHECK_SYSTEM.format(name=spec["name"], about=spec["about"]) + cat
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = [r for r in st.read_jsonl(st.STORIES) if r.get("class") == cls]
    story = lambda r: (f"Story {r['sid']}: {r['story']}\n(From the feature \"{feats[r['fid']]['title']}\": "
                       f"{feats[r['fid']]['user_can_now']})")

    def valid_marks(sids):
        def check(ans) -> list[str]:
            got = {x.get("sid"): x for x in (ans or {}).get("stories", [])}
            outp = [f"story {s} is missing" for s in sids if s not in got]
            for s, x in got.items():
                bad = sorted({i for i in x.get("needs", []) if i not in known})
                if bad:
                    outp.append(f"story {s} uses ids not in the list: {', '.join(bad[:8])}")
            return outp
        return check

    def valid_checks(sids):
        def check(ans) -> list[str]:
            got = {x.get("sid"): x for x in (ans or {}).get("checks", [])}
            return [f"story {s} is missing" for s in sids if s not in got]
        return check

    def do_mark(group: list[dict], notes: dict[str, str] | None = None, step: str = "mark") -> dict:
        sids = [r["sid"] for r in group]
        step += sfx
        body = note + "Stories:\n\n" + "\n\n".join(story(r) for r in group)
        if notes:
            body += ("\n\nA checker found problems with earlier marks for these stories. Mark them again, fixing "
                     "them:\n\n" + "\n\n".join(notes[s] for s in sids))
        ans = st.ask_json(step, ",".join(sids), msys, body, valid_marks(sids), lenient=True)
        return {x["sid"]: {"needs": sorted({i for i in x.get("needs", []) if i in known}),
                           "missing": x.get("missing", "")} for x in ans.get("stories", []) if x.get("sid") in sids}

    def do_check(group: list[dict], marks: dict, step: str = "check-marks") -> dict:
        sids = [r["sid"] for r in group]
        step += sfx
        body = note + "\n\n".join(f"{story(r)}\nMarked: {', '.join(marks[r['sid']]['needs']) or 'nothing'}" for r in group)
        ans = st.ask_json(step, ",".join(sids), csys, body, valid_checks(sids), lenient=True)
        return {x["sid"]: {"not_needed": [i for i in x.get("not_needed", []) if i in known],
                           "unmarked": [i for i in x.get("unmarked", []) if i in known], "why": x.get("why", "")}
                for x in ans.get("checks", []) if x.get("sid") in sids}

    groups = st.chunks(rows, MARK_CHUNK)
    marks = {k: v for part in st.parallel(do_mark, groups) for k, v in part.items()}
    checks = {k: v for part in st.parallel(lambda g: do_check(g, marks), groups) for k, v in part.items()}
    flagged = [r for r in rows if checks.get(r["sid"], {}).get("not_needed") or checks.get(r["sid"], {}).get("unmarked")]
    first_marks, first_checks = dict(marks), dict(checks)
    if flagged:
        notes = {r["sid"]: (f"Story {r['sid']}: marked {', '.join(marks[r['sid']]['needs']) or 'nothing'}; "
                            f"not needed: {', '.join(checks[r['sid']]['not_needed']) or 'none'}; "
                            f"needed but unmarked: {', '.join(checks[r['sid']]['unmarked']) or 'none'}; "
                            f"{checks[r['sid']]['why']}") for r in flagged}
        regroup = st.chunks(flagged, MARK_CHUNK)
        marks.update({k: v for part in st.parallel(lambda g: do_mark(g, notes, "remark"), regroup)
                      for k, v in part.items()})
        checks.update({k: v for part in st.parallel(lambda g: do_check(g, marks, "recheck-marks"), regroup)
                       for k, v in part.items()})
    if not rows and cls == "X":
        flagged = []
    part = {"stories": [r["sid"] for r in rows],
              "marks": {s: marks[s]["needs"] for s in marks}, "missing": {s: marks[s]["missing"] for s in marks
                                                                          if marks[s]["missing"]},
              "open_checks": {s: c for s, c in checks.items() if c["not_needed"] or c["unmarked"]},
              "first_marks": {s: first_marks[s]["needs"] for s in first_marks},
              "first_checks": {s: c for s, c in first_checks.items() if c["not_needed"] or c["unmarked"]},
              "remarked": [r["sid"] for r in flagged]}
    if cls == "S":
        result = {"app": app, "version": cols["version"], "items": [i["id"] for i in cols["items"]], **part}
    else:
        result = json.loads(path.read_text())
        result["x"] = part
        part = result["x"]
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    result = part
    used = {i for s in result["marks"].values() for i in s}
    print(f"{app}: {len(rows)} {cls} stories x {len(cols['items'])} items; {len(used)} items marked by some story; "
          f"{len(flagged)} stories marked again after the check, {len(result['open_checks'])} still flagged -> {path}")


def summary() -> None:
    """Two Markdown tables with one row per app, from the saved outputs (results.md copies them): the matrix, and
    where its rows and columns come from."""
    print("| 앱 | state 하나를 쓰는 story 평균 | 기능 | story (S·X·U) | state 항목 (story 가 쓰는 것) | story 하나가 쓰는 state 평균 | 둘 이상의 story 가 쓰는 state | 다시 표시한 story (남은 지적) |")
    print("|---|---|---|---|---|---|---|---|")
    for app in st.APPS:
        d = out(app)
        if not (d / "matrix.json").exists():
            print(f"| {st.APPS[app]['name']} | (아직) | | | | | | |")
            continue
        feats = st.read_jsonl(d / "features.jsonl")
        rows = st.read_jsonl(d / "stories.jsonl")
        cls = {c: sum(1 for r in rows if r.get("class") == c) for c in ("S", "X", "U")}
        m = json.loads((d / "matrix.json").read_text())
        use = {}
        for needs in m["marks"].values():
            for i in needs:
                use[i] = use.get(i, 0) + 1
        mean = sum(len(v) for v in m["marks"].values()) / max(1, len(m["marks"]))
        per_state = sum(use.values()) / max(1, len(use))
        print(f"| {st.APPS[app]['name']} | {per_state:.2f} | {len(feats)} | {len(rows)} ({cls['S']}·{cls['X']}·{cls['U']}) | "
              f"{len(m['items'])} ({len(use)}) | {mean:.1f} | {sum(1 for c in use.values() if c >= 2)} | "
              f"{len(m['remarked'])} ({len(m['open_checks'])}) |")
    print()
    print("| 앱 | 측정 릴리스 (첫 – 마지막) | 더한 측정 릴리스 | 마지막 API 의 operation | 그 가운데 첫 측정 릴리스부터 있던 것 · "
          "서버를 돌리는 데만 쓰여 뺀 것 | 기능 | 열의 출처 (커밋) |")
    print("|---|---|---|---|---|---|---|")
    for app in st.APPS:
        d = out(app)
        vs = st.versions(app)
        span = f"{vs[0]['tag']} ({vs[0]['date']}) – {vs[-1]['tag']} ({vs[-1]['date']})"
        added = json.loads((d / "added.json").read_text()) if (d / "added.json").exists() else None
        first_seen = json.loads((d / "links.json").read_text())["first_seen"]
        at_first = sum(1 for r in first_seen.values() if r == vs[0]["tag"])
        left_out = sum(len(v) for v in json.loads((d / "left_out_ops.json").read_text()).values())
        feats = st.read_jsonl(d / "features.jsonl")
        cols = json.loads((d / "columns.json").read_text()) if (d / "columns.json").exists() else {}
        print(f"| {st.APPS[app]['name']} | {span} | {added['tag'] + ' (' + added['date'] + ')' if added else ''} | "
              f"{len(first_seen)} | {at_first} · {left_out} | {len(feats)} | {cols.get('version', '')} "
              f"({cols.get('commit', '')[:8]}) |")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["columns", "mark", "mark-x", "all", "summary"])
    ap.add_argument("app", choices=list(st.APPS) + ["all"], nargs="?", default="all")
    args = ap.parse_args()
    if args.step == "summary":
        summary()
        return
    for app in (list(st.APPS) if args.app == "all" else [args.app]):
        out(app).mkdir(parents=True, exist_ok=True)
        for name in (["columns", "mark", "mark-x"] if args.step == "all" else [args.step]):
            {"columns": columns, "mark": mark, "mark-x": lambda a: mark(a, "X")}[name](app)


if __name__ == "__main__":
    main()
