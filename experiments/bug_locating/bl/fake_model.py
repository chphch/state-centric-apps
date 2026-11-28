"""A stand-in for b200's model servers, to run HarnessSolver's whole path without a GPU (README §요청을 푸는 agent; run.py
solve-smoke --fake-model): an HTTP server on casablanca's 127.0.0.1 that answers /v1/chat/completions as vLLM does
(choices[0].message.content, usage) and an endpoints.py state folder that lists it healthy, so the first experiment's
sandboxed worker (pooled_model.py) calls it. Each conversation's first answer is a ```python block that sends the
statements a scripts file holds for the request found in the prompt (ScriptedSolver's format: {request text:
{"statements": [...], "answer": ...}}) and calls complete_task; a prompt with no known request gets a block that only
completes the task. No model runs: this checks the harness, the version's files, the documentation, the start database
and the replay of what was committed, not the agent."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


def code_for(scripts: dict[str, Any], prompt: str) -> str:
    match = max((k for k in scripts if k and k in prompt), key=len, default=None)
    s = scripts.get(match) or {}
    lines = [f"for sql in {json.dumps(list(s.get('statements') or []))}:",
             "    try:", "        print(apis.sql.execute(sql))", "    except Exception as e:", "        print('refused:', e)",
             f"apis.supervisor.complete_task(answer={json.dumps(s.get('answer'))})"]
    return "I will send the statements.\n\n```python\n" + "\n".join(lines) + "\n```\n"


class FakeModel:
    """The server and its state folder (endpoints.json, as endpoints.py writes it); `calls` counts the answers."""

    def __init__(self, scripts: dict[str, Any], state: Path, name: str):
        self.scripts, self.state, self.calls = scripts, Path(state), 0
        model = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:
                pass

            def do_POST(self) -> None:  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                msgs = body.get("messages") or []
                last = next((m.get("content") or "" for m in reversed(msgs) if m.get("role") == "user"), "")
                model.calls += 1
                # the prompt's few-shot turns come first; the task is the last user turn until the code's output
                # comes back (runner.solve: "Output:")
                text = code_for(model.scripts, last) if not last.startswith("Output:") else \
                    "```python\napis.supervisor.complete_task(answer=None)\n```\n"
                out = {"choices": [{"message": {"role": "assistant", "content": text}}],
                       "usage": {"prompt_tokens": sum(len(str(m.get("content"))) // 4 for m in msgs),
                                 "completion_tokens": len(text) // 4}}
                data = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.state.mkdir(parents=True, exist_ok=True)
        tmp = self.state / "endpoints.json.part"
        tmp.write_text(json.dumps({"endpoints": [{"url": url, "healthy": True, "stamp": str(time.time()), "gpu": "fake",
                                                  "name": name}]}))
        tmp.replace(self.state / "endpoints.json")

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        (self.state / "endpoints.json").unlink(missing_ok=True)
