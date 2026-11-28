"""Which API operations of an app are in its code at a given release, read from the app's git history with no model
call (../README.md, 측정 릴리스 더하기). add_release.py uses it to pick the release it adds between two measured
releases.

    python3 code_ops.py <app> <tag> [<tag> ...]   # how many operations of each measured release each tag's code has
    python3 code_ops.py <app>                     # the same at each measured release itself, then, between each two,
                                                  # how far the code agrees with the API descriptions on which
                                                  # operations are new (the dating lines, ../results.md)

Each app has one rule for how its code declares its outside interfaces (RULES): routes read from its route file, or
literal names (Android actions, endpoint paths) searched in its files. An operation name from the API description
(../inputs/<app>/releases/<tag>/api/operations.jsonl) maps to a key the rule can read (key()); a name the rule cannot
read has no key, and add_release.py counts it as in the code. The histories are clones made with
`git clone --filter=blob:none <repo> ~/work/<app>-history` (clone()); files are fetched as a tag needs them.
Standard library only.
"""
from __future__ import annotations

import functools
import re
import subprocess
import sys
from pathlib import Path

import stories as st

WORK = Path.home() / "work"
METHODS = "GET|POST|PUT|PATCH|DELETE"


def repo(app: str) -> Path:
    return WORK / f"{app}-history"


def clone(app: str) -> Path:
    path = repo(app)
    if not path.exists():
        light = [] if app in FULL else ["--filter=blob:none"]
        subprocess.run(["git", "clone", "-q", *light, "--no-checkout", st.APPS[app]["repo"], str(path)],
                       check=True, timeout=1800)
    return path


def git(app: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(clone(app)), *args], capture_output=True, text=True)


def show(app: str, tag: str, path: str) -> str:
    r = git(app, "show", f"{tag}:{path}")
    return r.stdout if r.returncode == 0 else ""


def params(path: str) -> str:
    """A route path with its parameters written as {} and no slash at either end."""
    return re.sub(r"\{[^}]*\}|<[^>]*>|:[A-Za-z_]\w*", "{}", path).strip("/")


def grouped_routes(text: str, group_open: re.Pattern, route: re.Pattern) -> set[str]:
    """Routes declared inside nested groups: a group adds its prefix to the routes in its braces."""
    out, stack, depth, pending = set(), [], 0, None
    token = re.compile(f"(?P<group>{group_open.pattern})|(?P<route>{route.pattern})|(?P<open>\\{{)|(?P<close>\\}})")
    for m in token.finditer(text):
        if m.group("group") is not None:
            g = group_open.match(m.group("group"))
            pending = g.group("prefix") if g and g.group("prefix") is not None else ""
            if pending == "" and "prefix" in text[m.end(): text.find("function", m.end())]:
                pm = re.search(r"'prefix'\s*=>\s*'([^']*)'", text[m.end(): text.find("function", m.end())])
                pending = pm.group(1) if pm else ""
        elif m.group("route") is not None:
            r = route.match(m.group("route"))
            parts = [p for _, p in stack] + [r.group("path")]
            out.add(f"{r.group('method').upper()} /{params('/'.join(p.strip('/') for p in parts if p.strip('/')))}")
        elif m.group("open"):
            depth += 1
            if pending is not None:
                stack.append((depth, pending))
                pending = None
        elif m.group("close"):
            if stack and stack[-1][0] == depth:
                stack.pop()
            depth -= 1
    return out


# ---------------------------------------------------------------- one rule per app

LARAVEL_GROUP = re.compile(r"Route::group\s*\((?P<prefix>)")
LARAVEL_ROUTE = re.compile(rf"Route::(?P<method>{METHODS.lower()})\s*\(\s*'(?P<path>[^']*)'")
SLIM_GROUP = re.compile(r"->group\s*\(\s*'(?P<prefix>[^']*)'")
SLIM_ROUTE = re.compile(rf"(?:\$this|\$group)->(?P<method>{METHODS.lower()})\s*\(\s*'(?P<path>[^']*)'")


@functools.cache
def firefly_keys(tag: str) -> frozenset[str]:
    routes = set()
    for r in grouped_routes(show("firefly", tag, "routes/api.php"), LARAVEL_GROUP, LARAVEL_ROUTE):
        method, path = r.split(" ", 1)
        path = path.strip("/")
        path = path if re.match(r"v\d", path) else f"v1/{path}"  # the routes file sits under api/v1 until it names it
        routes.add(f"{method} /{path}")
    out = git("firefly", "grep", "-h", "-E", r"signature|protected \$name", tag, "--", "app/Console/Commands").stdout
    return frozenset(routes | {f"artisan {c}" for c in re.findall(r"'(firefly(?:-iii)?:[a-z0-9:-]+)", out)})


def firefly_key(name: str) -> str | None:
    name = name.strip()
    if name.startswith("php artisan "):
        return f"artisan {name.split()[2]}"
    m = re.match(rf"({METHODS})\s+/(?:api/)?(\S+)", name)
    return f"{m.group(1)} /{params(m.group(2))}" if m else None


