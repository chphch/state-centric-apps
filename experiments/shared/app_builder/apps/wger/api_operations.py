"""wger's API, for step 4's cases (../../case_writer.py) and for the API agent of the first experiment: every operation
the release opens to other programs, read from the release's own URL router and code, in its container (the
release's pg_env.py up first). It is a run of step 4 (../../runs.py) that writes two files:

    <version>.operations.json   the writes; case_writer.py writes one case for each
    <version>.reads.json        the reads

    [{"id": "weightentry.create", "op": "POST /api/v2/weightentry/", "parameters": [],
      "view": "wger.weight.api.views.WeightEntryViewSet", "action": "create",
      "fields": [{"name": "date", "type": "DateField", "required": true, ...}, ...],
      "code": [{"label": "...", "lang": "python", "text": "<the source>"}, ...]}, ...]

    python3 -I api_operations.py 2.0 | 1.0      (on casablanca)

2.0: every route of the REST API (/api/v2/, Django REST framework's router) with each method its view answers. A
view set's action is the router's (create, update, partial_update, destroy, list, retrieve, and the view set's own
actions); a write is POST, PUT, PATCH or DELETE. The id is the route's first part and the action
(weightentry.create). The code is the view set's class (its queryset is what a user reaches, and its perform_create
what the app fills in), the app's own permission classes it names and the app's own classes it builds on, and the
serializer that checks the body, with the serializer's fields as Django REST framework builds them (read only,
required, choices, the table a related field refers to). The permission classes are there because they decide which
methods a view answers: without UpdateOnlyPermission's body, step 4's case writer took the profile's PUT for allowed
(it lets only GET, HEAD, OPTIONS and PATCH through) and wrote a case the app refuses whatever its body (2026-11-27).

1.0: the AJAX endpoints its pages call (no REST API yet). Each takes what to do as `do=...`, so each variant the
view's code handles is an operation of its own, with `do` in its op's query (adapter.py sends it): VARIANTS_1_0 lists
them as read from manager/views.py at the tag, and each is checked here against the router (the route exists) and
the view's source (it compares `do` with that value). Some 1.0 writes are GET requests: the app's pages call them so.

The sources are the code as it is at the release. The fields of a 1.0 variant are written out here from the view's
code (what it reads from request.GET and request.POST), as 1.0 has no serializer to read them from.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for p in (str(HERE), str(HERE.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)
import wger_env  # noqa: E402
from port import Config  # noqa: E402

WRITES = {"POST", "PUT", "PATCH", "DELETE"}

INTROSPECT_2_0 = r'''
import inspect, json, os, re, sys
sys.path.insert(0, "/home/wger/src")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
import django
django.setup()
from django.urls import URLPattern, URLResolver, get_resolver

def walk(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from walk(p.url_patterns, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefix + str(p.pattern), p

def path_of(route):
    r = re.sub(r"\(\?P<(\w+)>[^)]*\)", r"{\1}", route.replace("^", "").replace("$", ""))
    return "/" + r

def field_info(name, f):
    d = {"name": name, "type": type(f).__name__, "required": bool(getattr(f, "required", False)),
         "read_only": bool(getattr(f, "read_only", False)), "allow_null": bool(getattr(f, "allow_null", False))}
    choices = getattr(f, "choices", None)
    if choices:
        d["choices"] = [str(k) for k in list(choices)[:60]]
    rel = getattr(f, "child_relation", None)
    qs = getattr(f, "queryset", None)
    if qs is None and rel is not None:
        qs = getattr(rel, "queryset", None)
    if qs is not None:
        d["refers_to"] = qs.model._meta.db_table
    if rel is not None or getattr(f, "many", False):
        d["many"] = True
    if getattr(f, "help_text", None):
        d["help"] = str(f.help_text)
    return d

def own_sources(classes):
    """The sources of the app's own classes among `classes` (DRF's and Django's are left out), each once."""
    seen, out = set(), []
    for c in classes:
        if not isinstance(c, type) or not c.__module__.startswith("wger") or c in seen:
            continue
        seen.add(c)
        try:
            out.append(inspect.getsource(c))
        except (OSError, TypeError):
            pass
    return out

def source_of(cls, action):
    """The view class's source; for a class the framework makes at run time (an @api_view function's
    WrappedAPIView), the handler function it wraps."""
    try:
        return inspect.getsource(cls)
    except (OSError, TypeError):
        try:
            return inspect.getsource(getattr(cls, action))
        except (OSError, TypeError, AttributeError):
            return None

