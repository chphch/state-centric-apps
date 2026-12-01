"""Step 3, putting a bug in (README §버그 묶음을 만드는 순서, 3단계 and its table of how each type is put in).

A bug is one change to one part of a clean version. Which part and how each type changes it:

    rule sentence    the sentence of a state rule in the state spec, changed by a call by one of six methods; the
                     app builder then translates the changed sentence again (backend.retranslate)
    translated sql   the SQL of a rule, changed by a call, kept only when the rule's examples still all pass
    state schema     code: a column of a table is taken out, or who fills it (user or app) is turned round
    state documentation  a call changes or removes one item of what the agent reads
    state-code link  a call changes what a server- or device-side code follows or where it writes its result
    code library     a call changes the body of an SQL function or of server- or device-side code, by a method
    stale row, agent planning, concurrency   no change here (bundle.py makes them from runs)

A second call, which does not see the first call's explanation, checks that what changed is what the method says and
nothing else. Both are `claude -p` calls (common.Llm). Everything else is code."""
from __future__ import annotations

import copy
import json
import re
from typing import Any

from . import common
from .backend import Backend
from .version import Version, doc_items, place_of, set_doc_item

NO_METHOD = {"state documentation": "remove the explanation of this item or make it wrong",
             "state-code link": "change which table or which change the code follows, or the column its result is "
                                "written to",
             "state schema": "take out a column, or turn round who fills it"}
SCHEMA_OPS = ("remove column", "turn round who fills it")  # the state schema bug's two changes (README step 3)
JSON_TYPES = ("translated sql",)  # the part is a JSON object, the others are text
ENTRY_KEYS = ("read", "write", "trigger", "constraint")


class InjectError(Exception):
    """A bug that cannot be made at this spot with this method (the call's answer was unusable, the app does not
    build, an example fails). The pipeline tries another method, then another spot."""


def method_for(app: str, spot: dict[str, Any], seed: int, attempt: int) -> str:
    """The method of a rule sentence, a translated SQL or a code library bug: drawn by the seed from the six, a
    different one for each retry."""
    order = list(common.METHODS)
    common.seeded(app, spot["type"], spot["id"], seed, "method").shuffle(order)
    return order[attempt % len(order)]


# ── the part, as it is ──────────────────────────────────────────────────────────────────────────────────────────
def _sentence_re(rid: str) -> re.Pattern[str]:
    return re.compile(rf"(?m)^(- `{re.escape(rid)}` )(.*?)( — basis: .*)?$")


def sentence_of(schema_text: str, rid: str) -> str:
    m = _sentence_re(rid).search(schema_text)
    if not m:
        raise InjectError(f"no line for rule {rid} in the state spec")
    return m.group(2)


def with_sentence(schema_text: str, rid: str, new: str) -> str:
    if not _sentence_re(rid).search(schema_text):
        raise InjectError(f"no line for rule {rid} in the state spec")
    return _sentence_re(rid).sub(lambda m: f"{m.group(1)}{new}{m.group(3) or ''}", schema_text, count=1)


def entry_body(rules: dict[str, Any], rid: str) -> tuple[str, Any]:
    e = rules["rules"][rid]
    kind = next(k for k in ENTRY_KEYS if k in e)
    return kind, e[kind]


def code_body(version: Version, name: str) -> tuple[str, str, str]:
    """(where, key, text) of an SQL function (in the rules) or of server- or device-side code (in the library)."""
    if name in version.rules.get("functions", {}):
        return "rules", name, version.rules["functions"][name]
    for key, text in version.library.items():
        if key == name or key.rsplit(".", 1)[0] == name:
            return "library", key, text
    raise InjectError(f"no code body named {name}")


def link_line(schema_text: str, name: str) -> str:
    m = re.search(rf"(?m)^- `{re.escape(name)}`(?:\([^)]*\))? · (?:server|device): (.*?)( — basis: .*)?$", schema_text)
    if not m:
        raise InjectError(f"no app code line for {name}")
    return m.group(1)


