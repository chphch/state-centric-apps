"""ExoApp's generator from the command line (README.md, "돌리는 법"). From the dataact folder,
`python3 -I experiments/shared/exoapp/cli.py <command> ...`:

    check <schema.md> [--fragment]                    format violations, or a summary
    smoke <schema.md> --zone Z [--port DB]            a draft build with SQL that does nothing, before any is written
    skeleton <schema.md> [-o F]                       an empty compiled artifact
    compile <schema.md> [--port DB] [--tries 3]       step 1: claude -p writes each item's SQL, three times
            [--kinds fill ...] [--force]              (only units of these kinds; --force writes them again)
    lint <schema.md> [--port DB] [--write]            every try dry-run against the built schema
    examples <schema.md> --zone Z [--port DB]         step 2: claude -p writes each rule's and change's example writes
    check-example <examples.jsonl> <id> ok|wrong      the developer's check of one example
    test <schema.md> --zone Z [--port DB]             step 3: the tries on the examples and random writes
    choose <compiled.json> <kind> <id> <try> --note   the developer's choice for an item whose tries diverge
    twin <schema.md> --zone Z --adapter A --user-db DB   step 4: the app's API and the layer on twin copies
    basis <schema.md> --repo R [--tag T]              step 5: claude -p judges each sentence against its basis
    resolve-basis <basis.jsonl> <id> fixed|dismissed --note
    freeze <schema.md> --zone Z [--port DB]           step 6: freeze what passes
    build <schema.md> <compiled.json> --out F --zone Z [--port DB] [--draft]
    fill <compiled.json> <sql.json> [--frozen]        SQL written by hand ({"<kind> <id>": <sql>})
    describe <schema.md | tables.db> [--json]         what the agent reads

The files of one version sit beside its schema, named from the schema file (15.13.h1.md: 15.13.h1.compiled.json):
<name>.compiled.json, .examples.jsonl, .basis.jsonl, .prompts.jsonl (every prompt a call saw), .test.json and
.twin.json (reports).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # python3 -I leaves this folder's parent out
from exoapp import basis, compiled, compiling, describe, examples, freeze, layer, llmcalls, runtime  # noqa: E402
from exoapp import testing, twin  # noqa: E402
from exoapp.schema import SchemaError, StateSchema, load, stem  # noqa: E402

# The twin copies' adapters (twin.py), each in the folder of the app whose API it runs: --adapter -> its module.
ADAPTERS = {"tasksorg-mcp": Path(__file__).resolve().parents[2] / "conversion" / "tasksorg" / "twin_tasksorg.py"}


def beside(schema: StateSchema, suffix: str) -> Path:
    base = schema.path.parent if schema.path else Path.cwd()
    return base / f"{stem(schema)}{suffix}"


def _artifact(schema: StateSchema, path: Path) -> dict[str, Any]:
    return compiled.load(path) if path.exists() else compiled.skeleton(schema)


def load_adapter(name: str) -> Any:
    """The twin adapter --adapter names, loaded from its app's folder by its path."""
    path = ADAPTERS[name]
    if path.stem not in sys.modules:
        spec = importlib.util.spec_from_file_location(path.stem, path)
        if spec is None or spec.loader is None:
            raise SystemExit(f"no twin adapter at {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[path.stem] = module
        spec.loader.exec_module(module)
    return sys.modules[path.stem]


def _print(value: Any) -> None:
    print(json.dumps(value, indent=1, ensure_ascii=False, default=str))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="exoapp", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)

    def add(name: str, *, schema: bool = True, zone: bool = False, port: bool = False) -> argparse.ArgumentParser:
        p = sub.add_parser(name)
        if schema:
            p.add_argument("schema")
        if zone:
            p.add_argument("--zone", required=True, help="the user's time zone, an IANA name")
        if port:
            p.add_argument("--port", help="the app's database to port (the layer is new without it)")
        return p

    p = add("check")
    p.add_argument("--fragment", action="store_true")
    p = add("smoke", zone=True, port=True)
    p.add_argument("--out")
    p = add("skeleton")
    p.add_argument("-o", "--out")
    p = add("compile", port=True)
    p.add_argument("--compiled")
    p.add_argument("--kinds", nargs="*", choices=compiled.KINDS, help="only units of these kinds (e.g. fill)")
    p.add_argument("--tries", type=int, default=3)
    p.add_argument("--effort", choices=llmcalls.EFFORTS, default=llmcalls.EFFORT["compile"])
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--only", nargs="*")
    p.add_argument("--force", action="store_true")
    p = add("lint", port=True)
    p.add_argument("--compiled")
    p.add_argument("--only", nargs="*")
    p.add_argument("--write", action="store_true", help="record the problems in the tries (and unpick)")
    p = add("examples", zone=True, port=True)
    p.add_argument("--out")
    p.add_argument("--effort", choices=llmcalls.EFFORTS, default=llmcalls.EFFORT["examples"])
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--only", nargs="*")
    p.add_argument("--now", default=examples.NOW_LOCAL)
    p = add("check-example", schema=False)
    p.add_argument("file")
    p.add_argument("id")
    p.add_argument("check", choices=examples.CHECKS)
    p.add_argument("--note", default="")
    p = add("test", zone=True, port=True)
    p.add_argument("--compiled")
    p.add_argument("--examples")
    p.add_argument("--random", type=int, default=150)
    p.add_argument("--seed", type=int, default=testing.SEED)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--report")
    p.add_argument("--no-pick", action="store_true")
    p.add_argument("--only", nargs="*", help="test these items only, on their examples and their tables")
    p.add_argument("--placeholder", action="store_true", help="an item with no try gets SQL that does nothing")
    p = add("choose", schema=False)
    p.add_argument("compiled")
    p.add_argument("kind", choices=compiled.KINDS)
    p.add_argument("id")
    p.add_argument("try_", type=int, metavar="try")
    p.add_argument("--note", required=True)
    p = add("twin", zone=True)
    p.add_argument("--adapter", choices=sorted(ADAPTERS), required=True)
    p.add_argument("--user-db", required=True)
    p.add_argument("--compiled")
    p.add_argument("--random", type=int, default=0)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--now", default=examples.NOW_LOCAL)
    p.add_argument("--work", required=True)
    p.add_argument("--report")
    p = add("basis")
    p.add_argument("--repo", required=True)
    p.add_argument("--tag")
    p.add_argument("--out")
    p.add_argument("--effort", choices=llmcalls.EFFORTS, default=llmcalls.EFFORT["basis"])
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--only", nargs="*")
    p = add("resolve-basis", schema=False)
    p.add_argument("file")
    p.add_argument("id")
    p.add_argument("resolution", choices=basis.RESOLUTIONS)
    p.add_argument("--note", required=True)
    p = add("freeze", zone=True, port=True)
    p.add_argument("--compiled")
    p.add_argument("--examples")
    p.add_argument("--basis")
    p = add("build", zone=True, port=True)
    p.add_argument("compiled")
    p.add_argument("--out", required=True)
    p.add_argument("--draft", action="store_true", help="take entries not frozen and [unverified] marks")
    p = add("fill", schema=False)
    p.add_argument("compiled")
    p.add_argument("sql")
    p.add_argument("--frozen", action="store_true")
    p = add("describe", schema=False)
    p.add_argument("source")
    p.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        return _run(args)
    except (SchemaError, layer.BuildError) as e:
        print(e, file=sys.stderr)
        return 1