out = []
for route, p in walk(get_resolver().url_patterns):
    if not route.startswith("api/v2/") or "(?P<format>" in route:
        continue
    cls = getattr(p.callback, "cls", None)
    if cls is None:
        continue
    actions = getattr(p.callback, "actions", None)
    if actions is None:  # an APIView or an @api_view function: the methods it handles
        actions = {m: m for m in ("get", "post", "put", "patch", "delete") if hasattr(cls, m)}
    for method, action in sorted(actions.items()):
        ser = getattr(cls, "serializer_class", None)
        try:
            view = cls()
            view.action, view.request, view.kwargs, view.format_kwarg = action, None, {}, None
            ser = view.get_serializer_class()
        except Exception:
            pass
        try:
            fields = [field_info(n, f) for n, f in ser().fields.items()] if ser else []
        except Exception as e:
            fields = [{"error": repr(e)}]
        out.append({"route": path_of(route), "method": method.upper(), "action": action, "name": p.name,
                    "view": cls.__module__ + "." + cls.__qualname__,
                    "serializer": ser.__module__ + "." + ser.__qualname__ if ser else None, "fields": fields,
                    "view_source": source_of(cls, action),
                    "permission_sources": own_sources(getattr(cls, "permission_classes", ())),
                    "base_sources": own_sources(cls.__mro__[1:]),
                    "serializer_source": source_of(ser, None) if ser else None})
print(json.dumps(out))
'''

INTROSPECT_1_0 = r'''
import ast, inspect, json, os, sys
sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "workout_manager.settings")
from django.core.urlresolvers import get_resolver, RegexURLResolver

def walk(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, RegexURLResolver):
            for x in walk(p.url_patterns, prefix + p.regex.pattern):
                yield x
        else:
            yield prefix + p.regex.pattern, p

def function_source(func):
    """The function's text in its module, its decorators included (Python 2's ast puts a decorated function's line at
    its first decorator; login_required hides the function itself from inspect)."""
    mod = sys.modules[func.__module__]
    text = inspect.getsource(mod)
    lines = text.splitlines()
    body = ast.parse(text).body
    for i, node in enumerate(body):
        if isinstance(node, ast.FunctionDef) and node.name == func.__name__:
            end = body[i + 1].lineno - 1 if i + 1 < len(body) else len(lines)
            chunk = lines[node.lineno - 1:end]
            while chunk and (not chunk[-1].strip() or chunk[-1].lstrip().startswith("#")):
                chunk.pop()
            return "\n".join(chunk)
    return None

out = []
for route, p in walk(get_resolver(None).url_patterns):
    clean = "/" + route.replace("^", "").replace("$", "")
    if "api/" not in clean and "search" not in clean:
        continue
    f = p.callback
    out.append({"route": clean, "name": p.name, "view": f.__module__ + "." + f.__name__,
                "source": function_source(f)})