def with_link_line(schema_text: str, name: str, new: str) -> str:
    pat = re.compile(rf"(?m)^(- `{re.escape(name)}`(?:\([^)]*\))? · (?:server|device): )(.*?)( — basis: .*)?$")
    if not pat.search(schema_text):
        raise InjectError(f"no app code line for {name}")
    return pat.sub(lambda m: f"{m.group(1)}{new}{m.group(3) or ''}", schema_text, count=1)


def original_of(version: Version, spot: dict[str, Any]) -> Any:
    t, sid = spot["type"], spot["id"]
    if t == "rule sentence":
        return sentence_of(version.schema, sid)
    if t == "translated sql":
        return entry_body(version.rules, sid)[1]
    if t == "state documentation":
        return next(d["text"] for d in doc_items(version.doc) if d["id"] == sid)
    if t == "state-code link":
        return link_line(version.schema, sid)
    if t == "code library":
        return code_body(version, sid)[2]
    raise InjectError(f"{t} has no part to change")


def with_part(version: Version, spot: dict[str, Any], new: Any, name: str) -> Version:
    """The version with the spot's part replaced by `new` (the app's other files unchanged)."""
    v = version.copy(name)
    t, sid = spot["type"], spot["id"]
    if t == "rule sentence":
        v.schema = with_sentence(v.schema, sid, new)
    elif t == "translated sql":
        kind, _ = entry_body(v.rules, sid)
        v.rules["rules"][sid][kind] = new
    elif t == "state documentation":
        v.doc = set_doc_item(v.doc, sid, None if not str(new).strip() else new)
    elif t == "state-code link":
        v.schema = with_link_line(v.schema, sid, new)
    elif t == "code library":
        where, key, _ = code_body(v, sid)
        if where == "rules":
            v.rules["functions"][key] = new
        else:
            v.library[key] = new
    else:
        raise InjectError(f"{t} has no part to change")
    return v


# ── the state schema bug: code only ─────────────────────────────────────────────────────────────────────────────
def _column_row(schema_text: str, table: str, column: str) -> tuple[int, int, list[str]]:
    """(start, end, cells) of the column's row in the table's section of the state spec."""
    sec = re.search(rf"(?m)^## [\w]+\.{re.escape(table)} · .*$", schema_text)
    if not sec:
        raise InjectError(f"no section for table {table}")
    nxt = re.search(r"(?m)^## ", schema_text[sec.end():])
    end = sec.end() + (nxt.start() if nxt else len(schema_text) - sec.end())
    m = re.search(rf"(?m)^\| `{re.escape(column)}` \|.*$", schema_text[sec.end():end])
    if not m:
        raise InjectError(f"no row for column {table}.{column}")
    start, stop = sec.end() + m.start(), sec.end() + m.end()
    cells = [c.strip() for c in schema_text[start:stop].strip().strip("|").split("|")]
    return start, stop, cells


def rules_naming(rules: dict[str, Any], table: str, column: str) -> list[str]:
    """The rules (and SQL functions) whose translation names `column` of `table`: the ones the app builder's step 2
    must translate again when the column leaves the state spec (their SQL would not build)."""
    word = re.compile(rf"\b{re.escape(column)}\b")
    out = [rid for rid, e in (rules.get("rules") or {}).items()
           if word.search(json.dumps({k: e.get(k) for k in ENTRY_KEYS})) and
           (rid.split(".", 1)[0] == table or re.search(rf"\b{re.escape(table)}\b", json.dumps(e)))]
    out += [f for f, text in (rules.get("functions") or {}).items()
            if word.search(text) and re.search(rf"\b{re.escape(table)}\b", text)]
    return sorted(out)


