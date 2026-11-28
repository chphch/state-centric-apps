"""Write and check a hypothesis's pre-registration list (README.md, "요청": 얼리기): the files fixed before any agent
runs, each with its sha256 in sha256sum's format, paths from the dataact repo's root. Each hypothesis names its files
in its own freeze.py (../../archived/feature_coverage/freeze.py, ../../archived/feature_expansion/pipeline/freeze.py), which runs this:

    python3 freeze.py write          # prereg.sha256 and prereg.frozen.sha256 beside it, from the commit at HEAD
    python3 freeze.py check          # every listed file still has its sha256 (the working tree)

The list is made from the commit at HEAD, not the working tree: what is frozen is what the repo holds (and what
stage_b200.sh ships with git archive). A pattern names files from experiments/, and its * stays within one folder;
a pattern starting with ! leaves out what it matches. write refuses when a pattern matches nothing committed, when a listed file has uncommitted changes, or when an
untracked file matches a pattern (it would be left out of the list). prereg.frozen.sha256 is the list byte for byte
as the freeze wrote it and stays so; prereg.sha256 is the list under the files' current names and paths
(../../archived/feature_coverage/check_prereg_rename.py checks the two for the two archived hypotheses). Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # the dataact repo
EXP = ROOT / "experiments"


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True).stdout


def _matcher(patterns: list[str]) -> list[tuple[str, re.Pattern[str]]]:
    rel = EXP.relative_to(ROOT)
    return [(p, re.compile(re.escape(str(rel / p)).replace(r"\*", "[^/]*") + "$")) for p in patterns]


def expand(patterns: list[str]) -> list[str]:
    """The files committed at HEAD that match the patterns, less those a pattern starting with ! matches, as paths
    from the repo's root."""
    committed = git("ls-tree", "-r", "--name-only", "HEAD", "--", str(EXP.relative_to(ROOT))).decode().splitlines()
    files: set[str] = set()
    left_out: set[str] = set()
    for pattern, regex in _matcher([p.removeprefix("!") for p in patterns]):
        found = {p for p in committed if regex.match(p)}
        if not found:
            sys.exit(f"nothing committed matches experiments/{pattern}")
        (left_out if f"!{pattern}" in patterns else files).update(found)
    return sorted(files - left_out)


def write(folder: Path, patterns: list[str]) -> None:
    files = expand(patterns)
    dirty = git("status", "--porcelain", "--", *files).decode()
    if dirty:
        sys.exit(f"listed files with uncommitted changes; commit them first:\n{dirty}")
    regexes = [regex for _, regex in _matcher([p for p in patterns if not p.startswith("!")])]
    untracked = [p for p in git("ls-files", "--others", "--exclude-standard", "--", str(EXP.relative_to(ROOT)))
                 .decode().splitlines() if any(r.match(p) for r in regexes)]
    if untracked:
        sys.exit("untracked files match the patterns; commit them or narrow the patterns:\n" + "\n".join(untracked))
    text = "".join(f"{hashlib.sha256(git('show', f'HEAD:{f}')).hexdigest()}  {f}\n" for f in files)
    for name in ("prereg.sha256", "prereg.frozen.sha256"):
        (folder / name).write_text(text)
    print(f"{(folder / 'prereg.sha256').relative_to(ROOT)} and prereg.frozen.sha256: {len(files)} files, as "
          f"committed at {git('rev-parse', '--short', 'HEAD').decode().strip()}")


def check(folder: Path) -> None:
    listing = folder / "prereg.sha256"
    lines = listing.read_text().splitlines()
    bad = []
    for line in lines:
        digest, path = line.split("  ", 1)
        if not (ROOT / path).exists() or hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            bad.append(path)
    if bad:
        sys.exit("changed since frozen:\n" + "\n".join(bad))
    print(f"ok: {listing.relative_to(ROOT)}, {len(lines)} files")


def main(folder: Path, patterns: list[str], description: str) -> None:
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("cmd", choices=("write", "check"))
    if ap.parse_args().cmd == "write":
        write(folder, patterns)
    else:
        check(folder)
