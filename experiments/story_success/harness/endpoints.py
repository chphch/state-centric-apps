"""The model endpoints of experiment 1's agent runs (../README.md §측정): the b200 serve jobs
(shared/eval/b200_serve_job.sh) seen from casablanca, where the runs and the apps are. Run it on casablanca, in tmux
(casablanca.py run). Standard library only.

    python3 -I endpoints.py run --tag TAG [--tag TAG ...] [--state DIR] [--first-port 18900]
    python3 -I endpoints.py show [--state DIR]
    python3 -I endpoints.py stop --tag TAG     a STOP file on b200: every serve job of the tag ends within 15 s
    python3 -I endpoints.py clear --tag TAG    remove the STOP file, before new serve jobs of the tag are submitted

`run` keeps one ssh master connection to b200 (casablanca's own `ssh b200`) and every 30 s, over it:
  - touches each tag's heartbeat, which keeps its serve jobs up (they end IDLE minutes after the last touch, so
    stopping this process frees the GPUs on its own);
  - reads the tag's endpoint files, opens a forward 127.0.0.1:<local port> -> b200's 127.0.0.1:<serve port> for a new
    one and cancels the forward of one that is gone (its job ended, was relegated or preempted);
  - asks each forward for /v1/models and marks the endpoint healthy when it answers with the served name;
  - writes the list to <state>/endpoints.json (renamed into place), which every run's PooledModel reads.
A master that died is opened again and the forwards are made again on the same local ports. Nothing listens on
casablanca's public address: forwards bind 127.0.0.1.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

HOST = "b200"
SERVE_ROOT = "/NHNHOME/WORKSPACE/26moe001_A/hyunwoo/scratch/story_success/serve"  # b200_serve_job.sh's SERVE_ROOT
STATE = Path("/data/users/hyunwoojung/work/story-success/endpoints")
CYCLE = 30  # seconds between looks


def ssh_base(sock: Path) -> list[str]:
    return ["ssh", "-S", str(sock), "-o", "BatchMode=yes", "-o", "ConnectTimeout=30"]


def bindable(port: int) -> bool:
    """Nothing listens on 127.0.0.1:port now (another forward, another program)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