def schema_bug(version: Version, spot: dict[str, Any], app: str, seed: int, name: str, attempt: int = 0,
               only: str | None = None) -> tuple[Version, dict[str, Any]]:
    """Take the column out, or turn round who fills it (set by user <-> app). The row-turn needs a column with exactly
    one of the two; a column set by both has its user part taken out. Each try draws again (a try that made no bug
    a request sees goes on to the other change); `only` (one of SCHEMA_OPS) makes every try that change."""
    table, column = spot["id"].split(".", 1)
    start, stop, cells = _column_row(version.schema, table, column)
    before = " | ".join(cells)
    set_by = {x.strip() for x in cells[2].split(",")}
    ops = ["remove column"] + (["turn round who fills it"] if set_by & {"user", "app"} else [])
    if only is not None:
        if only not in ops:
            raise InjectError(f"{spot['id']}: no change {only!r} for this column")
        ops = [only]
    op = common.seeded(app, spot["id"], seed, "schema op", attempt).choice(ops)
    if op == "remove column":
        text = version.schema[:start].rstrip("\n") + version.schema[stop:]
        what = f"column {table}.{column} is not in the state spec"
    else:
        new = {"app"} if "user" in set_by and "app" in set_by else ({"user"} if "app" in set_by else {"app"})
        if set_by == {"user", "app"}:
            new = {"app"}
        cells[2] = ", ".join(sorted(new))
        text = version.schema[:start] + "| " + " | ".join(cells) + " |" + version.schema[stop:]
        what = f"{table}.{column} is set by {' and '.join(sorted(new))} instead of {' and '.join(sorted(set_by))}"
    v = version.copy(name)
    v.schema = text
    return v, {"method": op, "what": what, "before": before}


# ── the calls ───────────────────────────────────────────────────────────────────────────────────────────────────
def _show(part: Any) -> str:
    return part if isinstance(part, str) else json.dumps(part, indent=1, ensure_ascii=False, sort_keys=True)


def _same_form(old: Any, new: Any) -> bool:
    if isinstance(old, dict):
        return isinstance(new, dict) and set(new) == set(old)
    return isinstance(new, str)


def inject_call(llm: common.Llm, spot: dict[str, Any], original: Any, method: str) -> dict[str, Any]:
    prompt = (f"Kind of part: {spot['type']} ({spot['kind']}), named {spot['id']}\nMethod: {method}\n\n"
              f"The part:\n{_show(original)}\n")
    out = llm.json("bug injector", prompt, common.prompt_file("bug_injector.md"), tag=spot["id"])
    if not isinstance(out, dict) or "new" not in out:
        raise InjectError("the injector gave no \"new\"")
    new = out["new"]
    if spot["type"] == "state documentation" and new is None:
        new = ""
    if not _same_form(original, new) and not (spot["type"] == "state documentation" and new == ""):
        raise InjectError("the injector's part is not in the form of the original")
    if new == original:
        raise InjectError("the injector changed nothing")
    return {"new": new, "what": str(out.get("what", ""))}


def check_call(llm: common.Llm, spot: dict[str, Any], original: Any, new: Any, method: str) -> dict[str, Any]:
    """The check sees the original, the changed part and the method, not the injector's sentence."""
    prompt = f"Method: {method}\n\nBefore:\n{_show(original)}\n\nAfter:\n{_show(new)}\n"
    out = llm.json("injection check", prompt, common.prompt_file("injection_check.md"), tag=spot["id"])
    return {"ok": bool(isinstance(out, dict) and out.get("ok")), "answer": out}


def _built(fn: Any, v: Version) -> Any:
    """A backend call on a changed version; what it raises (the version does not build, step 2 fails) is a try that
    fails, not a crash."""
    try:
        return fn(v)
    except InjectError:
        raise
    except Exception as e:  # noqa: BLE001
        raise InjectError(f"the changed version fails: {type(e).__name__}: {str(e)[:200]}") from None


