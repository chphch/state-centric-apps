"""Offline tests of the API agent's second route into Joplin, the terminal app's command line (../../README.md §조건 1):
the function rows scripts/joplin_functions.py writes, the functions api_functions.py makes from them (the REST functions
are exactly the ones the description alone gives; the other apps' functions are untouched), the pool's command list, and
the forwarder's command-line route (apps/joplin/images/proxy.js) run against a stand-in for the release's main.js (node
is needed; the tests skip without it). The real commands, containers and both releases are the casablanca smoke's
(pool_joplin_smoke.py, joplin_cli_smoke.py).

    python3 -I -m unittest discover -s experiments/story_success/harness/tests -v
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent
EXP = HARNESS.parent
REPO = EXP.parents[1]
sys.path[:0] = [str(HARNESS), str(EXP / "scripts"), str(REPO / "experiments" / "shared" / "eval")]
import api_functions  # noqa: E402
import joplin_functions  # noqa: E402
import pools  # noqa: E402

SOURCE = REPO / "experiments" / "story_support" / "inputs" / "joplin" / "releases" / "v1.4.10" / "api" / "operations.jsonl"
ROWS = EXP / "inputs" / "joplin" / "api_operations.v1.4.10.jsonl"
PROXY = REPO / "experiments" / "shared" / "app_builder" / "apps" / "joplin" / "images" / "proxy.js"
# what `api_operations.py v1.4.10` found runnable headless, as its output lists them (the casablanca run, 2026-11-30)
RUNNABLE = ["apidoc", "attach", "cat", "config", "cp", "done", "dump", "e2ee", "export", "export-sync-status", "geoloc",
            "help", "import", "ls", "mkbook", "mknote", "mktodo", "mv", "ren", "rmbook", "rmnote", "server", "set",
            "status", "tag", "todo", "undone", "use", "version"]


def load(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


class Rows(unittest.TestCase):
    def test_the_file_is_the_description_with_the_command_rows_made_into_functions(self):
        src, got = load(SOURCE), load(ROWS)
        self.assertEqual(len(src), len(got))
        made = 0
        for a, b in zip(src, got):
            if "function" in b:
                made += 1
                self.assertEqual({k: v for k, v in b.items() if k not in ("name", "command", "function")},
                                 {k: v for k, v in a.items() if k != "name"}, a["id"])
                self.assertEqual(b["name"], a["how"], "the name is the usage line")
                self.assertEqual(b["command"], a["name"])
            else:
                self.assertEqual(a, b, "a row that is not a command function is the source's, field for field")
        self.assertEqual(made, len(RUNNABLE))

    def test_the_regenerated_rows_are_the_file(self):
        src = load(SOURCE)
        self.assertEqual(joplin_functions.with_functions(src, RUNNABLE), load(ROWS))

    def test_a_command_the_description_does_not_name_stops_the_generator(self):
        with self.assertRaises(SystemExit):
            joplin_functions.with_functions(load(SOURCE), ["nope"])

    def test_the_first_row_of_a_command_is_its_function_the_second_pass_stays_a_plain_row(self):
        got = load(ROWS)
        mknote = [r for r in got if r.get("command") == "mknote" or (r["name"] == "mknote" and "function" not in r)]
        self.assertEqual([("O0064" in r["id"], "function" in r) for r in mknote], [(True, True), (False, False)])


class Functions(unittest.TestCase):
    def test_the_rest_functions_are_the_ones_the_description_alone_gives(self):
        before = api_functions.functions(load(SOURCE))
        after = api_functions.functions(load(ROWS))
        rest = [f for f in after["functions"] if not f["path"].startswith(joplin_functions.CLI_PATH)]
        self.assertEqual(rest, before["functions"])
        self.assertEqual(len(rest), 39)
        self.assertEqual(json.dumps(rest, sort_keys=True), json.dumps(before["functions"], sort_keys=True))

    def test_one_function_for_each_runnable_command_with_the_judged_text(self):
        after = api_functions.functions(load(ROWS))
        cli = {f["name"]: f for f in after["functions"] if f["path"].startswith(joplin_functions.CLI_PATH)}
        self.assertEqual(len(cli), len(RUNNABLE))
        names = [f["name"] for f in after["functions"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(sorted(f["path"] for f in cli.values()), sorted("/__cli/" + c for c in RUNNABLE))
        self.assertEqual(cli["cli_export_sync_status"]["path"], "/__cli/export-sync-status")
        for f in cli.values():
            self.assertEqual(f["method"], "POST")
            self.assertEqual(f["path_params"], [])
            self.assertEqual([p["name"] for p in f["parameters"]], ["args", "options", "stdin"])
            lines = f["description"].split("\n")
            self.assertTrue(lines[0].startswith("joplin "), lines[0])
            self.assertTrue(lines[1].startswith("Arguments: ") and lines[2].startswith("Returns: "), lines)
            self.assertNotIn("reaches", f["description"])
            self.assertNotIn("packages/app-cli", f["description"], "no code or file of the release")
        ls = cli["cli_ls"]["description"]
        self.assertIn("note-pattern: title pattern in the current notebook", ls)
        left = api_functions.functions(load(SOURCE))["left_out"]
        self.assertEqual(sum(after["left_out"].values()), sum(left.values()) - len(RUNNABLE))

    def test_what_stays_out_is_what_does_not_run_headless(self):
        after = api_functions.functions(load(ROWS))
        paths = {f["path"] for f in after["functions"]}
        for command in ("edit", "sync", "exit", "search"):
            self.assertNotIn("/__cli/" + command, paths)

    def test_the_pool_runs_exactly_the_commands_of_the_functions(self):
        self.assertEqual(pools.JoplinPool.bridge_commands(), sorted(RUNNABLE))
        funcs = api_functions.functions(load(pools.JoplinPool.OPERATIONS))["functions"]
        self.assertEqual(sorted(f["path"][len("/__cli/"):] for f in funcs if f["path"].startswith("/__cli/")),
                         pools.JoplinPool.bridge_commands())


FAKE_MAIN = r"""
const a = process.argv.slice(2);
const read = () => new Promise(r => { let s = ''; process.stdin.on('data', d => s += d); process.stdin.on('end', () => r(s)); });
(async () => {
  const stdin = await read();
  const cmd = a[2];
  if (cmd === 'fail') { console.error('Error: refused'); process.exit(3); }
  if (cmd === 'sleep') { setTimeout(() => {}, 60000); return; }
  if (cmd === 'big') { process.stdout.write('x'.repeat(5000)); return; }
  console.log(JSON.stringify({ argv: a, stdin, env: process.env.FAKETIME || null }));
  console.error('note on stderr');
})();
"""


@unittest.skipUnless(shutil.which("node"), "node is needed to run proxy.js")
class Bridge(unittest.TestCase):
    """proxy.js with a stand-in main.js: the route's rules, not Joplin's commands."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="jpbridge-")
        main = Path(cls.tmp) / "main.js"
        main.write_text(FAKE_MAIN)
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        cls.port = s.getsockname()[1]
        s.close()
        env = {**os.environ, "LISTEN_PORT": str(cls.port), "NO_SERVER": "1", "MAIN": str(main),
               "CLI_COMMANDS": "ls,mknote,fail,sleep,big", "BRIDGE_TOKEN": "tok", "CLI_TIMEOUT_MS": "1500",
               "CLI_MAX_OUTPUT": "1000", "FAKETIME": "frozen"}
        cls.proc = subprocess.Popen(["node", str(PROXY)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", cls.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        cls.proc.stderr.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def post(self, path: str, body=None, token: str | None = "tok", method: str = "POST", raw: bytes | None = None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Token {token}"
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read() or b"null")

    def test_the_command_runs_with_options_then_args_after_the_profile_and_the_command(self):
        status, out = self.post("/__cli/mknote", {"args": ["A note", 7], "options": ["-n", "5"], "stdin": "y\n"})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["exit_status"], 0)
        seen = json.loads(out["stdout"])
        self.assertEqual(seen["argv"], ["--profile", "/profile", "mknote", "-n", "5", "A note", "7"])
        self.assertEqual(seen["stdin"], "y\n")
        self.assertEqual(seen["env"], "frozen", "the command runs under the container's environment (the clock)")
        self.assertEqual(out["stderr"].strip(), "note on stderr")

    def test_a_flag_in_the_arguments_is_still_after_the_command(self):
        status, out = self.post("/__cli/ls", {"args": ["--profile", "/etc"]})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(out["stdout"])["argv"], ["--profile", "/profile", "ls", "--profile", "/etc"])

    def test_no_shell(self):
        status, out = self.post("/__cli/ls", {"args": ["$(touch /tmp/pwned); echo hi", "a b"]})
        self.assertEqual(json.loads(out["stdout"])["argv"][-2:], ["$(touch /tmp/pwned); echo hi", "a b"])

    def test_a_failed_command_answers_422_with_its_status_and_messages(self):
        status, out = self.post("/__cli/fail", {})
        self.assertEqual(status, 422)
        self.assertEqual((out["exit_status"], out["stdout"], out["stderr"].strip()), (3, "", "Error: refused"))

    def test_only_the_commands_it_was_given(self):
        for command in ("edit", "sync", "..%2Fls", "", "LS"):
            self.assertEqual(self.post("/__cli/" + command, {})[0], 404, command)

    def test_the_token_is_needed(self):
        self.assertEqual(self.post("/__cli/ls", {}, token=None)[0], 403)
        self.assertEqual(self.post("/__cli/ls", {}, token="other")[0], 403)

    def test_only_post_with_a_well_formed_body(self):
        self.assertEqual(self.post("/__cli/ls", None, method="GET")[0], 405)
        self.assertEqual(self.post("/__cli/ls", raw=b"{not json")[0], 400)
        self.assertEqual(self.post("/__cli/ls", [1])[0], 400)
        self.assertEqual(self.post("/__cli/ls", {"args": "x"})[0], 400)
        self.assertEqual(self.post("/__cli/ls", {"args": [{"a": 1}]})[0], 400)
        self.assertEqual(self.post("/__cli/ls", {"args": ["a\u0000b"]})[0], 400)
        self.assertEqual(self.post("/__cli/ls", {"stdin": 3})[0], 400)
        self.assertEqual(self.post("/__cli/ls", {})[0], 200, "no arguments is a call with none")

    def test_a_command_that_runs_too_long_is_killed(self):
        started = time.time()
        status, out = self.post("/__cli/sleep", {})
        self.assertEqual(status, 504)
        self.assertIn("timed out", out["error"])
        self.assertLess(time.time() - started, 10)

    def test_output_is_cut(self):
        status, out = self.post("/__cli/big", {})
        self.assertEqual(status, 200)
        self.assertEqual(len(out["stdout"]), 1000 + len("[cut]"))
        self.assertTrue(out["stdout"].endswith("[cut]"))

    def test_without_a_server_every_other_path_is_404(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/ping")
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(e.exception.code, 404)
        e.exception.close()


if __name__ == "__main__":
    unittest.main()
