"""Firefly III's API writes, for step 4's cases (../../case_writer.py): every POST, PUT, PATCH and DELETE route of
api/v1, each with what a case writer needs to call it: the controller method and the form request that checks the
body, from the release's code in WORK/app (app.json's work). The routes come from the app's own router, read in its
container (pg_env.py up first): `php artisan route:list` would build every controller, and the exchange-rate one
refuses while exchange rates are off. It is a run of step 4 (../../runs.py) that writes <version>.operations.json:

    [{"id": "tags.store", "op": "POST /api/v1/tags", "action": "FireflyIII\\\\...\\\\StoreController@store",
      "parameters": ["tag"], "controller": "<the method>", "request": "<the form request class>" | null}, ...]

    python3 -I api_operations.py      (on casablanca)

`id` is the route's name (the app names every API route), `op` is the method and path as the twin run's adapter
calls it, with the route's parameters in braces as the app writes them ({tag}), and the sources are the PHP as it is,
the license header left out.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for p in (str(HERE), str(HERE.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)
import pg_env  # noqa: E402
from port import Config  # noqa: E402

WRITES = {"POST", "PUT", "PATCH", "DELETE"}

ROUTES_PHP = r"""<?php
require "/var/www/html/vendor/autoload.php";
$app = require_once "/var/www/html/bootstrap/app.php";
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
$out = [];
foreach (app("router")->getRoutes() as $r) {
    if (strpos($r->uri(), "api/v1/") !== 0) continue;
    $out[] = ["methods" => $r->methods(), "uri" => $r->uri(), "action" => $r->getActionName(),
              "name" => $r->getName(), "parameters" => $r->parameterNames()];
}
echo json_encode($out);
"""


def routes() -> list[dict[str, Any]]:
    """The api/v1 routes as the app's router has them (read-only: it lists, builds no controller)."""
    out = json.loads(pg_env.ssh(["docker", "exec", "-i", "ffpg-app", "php"], stdin=ROUTES_PHP))
    return [r for r in out if WRITES & set(r["methods"])]


def class_file(app: Path, fqcn: str) -> Path:
    return app / "app" / (fqcn.removeprefix("FireflyIII\\").replace("\\", "/") + ".php")


def strip_header(text: str) -> str:
    """The file without its license comment (the first /* ... */ before the namespace)."""
    return re.sub(r"\A<\?php\s*/\*.*?\*/\s*", "<?php\n", text, count=1, flags=re.DOTALL)


def method_source(text: str, name: str) -> str | None:
    """A PHP method's text with its doc comment, by matching braces from its signature (strings and comments that
    hold braces are skipped)."""
    m = re.search(rf"(?:/\*\*(?:(?!\*/).)*\*/\s*)?(?:(?:public|protected|private|static|final)\s+)*function\s+"
                  rf"{re.escape(name)}\s*\(", text, re.DOTALL)
    if not m:
        return None
    i = text.find("{", text.find(")", m.end()))
    depth, j, n = 0, i, len(text)
    while j < n:
        ch = text[j]
        if ch in "'\"":
            k = j + 1
            while k < n and text[k] != ch:
                k += 2 if text[k] == "\\" else 1
            j = k + 1
            continue
        if text.startswith("//", j) or text.startswith("#", j):
            j = text.find("\n", j) + 1 or n
            continue
        if text.startswith("/*", j):
            j = text.find("*/", j) + 2 or n
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[m.start():j + 1]
        j += 1
    return None


def request_class(controller: str, method: str) -> str | None:
    """The form request the method takes (a parameter whose class ends in Request), as the file's `use` names it."""
    sig = re.search(r"function\s+\w+\s*\(([^)]*)\)", method)
    for param in (sig.group(1).split(",") if sig else []):
        typ = param.strip().split(" ")[0] if param.strip() else ""
        if not typ.endswith("Request") or typ in ("Request",):
            continue
        used = re.search(rf"^use\s+(FireflyIII\\[\w\\]+\\{re.escape(typ)});", controller, re.MULTILINE)
        if used:
            return used.group(1)
        namespace = re.search(r"^namespace\s+([\w\\]+);", controller, re.MULTILINE)
        if namespace:
            return f"{namespace.group(1)}\\{typ}"
    return None


def operations(app: Path) -> list[dict[str, Any]]:
    out = []
    for r in sorted(routes(), key=lambda r: (r["uri"], sorted(r["methods"]))):
        method = sorted(WRITES & set(r["methods"]))[0]
        cls, _, name = r["action"].partition("@")
        path = class_file(app, cls)
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        source = method_source(text, name) if text else None
        req = request_class(text, source) if source else None
        req_path = class_file(app, req) if req else None
        out.append({"id": r["name"] or f"{cls.rsplit(chr(92), 1)[-1]}@{name}", "op": f"{method} /{r['uri']}",
                    "action": r["action"], "parameters": r["parameters"],
                    "controller": source, "request": strip_header(req_path.read_text(encoding="utf-8"))
                    if req_path and req_path.exists() else None})
    return out


def main() -> int:
    cfg = Config.load(HERE / "app.json")
    with cfg.open_run("step4", "operations") as run:
        ops = operations(cfg.app)
        target = run.file(f"{cfg.version}.operations.json")
        target.write_text(json.dumps(ops, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        missing = [o["id"] for o in ops if o["controller"] is None]
        print(f"{len(ops)} write operations -> {target}; with a form request: "
              f"{sum(1 for o in ops if o['request'])}; controller source not found: {missing or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