def _run(args: argparse.Namespace) -> int:
    c = args.command
    if c in ("check-example", "resolve-basis", "choose", "fill", "describe"):
        return _files(args)
    schema = load(args.schema, fragment=getattr(args, "fragment", False))
    if c == "check":
        marks = schema.unverified()
        print(f"{args.schema}: {len(schema.tables)} tables, {sum(len(t.columns) for t in schema.tables)} columns, "
              f"{len(schema.statements())} changes and rules, {len(compiled.items(schema))} items, {len(marks)} "
              "[unverified] marks")
        for line, what in marks:
            print(f"  line {line}: [unverified: {what}]")
        return 0
    if c == "smoke":
        out = Path(args.out) if args.out else beside(schema, ".smoke.db")
        report = layer.build(schema, compiled.placeholder(schema), out, zone=args.zone, source_db=args.port,
                             require_frozen=False, allow_unverified=True)
        _print({**report, "out": str(out), "unverified": schema.unverified()})
        return 0
    if c == "skeleton":
        out = Path(args.out) if args.out else beside(schema, ".compiled.json")
        compiled.save(compiled.skeleton(schema), out)
        print(f"{out}: {len(compiled.items(schema))} items")
        return 0
    path = Path(args.compiled) if getattr(args, "compiled", None) else beside(schema, ".compiled.json")
    if c == "compile":
        art = _artifact(schema, path)
        summary = compiling.compile_items(schema, art, source_db=args.port, tries=args.tries, effort=args.effort,
                                          workers=args.workers, only=set(args.only) if args.only else None,
                                          force=args.force, prompt_log=beside(schema, ".prompts.jsonl"),
                                          kinds=set(args.kinds) if args.kinds else None)
        compiled.save(art, path)
        _print({"compiled": str(path), **summary})
        return 0
    if c == "lint":
        art = compiled.load(path)
        found = compiling.dry_run(schema, art, source_db=args.port, only=set(args.only) if args.only else None,
                                  write=args.write)
        if args.write:
            compiled.save(art, path)
        _print({"compiled": str(path), "entries_with_failing_tries": len(found), "failing": found})
        return 0
    if c == "examples":
        out = Path(args.out) if args.out else examples.path_for(schema)
        rows = examples.load(out)
        summary = examples.write_examples(schema, rows, effort=args.effort, workers=args.workers, zone=args.zone,
                                          only=set(args.only) if args.only else None, now_local=args.now,
                                          prompt_log=beside(schema, ".prompts.jsonl"), source_db=args.port)
        examples.save(out, rows)
        _print({"examples": str(out), **summary})
        return 0
    if c == "test":
        art = compiled.load(path)
        rows = examples.load(Path(args.examples) if args.examples else examples.path_for(schema))
        report = testing.test(schema, art, rows, zone=args.zone, source_db=args.port, n_random=args.random,
                              seed=args.seed, workers=args.workers, pick=not args.no_pick,
                              only=set(args.only) if args.only else None, placeholder=args.placeholder)
        if not args.no_pick:
            compiled.save(art, path)
        out = Path(args.report) if args.report else beside(schema, ".test.json")
        out.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        statuses: dict[str, int] = {}
        for item in report["items"].values():
            statuses[item.get("status", "?").split(" (")[0].split(":")[0]] = \
                statuses.get(item.get("status", "?").split(" (")[0].split(":")[0], 0) + 1
        _print({"report": str(out), "items": statuses, "diverged": [k for k, v in report["items"].items()
                                                                     if v.get("status") == "diverged"],
                "checked_failures": len(report["checked_failures"]), "counterexamples": len(report["counterexamples"]),
                "developer_items": report.get("developer_items", []), "missing": report["missing"],
                "baseline": report["baseline"]})
        return 0
    if c == "twin":
        adapter = load_adapter(args.adapter)
        art = compiled.load(path)
        now = datetime.fromisoformat(args.now)
        db = Path(args.user_db)
        cases = adapter.fixed_cases(db, now) + adapter.random_cases(db, now, args.random, args.seed)
        report = twin.run(cases, adapter.Server(), user_db=db, now_local=now, zone=args.zone,
                          work=Path(args.work), tables=[t.name for t in schema.tables],
                          build_layer=lambda src, out: layer.build(schema, art, out, zone=args.zone, source_db=src,
                                                                   require_frozen=False, allow_unverified=True))
        out = Path(args.report) if args.report else beside(schema, ".twin.json")
        out.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        _print({"report": str(out), "cases": len(cases), "taken_differently": report["taken_differently"],
                "row_differences": len(report["rows"])})
        return 1 if report["taken_differently"] or report["rows"] else 0
    if c == "basis":
        out = Path(args.out) if args.out else basis.path_for(schema)
        judgments = basis.load(out)
        summary = basis.check(schema, judgments, repo=args.repo, tag=args.tag, effort=args.effort,
                              workers=args.workers, only=set(args.only) if args.only else None,
                              prompt_log=beside(schema, ".prompts.jsonl"))
        basis.save(out, judgments)
        verdicts: dict[str, int] = {}
        for j in judgments:
            verdicts[j["verdict"]] = verdicts.get(j["verdict"], 0) + 1
        _print({"basis": str(out), **summary, "verdicts": verdicts,
                "open_refutations": basis.open_refutations(schema, judgments)})
        return 0
    if c == "freeze":
        art = compiled.load(path)
        rows = examples.load(Path(args.examples) if args.examples else examples.path_for(schema))
        judgments = basis.load(Path(args.basis) if args.basis else basis.path_for(schema))
        report = freeze.freeze(schema, art, rows, judgments, zone=args.zone, source_db=args.port)
        compiled.save(art, path)
        _print({"frozen": len(report["frozen"]), "blocked": report["blocked"]})
        return 0 if not report["blocked"] else 1
    if c == "build":
        report = layer.build(schema, compiled.load(args.compiled), args.out, zone=args.zone, source_db=args.port,
                             require_frozen=not args.draft, allow_unverified=args.draft)
        _print(report)
        return 0
    return 2