@functools.cache
def grocy_keys(tag: str) -> frozenset[str]:
    return frozenset(grouped_routes(show("grocy", tag, "routes.php"), SLIM_GROUP, SLIM_ROUTE))


def grocy_key(name: str) -> str | None:
    m = re.match(rf"({METHODS})\s+(/\S+)", name.strip())
    return f"{m.group(1)} /{params(m.group(2))}" if m else None


# ---------------------------------------------------------------- the rule for the other apps: the declaring file

HTTP = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
PARAM = r"(?::\w+|\{[^}/]*\}|<[^>/]*>|\[\w+\]|\(\?P<\w+>[^)]*\)|[#*])"  # a path parameter in any route syntax


def is_param(seg: str) -> bool:
    return re.fullmatch(PARAM, seg) is not None


def candidates(name: str) -> list[re.Pattern]:
    """Literals the code that declares an operation holds, longest first: every tail of a route path in the name as a
    whole string literal (its parameters in any syntax), then every identifier in the name as a whole word."""
    out: list[tuple[int, int, re.Pattern]] = []
    paths = [re.sub(r"^[a-z][\w+.-]*://", "", t) for t in re.findall(r"\S*/\S*", name)]
    for path in paths:
        segs = [s for s in path.strip("()").split("/") if s]
        if not segs or all(s in HTTP for s in segs):
            continue
        for i in range(len(segs)):
            tail = segs[i:]
            if all(is_param(s) for s in tail):
                continue
            body = "/".join(PARAM if is_param(s) else re.escape(s) for s in tail)
            out.append((len("/".join(tail)), 1, re.compile(rf"['\"`]\^?/?{body}/?\$?['\"`]")))
    rest = re.sub(r"\S*/\S*", " ", name)
    for word in re.findall(r"[A-Za-z_][\w.:-]*\w", rest):
        for w in {word, word.split(".")[-1]}:
            if w not in HTTP and len(w) > 1:
                out.append((len(w), 0, re.compile(rf"(?<![\w-]){re.escape(w)}(?![\w-])")))
    return [p for _, _, p in sorted(out, key=lambda x: (-x[0], -x[1]))]


@functools.cache
def described(app: str) -> dict[str, dict[str, tuple[str, ...]]]:
    """Each operation of the app's API descriptions, by its name as api_features.walk writes it (api_features.norm) ->
    {measured release describing it: the files its description says declare it}."""
    import json
    import api_features as af
    out: dict[str, dict[str, tuple[str, ...]]] = {}
    for v in st.versions(app):
        for line in (st.INPUTS / app / "releases" / v["tag"] / "api" / "operations.jsonl").read_text().splitlines():
            if line.strip():
                o = json.loads(line)
                files = tuple(p.strip() for p in str(o.get("code") or "").split(";") if p.strip())
                per = out.setdefault(af.norm(o["name"]), {})
                per[v["tag"]] = tuple(dict.fromkeys(per.get(v["tag"], ()) + files))
    return out


@functools.cache
def ctime(app: str, tag: str) -> int:
    return int(git(app, "log", "-1", "--format=%ct", tag).stdout.strip() or 0)


@functools.cache
def tree(app: str, tag: str) -> dict[str, tuple[str, ...]]:
    """The tag's files by file name."""
    out: dict[str, list[str]] = {}
    for p in git(app, "ls-tree", "-r", "--name-only", tag).stdout.splitlines():
        out.setdefault(p.rsplit("/", 1)[-1], []).append(p)
    return {k: tuple(v) for k, v in out.items()}


CODE_EXT = {"java", "kt", "kts", "js", "jsx", "mjs", "cjs", "ts", "tsx", "py", "php", "rb", "go", "rs", "swift", "dart"}


@functools.cache
def stems(app: str, tag: str) -> dict[str, tuple[str, ...]]:
    """The tag's code files by file name without its extension."""
    out: dict[str, list[str]] = {}
    for base, paths in tree(app, tag).items():
        stem, _, ext = base.rpartition(".")
        if stem and ext in CODE_EXT:
            out.setdefault(stem, []).extend(paths)
    return {k: tuple(v) for k, v in out.items()}


def files_at(app: str, tag: str, path: str) -> tuple[str, ...]:
    """The file at the tag: the same path; else the files with its name (a file that moved between releases); else,
    for a code file, the code files with its name and another extension (a file rewritten in another language, such
    as Java to Kotlin)."""
    base = path.rsplit("/", 1)[-1]
    same = tree(app, tag).get(base, ())
    if path in same:
        return (path,)
    if same:
        return same
    stem, _, ext = base.rpartition(".")
    return stems(app, tag).get(stem, ()) if stem and ext in CODE_EXT else ()


@functools.cache
def text(app: str, tag: str, path: str) -> str:
    return show(app, tag, path)


