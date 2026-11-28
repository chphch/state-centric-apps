"""Immich's API, for step 4's cases (../../case_writer.py) and for the API agent of the first experiment: every operation
the release opens to other programs, read from the release's own code at its commit (the app-builder clone, app.json's
source): the NestJS controllers that declare each route, the DTO classes that check a call's body and query, and the
service methods the controller calls. It is a run of step 4 (../../runs.py) that writes two files:

    <version>.operations.json   the writes; case_writer.py writes one case for each
    <version>.reads.json        the reads

    [{"id": "album.createAlbum", "op": "POST /api/album", "parameters": [], "auth": "user",
      "view": "AlbumController.createAlbum", "action": "createAlbum",
      "fields": [{"name": "albumName", "in": "body", "type": "string", "required": true}, ...],
      "code": [{"label": "...", "lang": "typescript", "text": "<the source>"}, ...]}, ...]

    python3 -I api_operations.py 1.105.1 | 1.6.0_10-dev      (on casablanca, where the clone is)

What a route is. A controller's @Controller(...) gives the route's first part (Route.ASSET and Route.USER resolved
from the release's enum), each method's @Get/@Post/@Put/@Patch/@Delete the rest; v1.105.1 serves them under /api,
v1.6.0_10-dev at the root. `auth` is what the method's @Authenticated decorator lets call it: "admin", "user"
(any logged-in user), "user or shared link" (also a shared link's key), or "public" (no decorator: sign-up, login,
the server's info); v1.6.0_10-dev's controllers guard a whole class with JwtAuthGuard instead.

What is a write. A route whose method is POST, PUT, PATCH or DELETE, except the POST routes in READ_POSTS: each of
those is named here with why it changes nothing the app stores, and is checked against its service method's source
(it must not call a repository's create, save, update, upsert, delete, remove or restore, nor queue a job). A route
that only queues a job for the app's background workers (an asset's jobs, a library scan) is a write: it changes the
app's state, though not its tables until a worker runs.

Fields. For v1.105.1 they are the release's own OpenAPI spec (open-api/immich-openapi-specs.json at the tag, which the
release generates from these controllers and DTOs): each body's, query's and path's properties with their type,
format, enum, whether required and whether nullable. Every route is checked against the spec, and a route the spec
leaves out (an @ApiExcludeEndpoint) is reported and kept. v1.6.0_10-dev has no spec: its fields are read from the DTO
classes' properties (optional when the property is `?` or @IsOptional).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for p in (str(HERE), str(HERE.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)
import immich_env  # noqa: E402
from port import Config  # noqa: E402

WRITES = {"POST", "PUT", "PATCH", "DELETE"}
VERBS = {"Get": "GET", "Post": "POST", "Put": "PUT", "Patch": "PATCH", "Delete": "DELETE"}

# POST routes that change nothing the app stores, by (controller file stem, method name), with why
READ_POSTS = {
    "1.105.1": {
        ("asset-v1", "checkExistingAssets"): "answers which of the given device asset ids the user already has",
        ("asset-v1", "checkBulkUpload"): "answers which of the given checksums the user already has",
        ("auth", "validateAccessToken"): "answers whether the caller's token is valid",
        ("download", "getDownloadInfo"): "answers how the assets would be split into archives",
        ("download", "downloadArchive"): "answers a zip of the assets' files",
        ("download", "downloadFile"): "answers one asset's original file",
        ("file-report", "getFileChecksums"): "answers the checksums of the given files (admin)",
        ("library", "validate"): "answers whether a library's import paths and exclusion patterns are valid",
        ("oauth", "startOAuth"): "answers the OAuth provider's authorization URL",
        ("search", "searchMetadata"): "answers the assets matching the given metadata",
        ("search", "searchSmart"): "answers the assets matching a text by their CLIP embeddings",
        ("sync", "getFullSyncForUser"): "answers the user's assets for a client's full sync",
        ("sync", "getDeltaSync"): "answers what changed since a time, for a client's sync",
    },
    "1.6.0_10-dev": {
        ("auth", "login"): "signs a JWT for the user; this release keeps no session row",
        ("auth", "validateToken"): "answers whether the caller's token is valid",
        ("asset", "searchAsset"): "answers the user's assets matching a search term",
    },
}
WRITE_CALL = re.compile(r"\.(create|save|update|upsert|delete|remove|restore|softDelete|insert|queue|queueAll)\(")


# ── reading the release's code ─────────────────────────────────────────────────────────────────────────────────
class Tree:
    """The release's files, read with git from the clone at the release's commit (on casablanca)."""

    def __init__(self, cfg: Config):
        if not immich_env.ON_HOST:
            raise SystemExit("api_operations.py reads the clone on casablanca: run it there (casablanca.py sh)")
        self.git = ["git", "-C", str(cfg.source)]
        self.commit = cfg.commit
        self.files = self.run("ls-tree", "-r", "--name-only", self.commit).split()
        self.cache: dict[str, str] = {}

    def run(self, *args: str) -> str:
        return subprocess.run([*self.git, *args], capture_output=True, text=True, check=True).stdout

    def read(self, path: str) -> str:
        if path not in self.cache:
            self.cache[path] = self.run("show", f"{self.commit}:{path}")
        return self.cache[path]

    def ts(self, under: str) -> list[str]:
        return [f for f in self.files if f.startswith(under) and f.endswith(".ts") and not f.endswith(".spec.ts")]

    def class_source(self, name: str, under: str = "server/src/") -> tuple[str, str] | None:
        """(file, source) of `export class <name>` under `under`."""
        pattern = re.compile(rf"^export (?:abstract )?class {re.escape(name)}\b", re.M)
        for f in self.ts(under):
            text = self.read(f)
            m = pattern.search(text)
            if m:
                return f, braced(text, m.start())
        return None


def braced(text: str, start: int) -> str:
    """text from `start` through the brace that closes the first `{` at or after it (strings and comments skipped)."""
    i, depth, opened = start, 0, False
    quote: str | None = None
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in "'\"`":
            quote = c
        elif text.startswith("//", i):
            i = text.find("\n", i)
            if i < 0:
                break
            continue
        elif text.startswith("/*", i):
            i = text.find("*/", i) + 2
            continue
        elif c == "{":
            depth, opened = depth + 1, True
        elif c == "}":
            depth -= 1
            if opened and depth == 0:
                return text[start:i + 1]
        i += 1
    return text[start:]


def closing_paren(text: str, open_at: int) -> int:
    """The index of the parenthesis that closes the one at `open_at` (strings skipped)."""
    depth, quote, i = 0, None, open_at
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in "'\"`":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(text) - 1


def method_text(text: str, line_start: int, name_end: int) -> str:
    """A method from its first line through its body's closing brace. The body opens with the first `{` after the
    parameter list closes that ends its line or closes at once (a constructor's `{}`): a parameter may destructure
    (`@Param() { id }: UUIDParamDto`) and a return type may hold a type literal, and in this code's formatting
    neither ends a line with `{`."""
    close = closing_paren(text, text.index("(", name_end - 1))
    body = re.compile(r"\{[ \t]*(?:\}|\n)").search(text, close)
    if body is None:
        return text[line_start:text.find("\n", close) + 1 or len(text)]
    return text[line_start:body.start()] + braced(text, body.start())


def class_body_members(source: str) -> list[tuple[list[str], str, str]]:
    """A class's members as (decorators, name, source with its decorators), in order: a decorator is an `@` line at
    the class's indentation, spanning lines until its parentheses close; a member is the next line that starts a
    method (`name(` or `async name(`)."""
    lines = source.splitlines()
    joined = "\n".join(lines)
    out, decorators, start = [], [], None
    i = 1  # after the class line
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if re.match(r"^ {2}@\w", line):
            if start is None:
                start = i
            text, depth = stripped, stripped.count("(") - stripped.count(")")
            while depth > 0 and i + 1 < len(lines):
                i += 1
                text += " " + lines[i].strip()
                depth += lines[i].count("(") - lines[i].count(")")
            decorators.append(text)
            i += 1
            continue
        m = re.match(r"^ {2}(?:public |private |protected )?(?:static )?(?:async )?(\w+)\s*\(", line)
        if m and not stripped.startswith("//"):
            begin = start if start is not None else i
            offset = sum(len(x) + 1 for x in lines[:i])
            body = method_text(joined, offset, offset + m.end())
            n_lines = body.count("\n")
            text = "\n".join(lines[begin:i]) + ("\n" if begin < i else "") + body
            out.append((decorators, m.group(1), text))
            i += n_lines + 1
            decorators, start = [], None
            continue
        if stripped and not stripped.startswith("//") and not stripped.startswith("*") and not stripped.startswith("/*"):
            decorators, start = [], None
        i += 1
    return out


def member_source(class_text: str, name: str) -> str | None:
    for _, member, text in class_body_members(class_text):
        if member == name:
            return text
    return None


def route_enum(tree: Tree) -> dict[str, str]:
    for f in tree.ts("server/src/"):
        text = tree.read(f)
        m = re.search(r"export enum Route \{([^}]*)\}", text)
        if m:
            return dict(re.findall(r"(\w+)\s*=\s*'([^']*)'", m.group(1)))
    return {}


def path_of(*parts: str) -> str:
    joined = "/".join(p.strip("/") for p in parts if p and p.strip("/"))
    return "/" + re.sub(r":(\w+)", r"{\1}", joined)


def auth_of(decorators: list[str], guarded_class: bool) -> str:
    for d in decorators:
        if d.startswith("@Authenticated("):
            if "admin: true" in d:
                return "admin"
            if "sharedLink: true" in d:
                return "user or shared link"
            return "user"
        if d.startswith("@UseGuards(JwtAuthGuard"):  # v1.6.0_10-dev guards a method this way too
            return "user"
    return "user" if guarded_class else "public"


# ── the routes ──────────────────────────────────────────────────────────────────────────────────────────────────
def routes(tree: Tree, tag: str) -> list[dict[str, Any]]:
    under = "server/src/controllers/" if tag == "1.105.1" else "server/src/api-v1/"
    enum = route_enum(tree)
    found = []
    for f in sorted(x for x in tree.ts(under) if x.endswith(".controller.ts")):
        text = tree.read(f)
        stem = Path(f).name.removesuffix(".controller.ts")
        cm = re.search(r"@Controller\(([^)]*)\)\s*(?:@\w+\([^)]*\)\s*)*export class (\w+)", text)
        if not cm:
            raise SystemExit(f"api_operations.py: {f} declares no controller class")
        arg = cm.group(1).strip()
        base = enum.get(arg.split(".", 1)[1], "") if arg.startswith("Route.") else arg.strip("'\"")
        guarded = bool(re.search(r"@UseGuards\(JwtAuthGuard\)\s*(?:@\w+\([^)]*\)\s*)*export class", text))
        cls_text = braced(text, text.index(f"export class {cm.group(2)}"))
        services = dict(re.findall(r"(?:private|public|readonly)\s+(?:readonly\s+)?(\w+)\s*:\s*(\w+)",
                                   cls_text.split("constructor(", 1)[1].split(")", 1)[0])) if "constructor(" in cls_text else {}
        for decorators, name, source in class_body_members(cls_text):
            verbs = [(VERBS[m.group(1)], m.group(2)) for d in decorators
                     for m in [re.match(r"@(Get|Post|Put|Patch|Delete)\((?:'([^']*)'|\"([^\"]*)\")?\)", d)] if m]
            if not verbs:
                continue
            for verb, sub in verbs:
                found.append({"file": f, "stem": stem, "controller": cm.group(2), "method": name, "verb": verb,
                              "path": path_of("api" if tag == "1.105.1" else "", base, sub or ""),
                              "auth": auth_of(decorators, guarded), "source": source, "services": services,
                              "excluded": any(d.startswith("@ApiExcludeEndpoint") for d in decorators)})
    return found


def dto_names(source: str, name: str) -> list[tuple[str, str]]:
    """(where, class) of each DTO the method takes: @Body(), @Query(), @Param() with a class type."""
    m = re.search(rf"^ {{2}}(?:public |private |protected )?(?:async )?{re.escape(name)}\s*\(", source, re.M)
    open_at = source.index("(", m.end() - 1) if m else source.index("(")
    signature = source[open_at:closing_paren(source, open_at) + 1]
    out = []
    for where, cls in re.findall(r"@(Body|Query|Param)\([^)]*\)\s*(?:\{[^}]*\}|\w+)\s*:\s*(\w+)", signature):
        if cls[0].isupper() and cls not in ("string", "Promise"):
            out.append((where.lower(), cls))
    return out


def service_calls(source: str, services: dict[str, str]) -> list[tuple[str, str]]:
    """Each (service class, method) the controller method calls, once, in the order of first call."""
    found = [(services[field], method) for field, method in re.findall(r"this\.(\w+)\.(\w+)\(", source)
             if field in services]
    return list(dict.fromkeys(found))


def spec_fields(spec: dict[str, Any], op: dict[str, Any]) -> list[dict[str, Any]]:
    """A spec operation's parameters and body properties, with the schemas' $refs to enums resolved."""
    schemas = spec.get("components", {}).get("schemas", {})

    def shape(s: dict[str, Any]) -> dict[str, Any]:
        if "$ref" in s:
            target = schemas.get(s["$ref"].rsplit("/", 1)[1], {})
            if "enum" in target:
                return {"type": target.get("type", "string"), "enum": target["enum"]}
            return {"type": "object " + s["$ref"].rsplit("/", 1)[1]}
        if "allOf" in s and len(s["allOf"]) == 1:
            return shape(s["allOf"][0])
        d = {k: s[k] for k in ("type", "format", "enum", "nullable", "description", "minimum", "maximum") if k in s}
        if s.get("type") == "array" and "items" in s:
            d["items"] = shape(s["items"])
        return d

    out = []
    for p in op.get("parameters", []):
        out.append({"name": p["name"], "in": p["in"], "required": bool(p.get("required")), **shape(p.get("schema", {}))})
    body = op.get("requestBody", {}).get("content", {})
    for media, content in body.items():
        schema = content.get("schema", {})
        if "$ref" in schema:
            schema = schemas.get(schema["$ref"].rsplit("/", 1)[1], {})
        required = set(schema.get("required", []))
        where = "form" if media.startswith("multipart/") else "body"
        for name, prop in schema.get("properties", {}).items():
            out.append({"name": name, "in": where, "required": name in required, **shape(prop)})
    return out


def dto_fields(tree: Tree, where: str, cls: str, depth: int = 0) -> list[dict[str, Any]]:
    """v1.6.0_10-dev's fields from a DTO class's properties (it has no spec), its parent's included: a class that
    `extends PartialType(X)` takes X's properties, each optional."""
    found = tree.class_source(cls)
    if found is None:
        return [{"name": f"({cls})", "in": where, "type": "a class this release's code does not define here"}]
    head = found[1].split("{", 1)[0]
    out: list[dict[str, Any]] = []
    parent = re.search(r"extends\s+(PartialType\()?\s*(\w+)", head)
    if parent and depth < 3:
        out = dto_fields(tree, where, parent.group(2), depth + 1)
        if parent.group(1):
            out = [dict(f, required=False) for f in out]
    body = found[1][len(head):]
    for decos, name, optional, typ in re.findall(r"((?:\s*@\w+\([^)]*\))*)\s*(\w+)(\??)\s*:\s*([^;]+);", body):
        out = [f for f in out if f["name"] != name]
        out.append({"name": name, "in": where, "type": typ.strip(),
                    "required": not optional and "IsOptional" not in decos})
    return out


def fields_text(fields: list[dict[str, Any]]) -> str:
    rows = []
    for f in fields:
        bits = [f"in the {f['in']}", str(f.get("type", "?"))]
        for k in ("format", "description"):
            if f.get(k):
                bits.append(str(f[k]))
        if f.get("items"):
            bits.append(f"items {json.dumps(f['items'])}")
        if f.get("enum"):
            bits.append("one of " + ", ".join(str(x) for x in f["enum"]))
        if f.get("required"):
            bits.append("required")
        if f.get("nullable"):
            bits.append("may be null")
        rows.append(f"{f['name']}: " + "; ".join(bits))
    return "\n".join(rows)


def operations(tree: Tree, tag: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    found = routes(tree, tag)
    notes: list[str] = []
    spec = json.loads(tree.read("open-api/immich-openapi-specs.json")) if tag == "1.105.1" else None
    if spec is not None:
        in_spec = {(m.upper(), "/api" + p) for p, ops in spec["paths"].items() for m in ops
                   if m in ("get", "post", "put", "patch", "delete")}
        in_code = {(r["verb"], r["path"]) for r in found}
        for verb, path in sorted(in_code - in_spec):
            notes.append(f"in the controllers but not the spec: {verb} {path}")
        for verb, path in sorted(in_spec - in_code):
            raise SystemExit(f"api_operations.py: the spec has {verb} {path}, which no controller declares")
    reads_named = READ_POSTS[tag]
    unused = set(reads_named) - {(r["stem"], r["method"]) for r in found if r["verb"] == "POST"}
    if unused:
        raise SystemExit(f"api_operations.py: READ_POSTS names routes the code does not have: {sorted(unused)}")
    writes, reads = [], []
    ids: set[str] = set()
    for r in found:
        oid = f"{r['stem']}.{r['method']}"
        if oid in ids:
            oid = f"{oid}.{r['verb'].lower()}"
        ids.add(oid)
        code = [{"label": f"The controller method that answers it ({r['controller']}, NestJS; its decorators say who may "
                          f"call it: {r['auth']})", "lang": "typescript", "text": r["source"]}]
        fields: list[dict[str, Any]] = []
        for where, cls in dto_names(r["source"], r["method"]):
            got = tree.class_source(cls)
            if got is not None:
                code.append({"label": f"The class that checks its {where} ({cls}, {got[0]})", "lang": "typescript",
                             "text": got[1]})
            if spec is None:
                fields += dto_fields(tree, where, cls)
        service_text = []
        for cls, method in service_calls(r["source"], r["services"]):
            got = tree.class_source(cls)
            body = member_source(got[1], method) if got else None
            if body:
                code.append({"label": f"The service method it calls ({cls}.{method}, {got[0]})", "lang": "typescript",
                             "text": body})
                service_text.append(body)
        if spec is not None:
            op = spec["paths"].get(r["path"].removeprefix("/api"), {}).get(r["verb"].lower())
            if op is not None:
                fields = spec_fields(spec, op)
        if fields:
            code.append({"label": "Its fields" + (", as the release's OpenAPI spec gives them" if spec else
                                                  ", read from its classes' properties"),
                         "lang": "text", "text": fields_text(fields)})
        entry = {"id": oid, "op": f"{r['verb']} {r['path']}",
                 "parameters": re.findall(r"\{(\w+)\}", r["path"]), "auth": r["auth"],
                 "view": f"{r['controller']}.{r['method']}", "action": r["method"], "fields": fields, "code": code}
        if r["excluded"]:
            entry["excluded_from_spec"] = True
        why = reads_named.get((r["stem"], r["method"])) if r["verb"] == "POST" else None
        if why:
            hits = sorted({m.group(1) for t in service_text for m in WRITE_CALL.finditer(t)})
            if hits:
                raise SystemExit(f"api_operations.py: {oid} is named a read ({why}) but its service calls {hits}")
            entry["read_because"] = why
            reads.append(entry)
        elif r["verb"] in WRITES:
            writes.append(entry)
        else:
            reads.append(entry)
    return writes, reads, notes


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3) or argv[1] not in immich_env.RELEASES or argv[2:] not in ([], ["--dry-run"]):
        print(__doc__)
        return 2
    tag = argv[1]
    cfg = Config.load(HERE / tag / "app.json")
    writes, reads, notes = operations(Tree(cfg), tag)
    if argv[2:] == ["--dry-run"]:  # what would be written, with no run folder
        print(f"immich {tag}: {len(writes)} write operations, {len(reads)} reads (dry run)")
        for note in notes:
            print(f"  note: {note}")
        for o in writes + reads:
            kinds = [c["label"].split(" (")[0] for c in o["code"]]
            print(f"  {'write' if o in writes else 'read '} {o['id']}: {o['op']} ({o['auth']}) "
                  f"fields {len(o['fields'])}; code: {', '.join(kinds)}")
        return 0
    with cfg.open_run("step4", "operations") as run:
        for name, items in ((f"{cfg.version}.operations.json", writes), (f"{cfg.version}.reads.json", reads)):
            run.file(name).write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"immich {tag}: {len(writes)} write operations, {len(reads)} reads -> {run.folder}")
        for note in notes:
            print(f"  note: {note}")
        for o in writes:
            print(f"  write {o['id']}: {o['op']} ({o['auth']})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
