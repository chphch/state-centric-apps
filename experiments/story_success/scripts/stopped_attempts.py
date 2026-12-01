"""Class every failed attempt of a tag (<app>/<cond>/.failed/<cid>/seed<n>.<stamp>) by how the driver moved it aside,
from the tag's workload.log (every driver of the tag writes there):
  - the driver's "no record (<why>); left <path>" line: the run itself ended without a record: `timeout` when <why> is
    the sandbox's worker exit 124 (sandbox.run_worker's timeout), else `failed` (its own exit or the harness's error);
  - "an earlier attempt left <path>": a later start found the folder of a run whose driver had gone (`stopped`);
  - no line: end_now moved it when a driver stopped at once (signal or stop --now; `stopped`).
A stopped attempt's stamp is also matched to the stop it falls in (a "stopping at once" line within 15 min before it,
or a later driver's start for an earlier attempt); the ones that match none are listed. Writes, in the tag folder,
uncounted_attempts.txt (the attempts that did not measure the agent, stopped and failed: what story_aggregate.py's
--stopped leaves out, README §채점; one path per line, relative to the tag folder), stopped_attempts.txt (the stopped
ones alone) and attempts.tsv (every attempt: path, class, the log line's evidence).
    python3 stopped_attempts.py TAG_FOLDER"""
import collections
import datetime as dt
import glob
import os
import re
import sys

T = sys.argv[1]
log = open(os.path.join(T, "workload.log"), errors="replace").read().splitlines()
ts = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\] ")
norec, earlier, stops, starts = {}, {}, [], []
for line in log:
    m = ts.match(line)
    when = dt.datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S") if m else None
    r = re.search(r"no record \((.*)\); left (\S+)$", line)
    if r:
        norec[r[2]] = (r[1], line[:19])
        continue
    r = re.search(r": an earlier attempt left (\S+)$", line)
    if r:
        earlier[r[1]] = line[:21]
        continue
    if when and ("stopping at once" in line or "signal 15: stopping at once" in line):
        stops.append(when)
    if when and re.search(r"\] tag \S+: \d+ runs \(", line):
        starts.append(when)
rows, counts, unmatched = [], collections.Counter(), []
for path in sorted(glob.glob(os.path.join(T, "*", "c[1234]", ".failed", "*", "seed*.*"))):
    rel = os.path.relpath(path, T)
    stamp = dt.datetime.strptime(re.search(r"seed\d+\.(\d{8}T\d{6})", rel)[1], "%Y%m%dT%H%M%S")
    if rel in norec:
        why, at = norec[rel]
        cls = "timeout" if "worker exit 124" in why else "failed"
        ev = f"{at} no record ({why[:120]})"
    elif rel in earlier:
        cls, ev = "stopped", f"{earlier[rel]} an earlier attempt left it"
        if not any(abs((stamp - s).total_seconds()) < 900 for s in starts):
            unmatched.append(rel)
    else:
        cls = "stopped"
        near = [s for s in stops if 0 <= (stamp - s).total_seconds() < 900]
        ev = f"moved with no log line; stop at {near[-1]}" if near else "moved with no log line; no stop within 15 min"
        if not near:
            unmatched.append(rel)
    counts[cls] += 1
    rows.append((rel, cls, ev))
with open(os.path.join(T, "stopped_attempts.txt"), "w") as f:
    f.writelines(rel + "\n" for rel, cls, _ in rows if cls == "stopped")
with open(os.path.join(T, "uncounted_attempts.txt"), "w") as f:
    f.writelines(rel + "\n" for rel, cls, _ in rows if cls in ("stopped", "failed"))
with open(os.path.join(T, "attempts.tsv"), "w") as f:
    f.write("path\tclass\tevidence\n")
    f.writelines(f"{rel}\t{cls}\t{ev}\n" for rel, cls, ev in rows)
print(f"{len(rows)} failed attempts: {dict(counts)}; stops in the log {len(stops)}, starts {len(starts)}")
print(f"stopped with no stop or start within 15 min: {len(unmatched)}")
for rel in unmatched[:20]:
    print("  ", rel)