def _files(args: argparse.Namespace) -> int:
    c = args.command
    if c == "check-example":
        rows = examples.load(Path(args.file))
        examples.mark(rows, args.id, args.check, args.note)
        examples.save(Path(args.file), rows)
        print(f"{args.id}: {args.check}")
        return 0
    if c == "resolve-basis":
        judgments = basis.load(Path(args.file))
        basis.resolve(judgments, args.id, args.resolution, args.note)
        basis.save(Path(args.file), judgments)
        print(f"{args.id}: {args.resolution}")
        return 0
    if c == "choose":
        art = compiled.load(Path(args.compiled))
        compiling.choose(art, args.kind, args.id, args.try_, args.note)
        compiled.save(art, Path(args.compiled))
        print(f"{args.kind} {args.id}: try {args.try_}")
        return 0
    if c == "fill":
        art = compiled.with_sql(compiled.load(args.compiled), json.loads(Path(args.sql).read_text()),
                                frozen=args.frozen)
        compiled.save(art, args.compiled)
        print(f"{args.compiled}: SQL put in from {args.sql}")
        return 0
    if args.source.endswith(".db"):
        desc = runtime.read_meta(args.source)["description"]
    else:
        desc = describe.describe(load(args.source))
    print(json.dumps(desc, indent=1, ensure_ascii=False) if args.json else describe.render(desc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
