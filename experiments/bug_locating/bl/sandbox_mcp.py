"""The coding agent's only way to act: one MCP tool, `shell`, that runs a command in a bubblewrap sandbox with no network
(README §coding agent: the shell and the file tools run where the internet cannot be reached; the model connection is the
Claude Code process, outside). Claude Code is started with its own tools off (--tools ""), so everything the agent does
goes through here.

The sandbox is `bwrap --unshare-all`: no network namespace, its own pid and ipc, a read-only /usr, /bin, /lib and the
Python the tools need, a private /tmp, the work folder mounted at /work (read and write), and the one folder that holds
the unix socket to the replay daemon (tools/sql and tools/replay talk to the app through it; a unix socket is a file,
so it crosses the network namespace). Nothing else of the host is visible: no home, no repository, no keys.

    python3 sandbox_mcp.py --work DIR --sock DIR [--python PATH] [--timeout S]

Speaks MCP's stdio transport (newline-delimited JSON-RPC 2.0), standard library only."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

MAX_OUTPUT = 60_000  # characters of one command's output the agent gets (the rest is cut, with a note)


def bwrap_command(work: str, sock: str, python_home: str | None, command: str) -> list[str]:
    """The command line that runs `command` in the sandbox (a pure function, so a test can read it)."""
    cmd = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session",
           "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for d in ("/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc/alternatives", "/etc/ld.so.cache", "/etc/ssl"):
        if os.path.exists(d):
            cmd += ["--ro-bind", d, d]
    if python_home:
        cmd += ["--ro-bind", python_home, python_home]
    cmd += ["--bind", work, "/work", "--bind", sock, "/sock", "--chdir", "/work",
            "--setenv", "HOME", "/tmp", "--setenv", "PATH",
            f"/work/tools:{python_home + '/bin:' if python_home else ''}/usr/local/bin:/usr/bin:/bin",
            "--setenv", "BL_SOCKET", "/sock/sock", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
            "bash", "-c", command]
    return cmd


def run_shell(work: str, sock: str, python_home: str | None, command: str, timeout: int) -> tuple[str, bool]:
    try:
        done = subprocess.run(bwrap_command(work, sock, python_home, command), capture_output=True, text=True,
                              timeout=timeout, errors="replace")
    except subprocess.TimeoutExpired:
        return f"(the command ran past {timeout} seconds and was stopped)", True
    out = done.stdout + (("\n" + done.stderr) if done.stderr else "")
    if len(out) > MAX_OUTPUT:
        out = out[:MAX_OUTPUT // 2] + f"\n... ({len(out) - MAX_OUTPUT} characters cut) ...\n" + out[-MAX_OUTPUT // 2:]
    return out + f"\n[exit {done.returncode}]", done.returncode != 0


TOOL = {"name": "shell",
        "description": "Run a bash command in the developer's work folder (/work). No network. Files you change in "
                       "app/ and out/ are kept; tools/ talk to the running app.",
        "inputSchema": {"type": "object", "properties": {
            "command": {"type": "string", "description": "the bash command"},
            "timeout": {"type": "integer", "description": "seconds before it is stopped (default 120, at most 600)"}},
            "required": ["command"]}}


def serve(work: str, sock: str, python_home: str | None, default_timeout: int) -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        method, mid = msg.get("method"), msg.get("id")
        if mid is None:  # a notification
            continue
        if method == "initialize":
            result = {"protocolVersion": (msg.get("params") or {}).get("protocolVersion", "2024-11-05"),
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "sandbox", "version": "1"}}
        elif method == "tools/list":
            result = {"tools": [TOOL]}
        elif method == "tools/call":
            args = (msg.get("params") or {}).get("arguments") or {}
            text, err = run_shell(work, sock, python_home, str(args.get("command", "")),
                                  min(int(args.get("timeout") or default_timeout), 600))
            result = {"content": [{"type": "text", "text": text}], "isError": err}
        else:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid,
                                         "error": {"code": -32601, "message": f"no method {method}"}}) + "\n")
            sys.stdout.flush()
            continue
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": result}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--sock", required=True)
    ap.add_argument("--python", default=None)
    ap.add_argument("--timeout", type=int, default=120)
    a = ap.parse_args()
    serve(str(Path(a.work).resolve()), str(Path(a.sock).resolve()), a.python, a.timeout)