print(json.dumps(out))
'''

# 1.0's operations: (id, method, path with the query the op fixes, its route parameters, the fields it reads, the
# `do` value the view compares, write or read), as manager/views.py, weight/views.py, exercises/views.py and
# nutrition/views.py at the tag read them.
VARIANTS_1_0: list[dict[str, Any]] = [
    {"id": "user-preferences.set_show-comments", "write": True, "do": "set_show-comments",
     "op": "GET /workout/api/user-preferences?do=set_show-comments", "route": "/workout/api/user-preferences",
     "fields": [{"name": "show", "in": "query", "type": "integer, 1 or 0: whether the workout view shows the "
                 "exercises' comments (manager_userprofile.show_comments)"}]},
    {"id": "user-preferences.set_english-ingredients", "write": True, "do": "set_english-ingredients",
     "op": "GET /workout/api/user-preferences?do=set_english-ingredients", "route": "/workout/api/user-preferences",
     "fields": [{"name": "show", "in": "query", "type": "integer, 1 or 0: whether ingredient searches also show the "
                 "English ingredients (manager_userprofile.show_english_ingredients)"}]},
    {"id": "edit-set.set_order", "write": True, "do": "set_order",
     "op": "GET /workout/api/edit-set?do=set_order", "route": "/workout/api/edit-set",
     "fields": [{"name": "day_id", "in": "query", "type": "the day (manager_day.id) whose sets are ordered"},
                {"name": "order", "in": "query", "type": "the day's sets in their new order, as "
                 "'set-<manager_set.id>,set-<id>,...'; each set's order becomes its place, counted from 1"}]},
    {"id": "edit-set.edit_set", "write": True, "do": "edit_set",
     "op": "POST /workout/api/edit-set?do=edit_set&set={set}&exercise={exercise}",
     "route": "/workout/api/edit-set", "parameters": ["set", "exercise"],
     "fields": [{"name": "set", "in": "query", "type": "the set (manager_set.id) being edited"},
                {"name": "exercise", "in": "query", "type": "the exercise (exercises_exercise.id) of the set whose "
                 "repetitions are edited"},
                {"name": "current_exercise", "in": "form", "type": "the exercise that takes its place in the set "
                 "(the same id to keep it)"},
                {"name": "exercises", "in": "form", "type": "the set's exercises (exercises_exercise.id), given "
                 "once per exercise; the edited one is replaced by current_exercise"},
                {"name": "sets", "in": "form", "type": "integer, at most 6: how many times the set is done"},
                {"name": "setting-<manager_setting.id>", "in": "form", "type": "the new repetitions of an existing "
                 "setting of this set and exercise, or empty to delete that setting"},
                {"name": "new-setting-<any text>", "in": "form", "type": "the repetitions of a new setting; new "
                 "ones are added in the order of these names"}]},
    {"id": "edit-setting.set_order", "write": True, "do": "set_order",
     "op": "GET /workout/api/edit-settting?do=set_order", "route": "/workout/api/edit-settting",
     "fields": [{"name": "order", "in": "query", "type": "a set's settings in their new order, as "
                 "'setting-<manager_setting.id>,setting-<id>,...'; each setting's order becomes its place, counted "
                 "from 1"}]},
    {"id": "edit-set.edit_set_form", "write": False, "do": "edit_set",
     "op": "GET /workout/api/edit-set?do=edit_set", "route": "/workout/api/edit-set",
     "fields": [{"name": "set", "in": "query", "type": "the set (manager_set.id)"},
                {"name": "exercise", "in": "query", "type": "the exercise (exercises_exercise.id)"}],
     "returns": "an HTML form with the set's exercises and the repetitions of each setting of that exercise"},
    {"id": "weight.get_weight_data", "write": False, "do": None,
     "op": "GET /weight/api/get_weight_data/", "route": "/weight/api/get_weight_data/",
     "fields": [{"name": "date_min", "in": "query", "type": "optional, YYYY-MM-DD, the first day (with date_max)"},
                {"name": "date_max", "in": "query", "type": "optional, YYYY-MM-DD, the last day"}],
     "returns": "JSON list of the user's weight entries: x (the date as M/D/YYYY), y (the weight), id"},
    {"id": "exercise.search", "write": False, "do": None,
     "op": "GET /exercise/search/", "route": "/exercise/search/",
     "fields": [{"name": "term", "in": "query", "type": "text the exercise's name contains"}],
     "returns": "JSON list of exercises in the user's language: id, value (the name), label (the name)"},
    {"id": "ingredient.search", "write": False, "do": None,
     "op": "GET /nutrition/ingredient/search/", "route": "/nutrition/ingredient/search/",
     "fields": [{"name": "term", "in": "query", "type": "text the ingredient's name contains"}],
     "returns": "JSON list of ingredients in the user's language (and English if the profile says so): id, value, "
                "label"},
]


def introspect(r: wger_env.Release) -> list[dict[str, Any]]:
    script, python = (INTROSPECT_2_0, "python") if r.tag == "2.0" else (INTROSPECT_1_0, "python")
    out = wger_env.ssh(["docker", "exec", "-i", "-w", "/home/wger/src" if r.tag == "2.0" else "/app",
                        f"{r.key}-app", python, "-"], stdin=script)
    return json.loads(out.strip().splitlines()[-1])


def fields_text(fields: list[dict[str, Any]]) -> str:
    rows = []
    for f in fields:
        if "error" in f:
            rows.append(f"(the serializer could not be built here: {f['error']})")
            continue
        bits = [f["type"]]
        if "in" in f:
            bits = [f"in the {f['in']}", f["type"]]
        for k in ("read_only", "required", "allow_null", "many"):
            if f.get(k):
                bits.append(k.replace("_", " "))
        if f.get("refers_to"):
            bits.append(f"refers to {f['refers_to']}")
        if f.get("choices"):
            bits.append("choices " + ", ".join(f["choices"]))
        if f.get("help"):
            bits.append(f["help"])
        rows.append(f"{f['name']}: " + "; ".join(bits))
    return "\n".join(rows)


def operations_2_0(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for e in found:
        part = e["route"].removeprefix("/api/v2/").split("/")[0]
        params = [s[1:-1] for s in e["route"].split("/") if s.startswith("{") and s.endswith("}")]
        if not e["view_source"]:
            raise SystemExit(f"api_operations.py: {e['method']} {e['route']}: the source of {e['view']} was not found")
        code = [{"label": "The view that answers it (Django REST framework; its queryset is what the user reaches)",
                 "lang": "python", "text": e["view_source"]}]
        if e.get("permission_sources"):
            code.append({"label": "The app's permission classes the view names (they decide which methods and which "
                                  "users it answers)", "lang": "python", "text": "\n\n".join(e["permission_sources"])})
        if e.get("base_sources"):
            code.append({"label": "The app's own classes the view builds on (what it does where the view defines "
                                  "nothing of its own)", "lang": "python", "text": "\n\n".join(e["base_sources"])})
        if e["serializer_source"] and e["method"] != "DELETE":
            code.append({"label": "The serializer that checks its body", "lang": "python",
                         "text": e["serializer_source"]})
            code.append({"label": "The serializer's fields, as Django REST framework builds them", "lang": "text",
                         "text": fields_text(e["fields"])})
        out.append({"id": f"{part}.{e['action']}", "op": f"{e['method']} {e['route']}", "parameters": params,
                    "view": e["view"], "action": e["action"], "serializer": e["serializer"],
                    "fields": e["fields"], "code": code})
    ids = [o["id"] for o in out]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise SystemExit(f"api_operations.py: ids that are not unique: {dup}")
    return out


def operations_1_0(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_route = {e["route"]: e for e in found}
    out = []
    for v in VARIANTS_1_0:
        e = by_route.get(v["route"])
        if e is None or not e["source"]:
            raise SystemExit(f"api_operations.py: {v['id']}: the router has no {v['route']} (or its view's source)")
        if v["do"] and f"== '{v['do']}'" not in e["source"]:
            raise SystemExit(f"api_operations.py: {v['id']}: {e['view']} does not compare `do` with {v['do']!r}")
        code = [{"label": "The view that answers it (a Django view of the app's own pages; it answers only a call "
                          "with the header X-Requested-With: XMLHttpRequest, from a logged-in session)",
                 "lang": "python", "text": e["source"]},
                {"label": "What it reads from the call", "lang": "text", "text": fields_text(v["fields"])}]
        entry = {"id": v["id"], "op": v["op"], "parameters": v.get("parameters", []), "view": e["view"],
                 "action": v["do"], "fields": v["fields"], "code": code}
        if "returns" in v:
            entry["returns"] = v["returns"]
        out.append((v["write"], entry))
    unlisted = sorted(set(by_route) - {v["route"] for v in VARIANTS_1_0})
    if unlisted:
        raise SystemExit(f"api_operations.py: endpoints the list does not cover: {unlisted}")
    return [dict(entry, write=w) for w, entry in out]


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in wger_env.RELEASES:
        print(__doc__)
        return 2
    r = wger_env.release(argv[1])
    cfg = Config.load(HERE / r.tag / "app.json")
    found = introspect(r)
    if r.tag == "2.0":
        ops = operations_2_0(found)
        writes = [o for o in ops if o["op"].split(" ")[0] in WRITES]
        reads = [o for o in ops if o["op"].split(" ")[0] not in WRITES]
    else:
        ops = operations_1_0(found)
        writes = [{k: v for k, v in o.items() if k != "write"} for o in ops if o["write"]]
        reads = [{k: v for k, v in o.items() if k != "write"} for o in ops if not o["write"]]
    with cfg.open_run("step4", "operations") as run:
        for name, items in ((f"{cfg.version}.operations.json", writes), (f"{cfg.version}.reads.json", reads)):
            run.file(name).write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wger {r.tag}: {len(writes)} write operations, {len(reads)} reads -> {run.folder}")
        for o in writes:
            print(f"  write {o['id']}: {o['op']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