class Manager:
    def __init__(self, tags: list[str], state: Path, first_port: int):
        self.tags, self.state, self.first_port = tags, state, first_port
        self.state.mkdir(parents=True, exist_ok=True)
        self.sock = self.state / "b200.sock"
        self.forwards: dict[str, dict[str, Any]] = {}  # stamp -> endpoint with its local port
        self.health_since: dict[str, float] = {}

    # ── the master connection ──────────────────────────────────────────────────────────────────────────────────────
    def master_alive(self) -> bool:
        return subprocess.run([*ssh_base(self.sock), "-O", "check", HOST], capture_output=True).returncode == 0

    def close_master(self) -> None:
        """End the master on the socket, if any. A master outlives the manager that opened it (ControlPersist), and
        one an earlier manager left keeps its forwards to serves that are gone on the local ports this one needs."""
        if self.master_alive():
            subprocess.run([*ssh_base(self.sock), "-O", "exit", HOST], capture_output=True)
            print(f"[endpoints] closed the master on {self.sock}", flush=True)

    def open_master(self) -> None:
        if self.sock.exists():
            self.sock.unlink()
        done = subprocess.run(["ssh", "-M", "-S", str(self.sock), "-fN", "-o", "BatchMode=yes",
                               "-o", "ControlPersist=yes", "-o", "ServerAliveInterval=15",
                               "-o", "ServerAliveCountMax=4", "-o", "ExitOnForwardFailure=no",
                               "-o", "ConnectTimeout=30", HOST], capture_output=True, text=True, timeout=120)
        if done.returncode != 0:
            raise RuntimeError(f"ssh master to {HOST}: {done.stderr.strip()[-300:]}")
        for e in self.forwards.values():  # made again on the same local ports
            self.forward(e, "forward")
        print(f"[endpoints] master to {HOST} open; {len(self.forwards)} forward(s) made again", flush=True)

    def forward(self, e: dict[str, Any], op: str) -> bool:
        spec = f"127.0.0.1:{e['local_port']}:127.0.0.1:{e['port']}"
        done = subprocess.run([*ssh_base(self.sock), "-O", op, "-L", spec, HOST], capture_output=True, text=True)
        if done.returncode != 0 and op == "forward":
            print(f"[endpoints] forward {spec} failed: {done.stderr.strip()[-200:]}", flush=True)
        return done.returncode == 0

    def remote(self, command: str) -> str:
        done = subprocess.run([*ssh_base(self.sock), HOST, command], capture_output=True, text=True, timeout=120)
        if done.returncode != 0:
            raise RuntimeError(f"{HOST}: {command[:80]!r} exited {done.returncode}: {done.stderr.strip()[-200:]}")
        return done.stdout

    # ── one look ───────────────────────────────────────────────────────────────────────────────────────────────────
    def published(self) -> list[dict[str, Any]]:
        """Touch every tag's heartbeat and read its endpoint files, in one command."""
        parts = []
        for tag in self.tags:
            out = shlex.quote(f"{SERVE_ROOT}/{tag}")
            parts.append(f"mkdir -p {out} && touch {out}/heartbeat && "
                         f"for f in {out}/endpoints/endpoint.*.json; do [ -f \"$f\" ] && "
                         f"printf '%s\\t%s\\n' {shlex.quote(tag)} \"$(cat \"$f\")\"; done")
        out = []
        for line in self.remote("; ".join(parts) + "; true").splitlines():
            tag, _, text = line.partition("\t")
            try:
                e = json.loads(text)
            except ValueError:
                continue  # a file being written
            e["tag"] = tag
            out.append(e)
        return out

    def free_port(self) -> int:
        """The first local port from first_port that no forward of this manager has and nothing else listens on."""
        used = {e["local_port"] for e in self.forwards.values()}
        port = self.first_port
        while port in used or not bindable(port):
            port += 1
        return port

    def healthy(self, e: dict[str, Any]) -> bool:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{e['local_port']}/v1/models", timeout=10) as r:
                ids = [m.get("id") for m in json.loads(r.read()).get("data", [])]
            return e.get("served") in ids
        except Exception:  # noqa: BLE001 - not answering is the answer
            return False

    def cycle(self) -> None:
        if not self.master_alive():
            self.open_master()
        seen = {e["stamp"]: e for e in self.published()}
        for stamp in [s for s in self.forwards if s not in seen]:
            gone = self.forwards.pop(stamp)
            self.forward(gone, "cancel")
            self.health_since.pop(stamp, None)
            print(f"[endpoints] {stamp} (GPU {gone.get('gpu')}) is gone; forward {gone['local_port']} closed",
                  flush=True)
        for stamp, e in seen.items():
            if stamp not in self.forwards:
                e["local_port"] = self.free_port()
                if not self.forward(e, "forward"):
                    continue  # not kept: the next look tries again, on a port then free
                self.forwards[stamp] = e
                print(f"[endpoints] {stamp} (tag {e['tag']}, GPU {e.get('gpu')}) on 127.0.0.1:{e['local_port']}",
                      flush=True)
        now = time.time()
        listed = []
        for stamp, e in sorted(self.forwards.items(), key=lambda kv: kv[1]["local_port"]):
            ok = self.healthy(e)
            if ok and stamp not in self.health_since:
                self.health_since[stamp] = now
                print(f"[endpoints] {stamp} answers as {e.get('served')}", flush=True)
            if not ok:
                self.health_since.pop(stamp, None)
            listed.append({"url": f"http://127.0.0.1:{e['local_port']}/v1", "local_port": e["local_port"],
                           "port": e["port"], "stamp": stamp, "tag": e["tag"], "gpu": e.get("gpu"),
                           "served": e.get("served"), "snapshot": e.get("snapshot"), "healthy": ok,
                           "since": self.health_since.get(stamp)})
        tmp = self.state / "endpoints.json.tmp"
        tmp.write_text(json.dumps({"updated": now, "tags": self.tags, "endpoints": listed}, indent=1) + "\n",
                       encoding="utf-8")
        os.replace(tmp, self.state / "endpoints.json")

    def run(self) -> None:
        print(f"[endpoints] tags {', '.join(self.tags)}; state {self.state / 'endpoints.json'}", flush=True)
        self.close_master()  # never take over an earlier manager's master and its forwards

        def stop(signum, frame):  # tmux kill-session sends SIGHUP; a kill, SIGTERM
            self.close_master()
            raise SystemExit(128 + signum)

        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(sig, stop)
        while True:
            try:
                self.cycle()
            except Exception as e:  # noqa: BLE001 - one failed look is retried; the forwards stay as they are
                print(f"[endpoints] look failed: {type(e).__name__}: {e}", flush=True)
            time.sleep(CYCLE)


def on_b200(command: str) -> None:
    subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=30", HOST, command], check=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("run")
    s.add_argument("--tag", action="append", required=True)
    s.add_argument("--state", type=Path, default=STATE)
    s.add_argument("--first-port", type=int, default=18900)
    s = sub.add_parser("show")
    s.add_argument("--state", type=Path, default=STATE)
    for name in ("stop", "clear"):
        s = sub.add_parser(name)
        s.add_argument("--tag", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "run":
        Manager(a.tag, a.state, a.first_port).run()
    elif a.cmd == "show":
        print((a.state / "endpoints.json").read_text(encoding="utf-8"))
    elif a.cmd == "stop":
        on_b200(f"mkdir -p {shlex.quote(f'{SERVE_ROOT}/{a.tag}')} && touch {shlex.quote(f'{SERVE_ROOT}/{a.tag}/STOP')}")
    else:
        on_b200(f"rm -f {shlex.quote(f'{SERVE_ROOT}/{a.tag}/STOP')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