def calibration(app: str, name: str, tag: str) -> str | None:
    """The measured release whose description of the operation is read for the tag: the first one at or after the
    tag, or else the last one before it."""
    import api_features as af
    rel = described(app).get(af.norm(name))
    if not rel:
        return None
    t = ctime(app, tag)
    after = [r for r in rel if ctime(app, r) >= t]
    return min(after, key=lambda r: ctime(app, r)) if after else max(rel, key=lambda r: ctime(app, r))


@functools.cache
def file_key(app: str, name: str, rel: str) -> tuple[tuple[str, ...], re.Pattern | None] | None:
    """The files of the measured release `rel` that its description says declare the operation, and the longest
    literal of the operation's name they hold there; None when that release has none of those files."""
    import api_features as af
    files = described(app).get(af.norm(name), {}).get(rel)
    paths = tuple(dict.fromkeys(p for f in files or () for p in files_at(app, rel, f)))
    if not paths:
        return None
    texts = [text(app, rel, p) for p in paths]
    return paths, next((pat for pat in candidates(name) if any(pat.search(t) for t in texts)), None)


def file_present(app: str, tag: str, name: str, at: str | None = None) -> bool | None:
    """True when the tag has the operation's files and, if a literal was found, one of them holds it."""
    rel = at or calibration(app, name, tag)
    k = file_key(app, name, rel) if rel else None
    if k is None:
        return None
    paths, pat = k
    here = [p for f in paths for p in files_at(app, tag, f)]
    return bool(here) and (pat is None or any(pat.search(text(app, tag, p)) for p in here))


RULES = {
    "firefly": (firefly_key, lambda tag, keys: firefly_keys(tag) & keys),
    "grocy": (grocy_key, lambda tag, keys: grocy_keys(tag) & keys),
}
FILE_APPS = {"tasksorg", "zotero", "joplin", "listenbrainz", "wger", "immich"}  # the declaring-file rule
FULL = FILE_APPS  # read file by file: full clones, so no file is fetched on demand


def key(app: str, name: str) -> str | None:
    return RULES[app][0](name) if app in RULES else None


def present(app: str, tag: str, names: list[str], at: str | None = None) -> dict[str, bool | None]:
    """For each operation name: True if the tag's code has it, False if not, None if the rule cannot read the name.
    For the declaring-file rule, `at` names the measured release whose description is read (default: calibration())."""
    if app in FILE_APPS:
        return {n: file_present(app, tag, n, at) for n in names}
    keys = {n: key(app, n) for n in names}
    found = RULES[app][1](tag, frozenset(k for k in keys.values() if k)) if app in RULES else frozenset()
    return {n: (None if k is None else k in found) for n, k in keys.items()}


def tags_between(app: str, a: str, b: str) -> list[tuple[str, int]]:
    """The app's release tags strictly between two measured releases, oldest first, with their commit time."""
    spec = st.APPS[app]
    lo, hi = (int(git(app, "log", "-1", "--format=%ct", t).stdout.strip()) for t in (a, b))
    out = []
    for t in git(app, "tag").stdout.split():
        if not re.fullmatch(spec["tag_pattern"], t):
            continue
        if not spec.get("keep_pre") and re.search(r"alpha|beta|rc|pre|dev|nightly|snapshot|test", t, re.I):
            continue
        ct = int(git(app, "log", "-1", "--format=%ct", t).stdout.strip() or 0)
        if lo < ct < hi:
            out.append((t, ct))
    return sorted(out, key=lambda x: x[1])


def main() -> None:
    import json
    app, tags = sys.argv[1], sys.argv[2:]
    st.set_app(app)  # walk() below reads this app's saved answers; without it the prompts carry another app's words
    for v in st.versions(app):
        names = [json.loads(l)["name"] for l in
                 (st.INPUTS / app / "releases" / v["tag"] / "api" / "operations.jsonl").read_text().splitlines() if l.strip()]
        for t in tags or [v["tag"]]:
            p = present(app, t, names)
            known = [x for x in p.values() if x is not None]
            print(f"{app} operations of {v['tag']}: at {t} {sum(known)} of {len(known)} readable ({len(names)} in all)")
    if tags:
        return
    # Dating: the latest API's operations as named at a measured release b, read at the measured release a before it,
    # against whether the API descriptions link them to an operation of a (api_features.walk).
    import api_features as af
    order, *_, names_at = af.walk(app, quiet=True)
    for a, b in zip(order, order[1:]):
        rows = [(nb, names_at[a].get(k) is not None) for k, nb in names_at[b].items() if nb]
        p = present(app, a, sorted({n for n, _ in rows}), at=b if app in FILE_APPS else None)
        for had, label in ((True, "linked to one of"), (False, "new since")):
            got = [p[n] for n, h in rows if h == had]
            print(f"  dating {b} ops {label} {a} ({len(got)}): in {a}'s code {sum(1 for x in got if x)}, "
                  f"not {sum(1 for x in got if x is False)}, unread {sum(1 for x in got if x is None)}")


if __name__ == "__main__":
    main()
