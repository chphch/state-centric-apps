# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright", "pillow", "argon2-cffi"]
# ///
"""The two screenshots of the paper's appendix F (paper/sections/F.userstudy.tex): the participant's state spec page
showing the fixed draft (fig_userstudy_spec_editor.png) and the result of the pilot t1's last test, cropped to the
result (fig_userstudy_test_result.png).

    uv run screenshots.py OUT_DIR          # writes the two PNGs into OUT_DIR
    uv run screenshots.py OUT_DIR --check  # also compares them, pixel by pixel, with the ones in paper/figures/

It serves the study web app (research-radar webapp/serve.py, StudyView.page_spec and page_test) from copies of
participant folders in a temporary folder, with a throwaway password, on 127.0.0.1, and drives it with Playwright at a
1280-pixel-wide window and twice the pixel density; the server and the copies are gone when it ends. The spec page is
p1's folder with its state spec replaced by inputs/draft.md (the draft every participant started from, under p1's
version), so it shows no participant's edits; the notes box is empty because the copy has no jobs folder for p1.

What it reads that is not in git: the participant folders on macmini, ~/.local/share/research-study/{p1,t1} (the
mirror session.py writes, DEVSTUDY_MIRROR) and ~/developer-study/{p1,t1} (the desk, DEVSTUDY_DESK). Without them the
script stops and says which is missing. The first run needs Playwright's Chromium (uv run --with playwright
playwright install chromium).
"""
from __future__ import annotations

import argparse
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATAACT = HERE.parent.parent
SERVE = DATAACT.parent.parent / "webapp" / "serve.py"
FIGURES = DATAACT / "paper" / "figures"
MIRROR = Path(os.environ.get("DEVSTUDY_MIRROR") or Path.home() / ".local/share/research-study").expanduser()
DESK = Path(os.environ.get("DEVSTUDY_DESK") or Path.home() / "developer-study").expanduser()
DRAFT = HERE / "inputs" / "draft.md"
DRAFT_VERSION = "study-draft-ko"  # the version in the draft's title line, replaced by the participant's

VIEWPORT_WIDTH = 1280
SCALE = 2
# (file, participant, page, viewport height, full page, crop box in device pixels or None)
SHOTS = (
    ("fig_userstudy_spec_editor.png", "p1", "spec", 860, False, None),
    ("fig_userstudy_test_result.png", "t1", "test", 900, True, (400, 820, 2160, 2880)),
)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def prepare(root: Path) -> str:
    """Copies the participant folders under root/{dir,desk}, puts the draft in p1's, and writes the password file."""
    for name in ("dir", "desk", "jobs"):
        (root / name).mkdir()
    for pid in sorted({s[1] for s in SHOTS}):
        for src, dst in ((MIRROR / pid, root / "dir" / pid), (DESK / pid, root / "desk" / pid)):
            if not src.is_dir():
                sys.exit(f"missing {src}: the participant folders are only on macmini (see the module docstring)")
            shutil.copytree(src, dst)
    draft = DRAFT.read_text(encoding="utf-8").replace(DRAFT_VERSION, "study-p1", 1)
    for side in ("desk", "dir"):
        (root / side / "p1" / "spec.md").write_text(draft, encoding="utf-8")
    from argon2 import PasswordHasher
    password = secrets.token_urlsafe(16)
    auth = root / "auth.yaml"
    auth.write_text(f"hashed-password: {PasswordHasher().hash(password)}\n", encoding="utf-8")
    auth.chmod(0o600)
    return password


def wait_until_up(url: str, password: str, server: subprocess.Popen) -> None:
    import base64
    token = base64.b64encode(f"x:{password}".encode()).decode()
    for _ in range(120):
        if server.poll() is not None:
            sys.exit(f"serve.py ended with exit status {server.returncode}")
        try:
            req = urllib.request.Request(url, headers={"Authorization": f"Basic {token}"})
            with urllib.request.urlopen(req, timeout=2) as r:
                if r.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.5)
    sys.exit(f"serve.py did not answer {url}")


def shoot(base: str, password: str, out: Path) -> list[Path]:
    from PIL import Image
    from playwright.sync_api import sync_playwright
    written = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, pid, page, height, full, crop in SHOTS:
            tab = browser.new_page(viewport={"width": VIEWPORT_WIDTH, "height": height}, device_scale_factor=SCALE,
                                   http_credentials={"username": "x", "password": password})
            tab.goto(f"{base}/study/{pid}/?p={page}")
            tab.wait_for_load_state("networkidle")
            path = out / name
            tab.screenshot(path=str(path), full_page=full)
            tab.close()
            if crop:
                Image.open(path).crop(crop).save(path)
            written.append(path)
        browser.close()
    return written


def compare(paths: list[Path]) -> bool:
    from PIL import Image, ImageChops
    same = True
    for path in paths:
        old = FIGURES / path.name
        a, b = Image.open(path).convert("RGB"), Image.open(old).convert("RGB")
        if a.size != b.size:
            print(f"DIFF  {path.name}: size {a.size}, paper's {b.size}")
            same = False
            continue
        box = ImageChops.difference(a, b).getbbox()
        print(f"{'SAME' if box is None else 'DIFF'}  {path.name}" + ("" if box is None else f": pixels differ in {box}"))
        same &= box is None
    return same


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path, help="folder to write the PNGs into")
    ap.add_argument("--check", action="store_true", help="compare with the PNGs in paper/figures/")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="devstudy-shots-") as tmp:
        root = Path(tmp)
        password = prepare(root)
        port = free_port()
        cmd = ["uv", "run", "--script", str(SERVE), "--port", str(port), "--bind", "127.0.0.1",
               "--study-dir", str(root / "dir"),
               "--study-desk", str(root / "desk"), "--study-jobs", str(root / "jobs"),
               "--study-auth-config", str(root / "auth.yaml")]
        log = open(root / "server.log", "w")
        server = subprocess.Popen(cmd, cwd=root, stdout=log, stderr=subprocess.STDOUT)
        try:
            base = f"http://127.0.0.1:{port}"
            wait_until_up(f"{base}/study/p1/?p=spec", password, server)
            paths = shoot(base, password, args.out.resolve())
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
            log.close()
    for path in paths:
        print(f"wrote {path}")
    if args.check and not compare(paths):
        sys.exit(1)


if __name__ == "__main__":
    main()
