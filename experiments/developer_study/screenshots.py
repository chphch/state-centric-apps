# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright", "pillow", "argon2-cffi"]
# ///
"""The two screenshots of the paper's appendix D (paper/sections/D.userstudy.tex): the participant's state spec page
showing the fixed draft (fig_userstudy_spec_editor.png) and the result of the pilot t1's last test, cropped to the
result (fig_userstudy_test_result.png), both in English.

    uv run screenshots.py OUT_DIR             # writes the two PNGs into OUT_DIR
    uv run screenshots.py OUT_DIR --lang ko   # the same pages in Korean, as the participants saw them
    uv run screenshots.py OUT_DIR --check     # also compares them, pixel by pixel, with the ones in paper/figures/

It serves the study web app (research-radar webapp/serve.py, StudyView.page_spec and page_test) from copies of
participant folders in a temporary folder, with a throwaway password, on 127.0.0.1, and drives it with Playwright at a
1280-pixel-wide window and twice the pixel density; the server and the copies are gone when it ends. The spec page is
p1's folder with its state spec replaced by inputs/draft.md (the draft every participant started from, under p1's
version), so it shows no participant's edits; the notes box is empty because the copy has no jobs folder for p1.

The study ran in Korean (README.md §입력, 언어), and the paper shows the pages translated into English for its
reviewers (../../REQUIREMENTS.md §평가, the developer-study line). So once a page has loaded, the script replaces its
Korean text in the page itself, keeping the page's markup, styles and layout: the study's own wording from
screenshots_en.json, and, for what the study had put into Korean from English, the English original, that is, the
stories (../shared/app_builder/apps/nurturebites/stories.md) and the acceptance criteria (inputs/criteria.jsonl, each
row's english). It stops without writing the PNG if any Korean is left in the part of the page the shot keeps.

What it reads that is not in git: the participant folders on macmini, ~/.local/share/research-study/{p1,t1} (the
mirror session.py writes, DEVSTUDY_MIRROR) and ~/developer-study/{p1,t1} (the desk, DEVSTUDY_DESK). Without them the
script stops and says which is missing. The first run needs Playwright's Chromium (uv run --with playwright
playwright install chromium).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import reports

HERE = Path(__file__).resolve().parent
DATAACT = HERE.parent.parent
SERVE = DATAACT.parent.parent / "webapp" / "serve.py"
FIGURES = DATAACT / "paper" / "figures"
MIRROR = Path(os.environ.get("DEVSTUDY_MIRROR") or Path.home() / ".local/share/research-study").expanduser()
DESK = Path(os.environ.get("DEVSTUDY_DESK") or Path.home() / "developer-study").expanduser()
DRAFT = HERE / "inputs" / "draft.md"
DRAFT_VERSION = "study-draft-ko"  # the version in the draft's title line, replaced by the participant's
TRANSLATION = HERE / "screenshots_en.json"
STORIES_KO = HERE / "inputs" / "stories_ko.md"
STORIES_EN = DATAACT / "experiments" / "shared" / "app_builder" / "apps" / "nurturebites" / "stories.md"
CRITERIA = HERE / "inputs" / "criteria.jsonl"

VIEWPORT_WIDTH = 1280
SCALE = 2
# (file, participant, page, viewport height, full page, crop): crop is None for the whole shot, or (the element whose
# box gives the left, top and right edges, the element whose bottom gives the lower edge, CSS pixels kept above
# and below those)
SHOTS = (
    ("fig_userstudy_spec_editor.png", "p1", "spec", 892, False, None),
    ("fig_userstudy_test_result.png", "t1", "test", 900, True, (".report", ".fcard", 6)),
)

# Replaces the page's Korean with the table's English. An element is looked up by its text with whitespace collapsed,
# a code span written `like this` and bold **like this**; a hit replaces its content with the English, whose marks
# become the same elements. Elements are tried from the outside in, skipping one that only wraps a single element
# (a table cell around its editable span), so a hit keeps the elements that carry the page's look; on a miss, the
# element's own text nodes are looked up one by one (their English is plain text, spaces around it kept) and its
# child elements are tried in turn. Returns the table keys it used.
TRANSLATE_JS = r"""(table) => {
  const T = new Map(Object.entries(table)), used = new Set();
  const INLINE = new Set(["A", "B", "BR", "CODE", "EM", "I", "SPAN", "STRONG"]);
  const norm = (s) => s.replace(/\s+/g, " ").trim();
  const marked = (el) => {
    let s = "";
    for (const n of el.childNodes) {
      if (n.nodeType === Node.TEXT_NODE) { s += n.nodeValue; continue; }
      if (n.nodeType !== Node.ELEMENT_NODE) continue;
      if (!INLINE.has(n.tagName)) return null;
      if (n.tagName === "CODE") { s += "`" + n.textContent + "`"; continue; }
      const inner = marked(n);
      if (inner === null) return null;
      s += (n.tagName === "B" || n.tagName === "STRONG") ? "**" + inner + "**" : inner;
    }
    return s;
  };
  const escape = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const html = (s) => escape(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
  const swap = (el) => {
    if (["SCRIPT", "STYLE", "TEXTAREA"].includes(el.tagName)) return;
    const kids = [...el.childNodes].filter((n) => n.nodeType === Node.ELEMENT_NODE
                                                  || (n.nodeType === Node.TEXT_NODE && norm(n.nodeValue)));
    if (!(kids.length === 1 && kids[0].nodeType === Node.ELEMENT_NODE)) {
      const key = marked(el);
      if (key !== null && T.has(norm(key))) {
        el.innerHTML = html(T.get(norm(key)));
        used.add(norm(key));
        return;
      }
    }
    for (const n of [...el.childNodes]) {
      if (n.nodeType === Node.ELEMENT_NODE) {
        swap(n);
        continue;
      }
      const key = n.nodeType === Node.TEXT_NODE ? norm(n.nodeValue) : "";
      if (!T.has(key)) continue;
      const [, lead, , trail] = n.nodeValue.match(/^(\s*)([\s\S]*?)(\s*)$/);
      n.nodeValue = lead + T.get(key) + trail;
      used.add(key);
    }
  };
  swap(document.body);
  for (const el of document.querySelectorAll("[placeholder]")) {
    const key = norm(el.getAttribute("placeholder"));
    if (T.has(key)) { el.setAttribute("placeholder", T.get(key)); used.add(key); }
  }
  document.documentElement.lang = "en";
  window.dispatchEvent(new Event("resize"));  // the page's script measures the instructions' height again
  return [...used];
}"""

# The Korean still shown inside the box (x0, y0, x1, y1, in CSS pixels of the whole page): visible text nodes and the
# placeholder of an empty field.
LEFTOVERS_JS = r"""([x0, y0, x1, y1]) => {
  const ko = /[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]/, out = [];
  const inside = (b) => b.width > 0 && b.height > 0 && b.right + scrollX > x0 && b.left + scrollX < x1
                        && b.bottom + scrollY > y0 && b.top + scrollY < y1;
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    if (!ko.test(n.nodeValue) || !n.parentElement.checkVisibility({opacityProperty: true, visibilityProperty: true}))
      continue;
    const r = document.createRange();
    r.selectNodeContents(n);
    if ([...r.getClientRects()].some(inside)) out.push(n.nodeValue.replace(/\s+/g, " ").trim());
  }
  for (const el of document.querySelectorAll("textarea[placeholder], input[placeholder]"))
    if (!el.value && ko.test(el.placeholder) && el.checkVisibility() && inside(el.getBoundingClientRect()))
      out.push("placeholder: " + el.placeholder);
  return out;
}"""

# The box a crop keeps, in CSS pixels of the whole page.
CROP_JS = r"""([outer, last, pad]) => {
  const a = document.querySelector(outer).getBoundingClientRect();
  const b = document.querySelector(last).getBoundingClientRect();
  return [a.left + scrollX, a.top + scrollY - pad, a.right + scrollX, b.bottom + scrollY + pad];
}"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def norm(text: str) -> str:
    return " ".join(text.split())