def make_bug(llm: common.Llm, backend: Backend, clean: Version, spot: dict[str, Any], *, app: str, seed: int,
             attempt: int, name: str, log: Any = None, schema_op: str | None = None) -> dict[str, Any]:
    """One try at a bug of the spot's type: the buggy version and its record (method, what, the check). Raises
    InjectError when this try fails; the pipeline calls it again with the next attempt."""
    t = spot["type"]
    if t == "state schema":
        v, rec = schema_bug(clean, spot, app, seed, name, attempt, only=schema_op)
        # the app builder's step 2 on the changed spec: the rules whose SQL names a removed column are translated
        # again; the others keep their translation, stamped for the new spec (translate() does that when no sentence
        # changed), since the app refuses rules translated from another version of the spec (pg.check)
        touched = rules_naming(clean.rules, *spot["id"].split(".", 1)) if rec["method"] == "remove column" else []
        if touched:
            v = _built(lambda x: backend.retranslate(x, touched, log), v)
        else:
            v.rules = backend.stamp(v)
        v.doc = _built(backend.render_doc, v)
        rec |= {"check": None, "attempt": attempt, "retranslated": touched}
    else:
        method = NO_METHOD.get(t) or method_for(app, spot, seed, attempt)
        original = original_of(clean, spot)
        made = inject_call(llm, spot, original, method)
        chk = check_call(llm, spot, original, made["new"], method)
        if not chk["ok"]:
            raise InjectError(f"the check refused the change: {chk['answer']}")
        v = with_part(clean, spot, made["new"], name)
        if t == "rule sentence":
            v = _built(lambda x: backend.retranslate(x, [spot["id"]], log), v)
        elif t in ("state-code link",):
            v.rules = backend.stamp(v)  # the spec changed outside any rule: the rules stamped for it, as step 2 does
            v.doc = _built(backend.render_doc, v)
        elif t == "translated sql":
            ex = backend.examples_pass(v, spot["id"])
            if not ex["passed"]:
                raise InjectError(f"the rule's examples fail with the change: {ex['detail'][:200]}")
            rec_ex = ex
        rec = {"method": method, "what": made["what"], "before": _show(original), "after": _show(made["new"]),
               "check": chk["answer"], "attempt": attempt, "examples": rec_ex if t == "translated sql" else None}
    built = backend.replay(v, [], backend.user, "", initial=None)  # builds the version; a refusal here is an error
    if built.get("error"):
        raise InjectError(f"the version does not build: {built['error'][:200]}")
    return {"version": v, "record": {"type": t, "spot": spot["id"], "place": place_of(spot, clean), **rec}}


def inject(llm: common.Llm, backend: Backend, clean: Version, spot: dict[str, Any], *, app: str, seed: int,
           name: str, tries: int = 4, log: Any = None, accept: Any = None, schema_op: str | None = None
           ) -> dict[str, Any] | None:
    """The first try that makes a bug, or None (the spot is skipped). `accept(version)` may turn a made version down (a
    bug that no request of the spot can see is no bug to find): it returns something true to keep it, and the next try
    uses the next method. The tries that failed are kept in the result's `failed_tries` (and in the spot's when none
    made a bug)."""
    failed = []
    for attempt in range(tries):
        try:
            made = make_bug(llm, backend, clean, spot, app=app, seed=seed, attempt=attempt, name=name, log=log,
                            schema_op=schema_op)
            if accept is not None:
                kept = accept(made["version"])
                if not kept:
                    failed.append(f"nothing in the spot's requests sees it: {made['record'].get('what', '')[:200]}")
                    continue
                made["accepted"] = kept
            made["record"]["failed_tries"] = failed
            return made
        except InjectError as e:
            failed.append(str(e)[:300])
        except (ValueError, KeyError) as e:  # an answer that is not what the call asked for
            failed.append(f"{type(e).__name__}: {e}"[:300])
    spot["failed_tries"] = failed
    return None