def then_english(then: dict) -> str:
    """reports.then_words for a criterion's english then."""
    if then.get("kind") == "check":
        return (f"Answer to the check question \"{then.get('question')}\": "
                f"\"{then.get('before')}\" before the request, \"{then.get('after')}\" after")
    return f"Value the agent should answer: \"{then.get('value')}\""


def translations() -> tuple[dict[str, str], set[str]]:
    """({Korean text as TRANSLATE_JS looks it up: its English}, the keys from screenshots_en.json)."""
    own = {norm(k): v for k, v in json.loads(TRANSLATION.read_text(encoding="utf-8"))["text"].items()}
    table = dict(own)
    # the stories: the participant's list numbers them by place (the study leaves s7 out), a failure quotes one alone
    korean = re.findall(r"(?m)^- (s\d+): (.+)$", STORIES_KO.read_text(encoding="utf-8"))
    english = dict(re.findall(r"(?m)^- (s\d+): (.+)$", STORIES_EN.read_text(encoding="utf-8")))
    for k, (sid, text) in enumerate(korean, 1):
        table[norm(f"s{k}: {text}")] = f"s{k}: {english[sid]}"
        table[norm(text)] = english[sid]
    # the acceptance criteria, which the authors put into Korean from these (inputs/criteria_review.md)
    for line in CRITERIA.read_text(encoding="utf-8").splitlines():
        c = json.loads(line)
        en = c["english"]
        table[norm(c["given"])] = en["given"]
        table[norm(c["when"])] = en["when"]
        table[norm(reports.then_words(c["then"]))] = then_english(en["then"])
    return table, set(own)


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


def shoot(base: str, password: str, out: Path, lang: str) -> list[Path]:
    from PIL import Image
    from playwright.sync_api import sync_playwright
    table, own = translations() if lang == "en" else ({}, set())
    used, written = set(), []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, pid, page, height, full, crop in SHOTS:
            tab = browser.new_page(viewport={"width": VIEWPORT_WIDTH, "height": height}, device_scale_factor=SCALE,
                                   http_credentials={"username": "x", "password": password})
            tab.goto(f"{base}/study/{pid}/?p={page}")
            tab.wait_for_load_state("networkidle")
            if lang == "en":
                used |= set(tab.evaluate(TRANSLATE_JS, table))
            box = tab.evaluate(CROP_JS, list(crop)) if crop else [0, 0, VIEWPORT_WIDTH, height]
            if lang == "en":
                left = tab.evaluate(LEFTOVERS_JS, box)
                if left:
                    browser.close()
                    sys.exit(f"{name}: Korean left in the shot; add its English to {TRANSLATION.name}:\n"
                             + "\n".join(f"  {s}" for s in dict.fromkeys(left)))
            path = out / name
            tab.screenshot(path=str(path), full_page=full)
            tab.close()
            if crop:
                Image.open(path).crop(tuple(round(v * SCALE) for v in box)).save(path)
            written.append(path)
        browser.close()
    for key in sorted(own - used):
        print(f"unused in {TRANSLATION.name}: {key}")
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
    ap.add_argument("--lang", choices=("en", "ko"), default="en",
                    help="en: translated, as the paper shows them (default); ko: as the participants saw them")
    ap.add_argument("--check", action="store_true",
                    help="compare with the PNGs in paper/figures/, which are in English")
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
            paths = shoot(base, password, args.out.resolve(), args.lang)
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
