"""The classification of the agent functions that open-source Android apps declare through AppFunctions, by whether
an agent can do each function's work through the app's state (README.md): its stages in order, and a repro-check
that recomputes from the stored files every number that README.md and results.md report. The paper reports none of
them now; Section 3.1's scope paragraph will (README.md §보일 것), and its check goes into _paper() then.

The judgments were made by Claude Code subagents reading each function's code, and settled by an adjudicating
subagent or by the session that ran them; none of this is a script, and a re-run would give other labels. Their
stored outputs and what they were given to read (prompts/), the files in FROZEN, are the starting point. Everything
after them is code that repro-check reruns or a rebuild it compares, and it also checks FROZEN against the
fingerprint results.md §재현 states.

    python3 run.py                  # the stages in order
    python3 run.py show STAGE       # one stage in full
    python3 run.py repro-check      # recompute the reported numbers from the stored files

Commands run from this folder. Standard library only.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True  # repro-check writes only to its temporary folder

import collections
import contextlib
import csv
import hashlib
import importlib.util
import io
import json
import posixpath
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import ModuleType

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared"))
from stages import Stage, main

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SURVEY_COMMIT = "f0840e7"
SURVEY = "experiments/motivation/survey/agent_api_apps/appfunctions_apps.tsv"
# The README.md and the brief that each of the two later passes read, by the commit that holds that text; both files
# were then under experiments/app_scope/.
STATE_README, STATE_BRIEF = "94895e6", "7fa7416"
PURPOSE_README, PURPOSE_BRIEF = "2273b9a", "4b0b6e6"
JUDGMENT = "판정 — 그 함수가 호출되는 동안 무엇이 일어나야 하나"  # README.md's section of labels and rules
NO_SCRIPT = "echo '{0} has no script: see python3 run.py show {0}' >&2; exit 1"
# The judgments and hand decisions every number comes from, and what the agents of the pilot and of the first
# judgment were given: their prompts, copied from the sessions' transcripts, and the two versions of README.md they
# read as their rules. results.md §재현 states their fingerprint.
FROZEN = ("corpus.tsv", "functions.tsv", "passes/a1.tsv", "passes/a2.tsv", "passes/a3.tsv", "passes/b1.tsv",
          "passes/b2.tsv", "passes/b3.tsv", "recheck.tsv", "adjudicated.tsv", "state_split/BRIEF.md",
          "state_split/pass_A.tsv", "state_split/pass_B.tsv", "state_split/adjudicated.tsv", "play_category.tsv",
          "purpose_split/BRIEF.md", "purpose_split/pass_A.tsv", "purpose_split/pass_B.tsv",
          "purpose_split/adjudicated.tsv", "prompts/Pilot-classify_AppFunctions_rows_1-26.txt",
          "prompts/Pilot-classify_AppFunctions_rows_27-52.txt", "prompts/Pilot-classify_AppFunctions_rows_53-76.txt",
          "prompts/Pass_A1.txt", "prompts/Pass_A2.txt", "prompts/Pass_A3.txt", "prompts/Pass_B1.txt",
          "prompts/Pass_B2.txt", "prompts/Pass_B3.txt", "prompts/Adjudicate_45_disputed_function_labels.txt",
          "prompts/README_at_passes_2026-10-17.md", "prompts/README_at_adjudication_2026-10-17.md")
# Where each path that the files in prompts/ name is today. They name a file where it was when the agents read it,
# by its absolute path (or, in the two README versions, relative to experiments/app_scope/). A path takes the entry
# with the longest prefix it starts with; a path that no entry covers is where it was. An entry is: the path then,
# relative to the repository unless absolute; where it is today, with the rest of the path appended (nothing when it
# was not kept); the commit to read it at (None: today's tree); how it got there. repro-check resolves every path in
# prompts/ through this.
PROMPT_PATHS = (
    ("experiments/app_scope/README.md",
     ("experiments/app_state_coverage/prompts/README_at_passes_2026-10-17.md",
      "experiments/app_state_coverage/prompts/README_at_adjudication_2026-10-17.md"), None,
     "not today's README.md: the six passes read the first version; A3's re-read and adjudicate read the second"),
    ("experiments/app_scope/", ("experiments/app_state_coverage/",), None, ("this folder, renamed in d1ac931 "
     "(2026-10-30)")),
    ("experiments/unanticipated_requests/survey/agent_api_apps/", ("experiments/motivation/survey/agent_api_apps/",),
     SURVEY_COMMIT, "renamed with no change in 279fbe3 (2026-10-20), then removed from the tree in 48be23c"),
    ("/private/tmp/claude-501/", (), None, ("a session's scratchpad, not kept: the clones were each app's repository "
     "at corpus.tsv's commit (clone_dir is the repo with / as __), and the pilot's outputs are not used")),
)
# Apps whose logic is in Dart or JavaScript, read from the survey's storage column.
WEB_STORAGE = re.compile(r"\b(dart|flutter|capacitor|expo|react native)\b|\bJS side\b", re.IGNORECASE)
WORD = {1: "하나", 2: "둘", 3: "셋", 4: "넷", 5: "다섯", 6: "여섯", 7: "일곱"}

STAGES = [
    # ── the first judgment: what must happen while the function runs (README.md §판정, §절차) ────────────────
    Stage(
        "pilot", "macmini",
        (NO_SCRIPT.format("pilot"),),
        reads=(("prompts/Pilot-classify_AppFunctions_rows_1-26.txt, _rows_27-52.txt and _rows_53-76.txt: each "
               "subagent's prompt, as given"),
               ("the survey's appfunctions_apps.tsv and appfunctions_apps.md, which the prompts name under "
               f"experiments/unanticipated_requests/: today under experiments/motivation/ at commit {SURVEY_COMMIT} "
               "(PROMPT_PATHS)")),
        writes=("af_pilot_1.tsv, af_pilot_2.tsv and af_pilot_3.tsv in session 207edeba's scratchpad (not kept)",),
        llm=True,
        notes="Three Claude Code general-purpose subagents of session 207edeba on 2026-10-16 (claude-opus-5-5, effort "
              "max, Claude Code 2.1.299), told to work from those two files alone, without the network. They "
              "labelled each function from the survey's description of it, cut at about 70 characters, by label "
              "definitions that their prompt gives. Their labels are not used (README.md §절차).",
    ),
    Stage(
        "corpus", "macmini",
        (f"git show {SURVEY_COMMIT}:{SURVEY}",),
        reads=((f"dataact commit {SURVEY_COMMIT}: {SURVEY} (the 2026-10-13 survey; its README beside it says how the "
               "apps were found)"),),
        writes=("corpus.tsv (row_idx, repo, category, clone_dir, commit, n_functions_listed)",
                "functions.tsv (row_idx, repo, function)"),
        notes="No script: session 207edeba wrote both files from the survey's table, keeping its order (row_idx is "
              "the app's line in it), its category column and every function it names; repro-check checks them "
              "against the table at that commit. clone_dir and commit are the survey's clones (session d154bf94), "
              "which this folder does not keep. The survey folder is gone from today's tree; read it at the commit.",
    ),
    Stage(
        "passes", "macmini",
        (NO_SCRIPT.format("passes"),),
        reads=(("prompts/Pass_A1.txt, Pass_A2.txt, Pass_A3.txt, Pass_B1.txt, Pass_B2.txt and Pass_B3.txt: each "
               "subagent's prompt, as given"),
               ("prompts/README_at_passes_2026-10-17.md: README.md as all six read it at 09:28-09:29 KST, with rules "
               "1-6; A3 read README.md again at 09:53, by then prompts/README_at_adjudication_2026-10-17.md"),
               "functions.tsv", "corpus.tsv", "each app's clone at corpus.tsv's commit (not kept)"),
        writes=("passes/a1.tsv, a2.tsv, a3.tsv (pass A)", "passes/b1.tsv, b2.tsv, b3.tsv (pass B)"),
        llm=True,
        notes="Six Claude Code general-purpose subagents of session 207edeba on 2026-10-17 (claude-opus-5-5, effort "
              "max, Claude Code 2.1.299), run side by side with no time budget. Pass A takes the apps of rows 1-26, "
              "27-52 and 53-76; pass B those whose row_idx leaves 1, 2 and 0 when divided by 3. Each prompt points "
              "at that README's §판정 and app-kind table as the only rules, names the rows and the output columns "
              "(row_idx, repo, function, label, side_effect, cross_app, app_kind, confidence, evidence, reason), "
              "keeps the clones read-only and says not to look for another classification. The prompts are the "
              "first message of each subagent's transcript and name files where they were then (PROMPT_PATHS says "
              "where each is today). The clones were the survey's blob-less checkouts holding only Kotlin, Java, "
              "Gradle, TOML, XML, SQLDelight and Markdown files. Rules 7-9 went into README.md while A1, A2, A3 and "
              "B1 ran, and only A3 re-read them. A re-run gives other labels: passes/ is this stage's frozen output.",
    ),
    Stage(
        "compare", "macmini",
        ("python3 aggregate.py compare",),
        reads=("functions.tsv", "passes/"),
        writes=("agreement.json", "disagreements.tsv"),
        notes="Cohen's kappa over the seven labels and over three classes: R or W, N, and the rest (aggregate.py's "
              "zone). The kappa over two classes, R or W or not, that results.md also gives is not stored: "
              "repro-check computes it from passes/. disagreements.tsv lists every label the passes split on and "
              "every app whose kind they split on. Fails on a missing, extra or twice-judged row. Rerunning it "
              "rewrites both files with the same bytes (repro-check does it in a temporary folder).",
    ),
    Stage(
        "recheck-list", "macmini",
        (NO_SCRIPT.format("recheck-list"),),
        reads=("disagreements.tsv", "passes/"),
        writes=("recheck.tsv (the rows of disagreements.tsv and three more, with why_recheck)",),
        notes="No script: session 207edeba wrote it from disagreements.tsv (40 split labels, 2 split app kinds) and "
              "the passes' reasons, adding the three logdate-mobile functions that both passes marked N and rule 7 "
              "counts. It screened no other agreed function against rules 8 and 9. repro-check checks that it "
              "holds every split row and that adjudicated.tsv judges exactly its rows. Frozen.",
    ),
    Stage(
        "adjudicate", "macmini",
        (NO_SCRIPT.format("adjudicate"),),
        reads=(("prompts/Adjudicate_45_disputed_function_labels.txt: its prompt, as given (PROMPT_PATHS says where "
               "each file it names is today)"),
               "prompts/README_at_adjudication_2026-10-17.md: README.md as it read it at 10:04 KST, with rules 1-9",
               "recheck.tsv", "the clones"),
        writes=(("adjudicated.tsv (final label, side_effect, cross_app, evidence, reason; final app_kind for the "
                "apps whose kind the passes split on)"),),
        llm=True,
        notes="One Claude Code general-purpose subagent of session 207edeba on 2026-10-17 (claude-opus-5-5, effort "
              "max, Claude Code 2.1.299), given recheck.tsv with both passes' labels, reasons and evidence and told "
              "to decide from the code under rules 1-9; its prompt adds the widened rule 7 and that arithmetic over "
              "stored data is R. It read the same clones and fetched heart-of-yours's Dart files from GitHub at "
              "31bbe981. The session did not change its verdicts. A re-run gives other verdicts: adjudicated.tsv is "
              "frozen.",
    ),
    Stage(
        "final", "macmini",
        ("python3 aggregate.py final",),
        reads=("functions.tsv", "passes/", "adjudicated.tsv"),
        writes=("final.tsv", "results.json"),
        notes="A row adjudicated.tsv names takes its verdict, even where the passes agreed; any other row takes the "
              "passes' shared label with pass A's evidence and reason, side_effect and cross_app being yes when "
              "either pass said yes. Fails on a split label or app kind that adjudicated.tsv does not settle. N "
              "rows are not counted. Rerunning it rewrites both files with the same bytes.",
    ),

    # ── the app-state boundary: E and X split by whose state the call touches (README.md §app state 경계로 다시 나누기)
    Stage(
        "state-passes", "macmini",
        (NO_SCRIPT.format("state-passes"),),
        reads=((f"state_split/BRIEF.md (the brief, frozen): the passes read the text that commit {STATE_BRIEF} holds "
               "under experiments/app_scope/, which differs only in the system's name and the folder's path"),
               (f"README.md as commit {STATE_README} holds it under experiments/app_scope/: the rules the brief names "
               "(today's brief names this folder's README.md instead)"),
               "the 160 E and X rows of final.tsv", "the clones at corpus.tsv's commits (not kept)"),
        writes=("state_split/pass_A.tsv", "state_split/pass_B.tsv"),
        llm=True,
        notes="Two Claude Code subagents of session cf9c6f2f on 2026-10-19 (claude-opus-5-5, effort max, Claude Code "
              "2.1.302), each told to follow the brief exactly, write its own file and not open the other's. Pass "
              "A works in target order, pass B through the repos in reverse alphabetical order of clone_dir; both "
              "write rows in target order. The targets were the E and X rows of final.tsv (columns row_idx, repo, "
              "function, label, app_kind, evidence, reason) with corpus.tsv's rows for their apps. The session "
              "checked the 31 apps out again at corpus.tsv's commits in its scratchpad (now gone); tasks__tasks "
              "was a local clone at the same commit. The brief's labels, as README.md shortens them: AR is state "
              "the app holds while it runs (its own player, timer, session, or a connection it runs), OS is the "
              "operating system's, another app's or the device's (system settings, other apps' packages, sensors, "
              "GPS, battery), OUT reaches other people, services or the network, or is a one-shot output. A re-run "
              "gives other labels: pass_A.tsv and pass_B.tsv are frozen.",
    ),
    Stage(
        "state-settle", "macmini",
        (NO_SCRIPT.format("state-settle"),),
        reads=("state_split/pass_A.tsv", "state_split/pass_B.tsv"),
        writes=("state_split/adjudicated.tsv (pass_a, pass_b, final, follows, how)",),
        notes="Written by session cf9c6f2f's own script, not kept. final is the passes' shared label; the two split "
              "rows (Soundscape's nextWaypoint and previousWaypoint) take the brief's rule that a one-shot spoken "
              "callout is OUT, read from the passes' reasons without reopening code. follows equals final except "
              "for 13 OUT functions the session picked by hand from a keyword-filtered list of the OUT reasons and "
              "counts as AR: 11 that stream audio another server serves and 2 route-guidance callouts (README.md "
              "§app state 경계로 다시 나누기). The user chose the follows reading on 2026-10-19 after seeing both "
              "totals. Frozen.",
    ),
    Stage(
        "state-aggregate", "macmini",
        ("python3 state_split/aggregate_state.py",),
        reads=("final.tsv", "state_split/adjudicated.tsv"),
        notes="Prints, for the brief's reading (== final) and the follows reading (== follows), each app kind's share "
              "of functions inside stored state, adding runtime state, and adding OS state. Writes nothing.",
    ),

    # ── Google Play categories (README.md §Google Play 범주로 묶기) ─────────────────────────────────────────────
    Stage(
        "categories", "macmini",
        (NO_SCRIPT.format("categories"),),
        reads=("corpus.tsv (the survey's description of each app)", "final.tsv (app kind, function count)"),
        writes=("play_category.tsv (repo, play_category) for the 68 apps that keep a counted function",),
        notes="Written by hand by session 57c22fbf on 2026-10-23 in one go, from each app's description in "
              "corpus.tsv, its app kind and its function count; no Play Store page was opened. The four categories "
              "the paper names (NAMED in aggregate_category.py and purpose_split/aggregate_purpose.py) are the "
              "user's three examples and Health & Fitness, which the session added after printing the per-category "
              "shares (results.md §재현). Frozen.",
    ),
    Stage(
        "category-aggregate", "macmini",
        ("python3 aggregate_category.py",),
        reads=("final.tsv", "state_split/adjudicated.tsv (follows)", "play_category.tsv"),
        notes="Each category's functions split into state (R, W, and E or X that the follows reading counts as "
              "runtime state), external tool, special function (C) and screen (U), with the four named categories "
              "together and all apps. Writes nothing.",
    ),

    # ── what each function is for: U and C judged again (README.md §목적 기준으로 다시 판정하기) ────────────────
    Stage(
        "purpose-input", "macmini",
        (NO_SCRIPT.format("purpose-input"),),
        reads=("final.tsv", "corpus.tsv", "play_category.tsv"),
        writes=("purpose_split/input.tsv (row_idx, repo, commit, function, old_label, category, evidence, reason)",),
        notes="Written by session 57c22fbf: the 103 U and C rows of final.tsv in its order, with the app's commit "
              "from corpus.tsv, its Google Play category, and the first judgment's evidence and reason. "
              "repro-check rebuilds it from those files and compares every row.",
    ),
    Stage(
        "purpose-passes", "macmini",
        (NO_SCRIPT.format("purpose-passes"),),
        reads=((f"purpose_split/BRIEF.md (the brief, frozen): the passes read the text that commit {PURPOSE_BRIEF} "
               "holds under experiments/app_scope/, which differs only in the system's name and the folder's path"),
               (f"README.md as commit {PURPOSE_README} holds it under experiments/app_scope/: the rules the brief "
               "names (today's brief names this folder's README.md instead)"),
               "purpose_split/input.tsv",
               "files fetched from raw.githubusercontent.com at each row's commit, where a pass opened the code"),
        writes=("purpose_split/pass_A.tsv", "purpose_split/pass_B.tsv"),
        llm=True,
        notes="Two Claude Code subagents of session 57c22fbf on 2026-10-23 (claude-opus-5-5, effort max, Claude Code "
              "2.1.307), each told to follow the brief exactly, fetch code with curl at the row's commit into its "
              "own folder, write its own file and not read the other's. Pass B works through the rows in reverse "
              "order; both write rows in input order. Pass A also ran six GitHub code searches that no commit "
              "pins. They were launched before the user saw the criterion. The brief's labels, as README.md "
              "shortens them: S reaches the purpose through the app's own state (a draft or confirmation that "
              "writes it, a screen that shows it, turning on or off something the app runs itself), A through a "
              "computation the agent can do (parsing, translation, summary, arithmetic, a simple schedule), K needs "
              "the app's own model, engine, secret or generator, X needs another service, app, the OS, the device "
              "or a person, H is the user acting on a screen. A re-run gives other labels: pass_A.tsv and "
              "pass_B.tsv are frozen.",
    ),
    Stage(
        "purpose-settle", "macmini",
        (NO_SCRIPT.format("purpose-settle"),),
        reads=("purpose_split/pass_A.tsv", "purpose_split/pass_B.tsv"),
        writes=("purpose_split/adjudicated.tsv (pass_a, pass_b, final, how)",),
        notes="Written by session 57c22fbf's own script, not kept: the seven split rows and one row both passes "
              "labelled X (BirthdayBuddy addBirthdayToContact, S by rule 4 of README.md §판정), settled from the "
              "passes' reasons without opening code; futacha's three read-aloud functions are S under the follows "
              "reading. how is 'agreed' or the reason for the settled label. Frozen.",
    ),
    Stage(
        "purpose-aggregate", "macmini",
        ("python3 purpose_split/aggregate_purpose.py",),
        reads=("final.tsv", "state_split/adjudicated.tsv (follows)", "purpose_split/adjudicated.tsv",
               "play_category.tsv"),
        notes="Covered = R, W, AR under the follows reading, S and A. Prints each category's covered share and its "
              "functions by group (read, write, runtime, via screen, agent computes, external, special, screen), the "
              "four named categories together and all apps. Writes nothing.",
    ),
]


# ── repro-check ──────────────────────────────────────────────────────────────────────────────────────────────
class Checks:
    def __init__(self) -> None:
        self.failed = 0

    def ok(self, cond: bool, what: str, detail: str = "") -> None:
        print(("PASS  " if cond else "FAIL  ") + what + ("" if cond or not detail else f": {detail}"))
        self.failed += not cond

    def skip(self, what: str, why: str) -> None:
        print(f"SKIP  {what}: {why}")

    def stated(self, text: str, doc: str, what: str, pattern: str, computed: tuple) -> re.Match | None:
        """The values that doc states in the form of pattern equal those computed from the stored files."""
        m = re.search(pattern, text, re.DOTALL)
        if not m:
            self.ok(False, what, f"{doc} no longer states it in the form /{pattern[:80]}/")
            return None
        said = m.groups()
        want = tuple(str(c) for c in computed)
        self.ok(said == want, what, f"{doc} says {said}, the stored files give {want}")
        return m


def _rows(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def _load(path: Path) -> ModuleType:
    """A script as a module, loaded by its path; its main() runs only when called."""
    spec = importlib.util.spec_from_file_location(f"app_state_coverage_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _printed(module: ModuleType) -> str:
    with contextlib.redirect_stdout(io.StringIO()) as out:
        module.main()
    return out.getvalue()


def _pct(n: int, d: int, digits: int = 0) -> str:
    return f"{100 * n / d:.{digits}f}"


def _kappa(pairs: list[tuple]) -> tuple[float, float]:
    """Observed agreement and Cohen's kappa, as aggregate.py computes them."""
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    ca = collections.Counter(a for a, _ in pairs)
    cb = collections.Counter(b for _, b in pairs)
    pe = sum(ca[x] * cb[x] for x in set(ca) | set(cb)) / (n * n)
    return po, (po - pe) / (1 - pe)


def _section(text: str, heading: str) -> str:
    """The body of a '## heading' section of a markdown file, up to the next '## '."""
    start = text.find(f"\n## {heading}\n")
    if start < 0:
        return ""
    end = text.find("\n## ", start + 1)
    return text[start:end if end > 0 else len(text)]


def _table(body: str, cells: int) -> dict[str, tuple[str, ...]]:
    """The body rows of the markdown tables in body that have the given number of cells, by their first cell."""
    out = {}
    lines = body.splitlines()
    for i, line in enumerate(lines):
        parts = [p.strip() for p in line.strip().strip("|").split("|")]
        header = i + 1 < len(lines) and re.fullmatch(r"\|(\s*:?-+:?\s*\|)+", lines[i + 1].strip()) is not None
        if line.startswith("|") and len(parts) == cells and not header and not set(parts[0]) <= set("-:"):
            out[parts[0]] = tuple(parts[1:])
    return out


def _fingerprint() -> str:
    """The sha256 of one 'sha256  path' line per FROZEN file."""
    lines = "".join(f"{hashlib.sha256((HERE / p).read_bytes()).hexdigest()}  {p}\n" for p in FROZEN)
    return hashlib.sha256(lines.encode()).hexdigest()


def _git_show(spec: str) -> str | None:
    """A file of the repository at a commit ('commit:path'), or None when git cannot show it."""
    done = subprocess.run(["git", "-C", str(REPO), "show", spec], capture_output=True, text=True, check=False)
    return done.stdout if done.returncode == 0 else None


def _exists(path: str, commit: str | None) -> bool:
    """A path of the repository is in today's tree, or at the commit."""
    if commit is None:
        return (REPO / path).exists()
    return subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{commit}:{path}"],
                          capture_output=True, check=False).returncode == 0


def _today(named: str) -> tuple[list[str], str | None]:
    """Where a path that a file in prompts/ names is today, by PROMPT_PATHS: its places in the repository (none when
    it was not kept) and the commit to read them at (None: today's tree)."""
    rel = named.split("/main_ideas/dataact/", 1)[-1]
    for then, today, commit, _ in sorted(PROMPT_PATHS, key=lambda entry: -len(entry[0])):
        if rel.startswith(then):
            return [place + rel[len(then):] for place in today], commit
    return [rel], None


def _resolves(named: str) -> bool:
    """A path that a file in prompts/ names is, by PROMPT_PATHS, in today's tree, at its commit, or not kept."""
    places, commit = _today(named)
    return all(_exists(place, commit) for place in places)


def _examples(readme: str) -> dict[str, list[str]]:
    """The example functions (app.function) of each label in the label table of a README.md's §판정, in order."""
    return {label: re.findall(r"`([\w-]+\.\w+)`", cells[-1]) for label, cells in _table(_section(readme, JUDGMENT),
                                                                                       3).items()}


# ── what the stored files give ───────────────────────────────────────────────────────────────────────────────
def _survey(checks: Checks) -> list[dict]:
    """corpus.tsv and functions.tsv carry the survey's apps and functions at SURVEY_COMMIT, in its order."""
    done = subprocess.run(["git", "-C", str(REPO), "show", f"{SURVEY_COMMIT}:{SURVEY}"], capture_output=True,
                          text=True, check=False)
    if done.returncode != 0:
        checks.ok(False, f"the survey table at {SURVEY_COMMIT} is readable", done.stderr.strip()[-200:])
        return []
    survey = list(csv.DictReader(io.StringIO(done.stdout), delimiter="\t"))
    corpus, functions = _rows(HERE / "corpus.tsv"), _rows(HERE / "functions.tsv")
    checks.ok([(s["repo"], s["category"], s["n_functions"]) for s in survey]
              == [(c["repo"], c["category"], c["n_functions_listed"]) for c in corpus]
              and all(int(c["row_idx"]) == i for i, c in enumerate(corpus, 1)),
              f"corpus.tsv lists the survey's apps in its order, with its category and function count "
              f"({len(corpus)} apps)")
    listed = [(c["row_idx"], c["repo"], name.strip()) for s, c in zip(survey, corpus)
              for name in s["function_names"].split(",") if name.strip()]
    checks.ok(listed == [(r["row_idx"], r["repo"], r["function"]) for r in functions],
              f"functions.tsv lists every function the survey names, in its order ({len(functions)} functions)")
    return survey


def _first(checks: Checks, tmp: Path) -> None:
    """aggregate.py compare and final, rerun on copies of their inputs, give the stored files byte for byte."""
    shutil.copytree(HERE / "passes", tmp / "passes")
    for name in ("functions.tsv", "adjudicated.tsv"):
        shutil.copy(HERE / name, tmp / name)
    agg = _load(HERE / "aggregate.py")
    agg.HERE = tmp
    with contextlib.redirect_stdout(io.StringIO()):
        agg.compare()
        agg.final()
    for name, step in (("agreement.json", "compare"), ("disagreements.tsv", "compare"), ("final.tsv", "final"),
                       ("results.json", "final")):
        checks.ok((tmp / name).read_bytes() == (HERE / name).read_bytes(),
                  f"{name} equals aggregate.py {step} rerun on the stored passes")


def _numbers(checks: Checks, survey: list[dict]) -> dict:
    """Every reported number, computed from the stored files with the folder's own aggregation code."""
    v: dict = {}
    final = _rows(HERE / "final.tsv")
    counted = [r for r in final if r["label"] != "N"]
    apps = collections.defaultdict(list)
    for r in counted:
        apps[r["repo"]].append(r)
    in_rw = lambda rows: sum(r["label"] in ("R", "W") for r in rows)
    labels = collections.Counter(r["label"] for r in counted)
    v["final"] = {(r["repo"].split("/")[1], r["function"]): r["label"] for r in final}
    v["how"] = collections.Counter(r["how"] for r in final)
    v["listed"], v["counted"], v["apps"] = len(final), len(counted), len(apps)
    v["corpus_apps"] = len(_rows(HERE / "corpus.tsv"))
    v["zero_apps"] = sorted(r.split("/")[1] for r in {r["repo"] for r in final} - set(apps))
    v["labels"] = labels
    v["rw"] = in_rw(counted)
    v["futacha_u"] = sum(r["label"] == "U" and r["repo"] == "inqueuet/futacha" for r in counted)
    v["side_effect"] = sum(r["label"] in ("R", "W") and r["side_effect"] == "yes" for r in counted)
    v["cross_app"] = sum(r["label"] in ("R", "W") and r["cross_app"] == "yes" for r in counted)
    share = {a: in_rw(rs) / len(rs) for a, rs in apps.items()}
    v["apps_half"] = sum(s >= 0.5 for s in share.values())
    v["app_mean"] = f"{100 * sum(share.values()) / len(share):.0f}"
    v["largest"] = {r.split("/")[1]: len(rs) for r, rs in apps.items()}
    results = json.loads((HERE / "results.json").read_text())
    v["by_kind"] = {k: (str(d["apps"]), str(d["functions"]), f"{100 * d['zone1_share']:.0f}%",
                        str(d["apps_zone1_at_least_80"])) for k, d in results["by_kind"].items()}
    v["by_kind"]["전체"] = (str(len(apps)), str(len(counted)), f"{100 * v['rw'] / len(counted):.0f}%",
                           str(sum(d["apps_zone1_at_least_80"] for d in results["by_kind"].values())))
    v["records_rw"] = in_rw([r for r in counted if r["app_kind"] == "records"])
    months = sorted(s["first_appfunctions_commit"][:7] for s in survey)
    v["first_months"] = (months[0], months[-1]) if months else ("?", "?")
    web = {s["repo"] for s in survey if WEB_STORAGE.search(s["storage"])} & set(apps)
    v["web_apps"] = (sorted(r.split("/")[1] for r in web), sum(len(apps[r]) for r in web))

    agg = _load(HERE / "aggregate.py")
    v["kinds"], v["codes"] = agg.KINDS, agg.LABELS
    passes = {name: agg.load_pass(name) for name in ("a", "b")}
    v["pass_files"] = {name: len(list((HERE / "passes").glob(f"{name}*.tsv"))) for name in ("a", "b")}
    v["one_pass"] = {}
    for name, rows in passes.items():
        rows = [r for r in rows.values() if r["label"] != "N"]
        v["one_pass"][name] = _pct(in_rw(rows), len(rows))
    v["passes_by_name"] = {name: {(k[1].split("/")[1], k[2]): r["label"] for k, r in rows.items()}
                           for name, rows in passes.items()}
    v["a3"] = {r["function"]: r["label"] for r in _rows(HERE / "passes" / "a3.tsv")}
    v["both_n"] = sum(passes["a"][k]["label"] == "N" == passes["b"][k]["label"] for k in passes["a"])
    flagged = {"naz013/reminder-kotlin", "hamedharami-hub/Arshiam", "victesa/Remindly", "WillieCubed/logdate-mobile"}
    kept = [r for r in counted if r["repo"] not in flagged]
    v["without_flagged"] = (_pct(in_rw(kept), len(kept)),
                            _pct(in_rw([r for r in kept if r["app_kind"] == "records"]),
                                 sum(r["app_kind"] == "records" for r in kept)))
    v["agreement"] = json.loads((HERE / "agreement.json").read_text())
    # The passes' agreement over three classes (R or W, N, the rest), recomputed here, and over two (R or W, or not),
    # which agreement.json does not hold: over every function, and over those counted (final label not N).
    every = sorted(passes["a"])
    zone = lambda label: "R·W" if label in ("R", "W") else "N" if label == "N" else "rest"
    v["three_way"] = _kappa([(zone(passes["a"][x]["label"]), zone(passes["b"][x]["label"])) for x in every])
    final_label = {(int(r["row_idx"]), r["repo"], r["function"]): r["label"] for r in final}
    v["two_way"] = ()
    for scope in (every, [x for x in every if final_label[x] != "N"]):
        po2, k2 = _kappa([(zone(passes["a"][x]["label"]) == "R·W", zone(passes["b"][x]["label"]) == "R·W")
                          for x in scope])
        v["two_way"] += (len(scope), f"{100 * po2:.1f}", f"{k2:.3f}")
    disagreements = [r for r in _rows(HERE / "disagreements.tsv") if r["what"] == "label"]
    v["split_by_app"] = collections.Counter(r["repo"].split("/")[1] for r in disagreements)
    recheck, adjudicated = _rows(HERE / "recheck.tsv"), _rows(HERE / "adjudicated.tsv")
    key = lambda r: (r["row_idx"], r["repo"], r["function"], r["what"])
    split = {key(r) for r in _rows(HERE / "disagreements.tsv")}
    extra = [r for r in recheck if key(r) not in split]
    checks.ok(split <= {key(r) for r in recheck} and [key(r) for r in recheck] == [key(r) for r in adjudicated],
              "recheck.tsv holds every split row and adjudicated.tsv judges exactly the rows of recheck.tsv")
    v["recheck"] = (len(disagreements), len(extra), sum(r["what"] == "app_kind" for r in recheck))
    v["recheck_extra_repos"] = {r["repo"] for r in extra}
    pk = lambda r: (r["repo"].split("/")[1], r["function"])
    v["unlike_both"] = [(pk(r), r["final"]) for r in adjudicated if r["what"] == "label" and key(r) in split
                        and r["final"] not in (passes["a"][(int(r["row_idx"]), r["repo"], r["function"])]["label"],
                                               passes["b"][(int(r["row_idx"]), r["repo"], r["function"])]["label"])]

    # The app-state boundary.
    pa, pb = _rows(HERE / "state_split" / "pass_A.tsv"), _rows(HERE / "state_split" / "pass_B.tsv")
    st = _rows(HERE / "state_split" / "adjudicated.tsv")
    ex = [(r["row_idx"], r["function"]) for r in counted if r["label"] in ("E", "X")]
    checks.ok([(r["row_idx"], r["function"]) for r in pa] == [(r["row_idx"], r["function"]) for r in pb]
              == [(r["row_idx"], r["function"]) for r in st] and sorted(ex) == sorted(
                  (r["row_idx"], r["function"]) for r in st),
              f"the state split judges exactly the {len(ex)} E and X rows of final.tsv, in one order")
    checks.ok(all((s["pass_a"], s["pass_b"]) == (a["new_label"], b["new_label"]) for s, a, b in zip(st, pa, pb)),
              "state_split/adjudicated.tsv carries the two passes' labels as stored")
    checks.ok(all(s["final"] == s["pass_a"] for s in st if s["pass_a"] == s["pass_b"])
              and all((s["how"] == "agreed") == (s["pass_a"] == s["pass_b"]) for s in st),
              "the state split keeps every label the passes agree on")
    po, k = _kappa([(a["new_label"], b["new_label"]) for a, b in zip(pa, pb)])
    v["ex"] = len(ex)
    v["state_agree"] = (len(st), sum(a["new_label"] == b["new_label"] for a, b in zip(pa, pb)), f"{100 * po:.1f}",
                        f"{k:.2f}")
    v["state_split_rows"] = [s["function"] for s in st if s["pass_a"] != s["pass_b"]]
    v["state_split_final"] = {s["final"] for s in st if s["pass_a"] != s["pass_b"]}
    moved = [s for s in st if s["final"] != s["follows"]]
    kinds = {r["row_idx"]: r["app_kind"] for r in counted}
    v["follows_moved"] = (sum(kinds[s["row_idx"]] == "playback" for s in moved),
                          sum(kinds[s["row_idx"]] != "playback" for s in moved), len(moved))
    v["follows_moved_rows"] = [s["function"] for s in moved]
    checks.ok(all((s["final"], s["follows"]) == ("OUT", "AR") for s in moved),
              "the follows reading only counts OUT functions as runtime state (AR)")
    v["soundscape_out"] = sum(s["repo"] == "Scottish-Tech-Army/Soundscape-Android" and s["follows"] == "OUT"
                              for s in st)
    state_out = _printed(_load(HERE / "state_split" / "aggregate_state.py"))
    v["state"] = {}
    for variant, block in re.findall(r"== (\w+)\n(.*?)(?=\n== |\Z)", state_out, re.DOTALL):
        for m in re.finditer(r"^(\w+)\s+n=\s*(\d+)\s+stored\s+(\d+)%\s+\+runtime\s+(\d+)%\s+\+OS\s+(\d+)%\s+"
                             r"\(rw=(\d+) AR=(\d+) OS=(\d+)\)", block, re.MULTILINE):
            v["state"][(variant, m.group(1))] = m.groups()[1:]
    comms = [r for r in counted if r["app_kind"] == "comms" and r["repo"] != "inqueuet/futacha"]
    follows = {(s["row_idx"], s["function"]): s["follows"] for s in st}
    v["comms_rest"] = (len(comms), sum(r["label"] in ("R", "W") or follows.get((r["row_idx"], r["function"])) == "AR"
                                       for r in comms))
    v["kind_apps"] = collections.Counter(rs[0]["app_kind"] for rs in apps.values())

    # Google Play categories.
    category = {r["repo"]: r["play_category"] for r in _rows(HERE / "play_category.tsv")}
    checks.ok(set(category) == set(apps), f"play_category.tsv names exactly the {len(apps)} apps with a counted "
              "function")
    v["category_rows"] = {}
    for m in re.finditer(r"^(.+?)\s+apps\s+(\d+)\s+functions\s+(\d+)\s+state\s+([\d.]+)%\s+external\s+([\d.]+)%\s+"
                         r"special\s+([\d.]+)%\s+screen\s+([\d.]+)%$", _printed(_load(HERE / "aggregate_category.py")),
                         re.MULTILINE):
        v["category_rows"][m.group(1).strip()] = m.groups()[1:]
    external = [s for s in st if follows[(s["row_idx"], s["function"])] != "AR"]
    v["external_split"] = (len(external), sum(s["follows"] == "OS" for s in external),
                           sum(s["follows"] == "OUT" for s in external))
    v["runtime"] = sum(s["follows"] == "AR" for s in st)

    # What each function is for.
    inp = _rows(HERE / "purpose_split" / "input.tsv")
    qa, qb = _rows(HERE / "purpose_split" / "pass_A.tsv"), _rows(HERE / "purpose_split" / "pass_B.tsv")
    pu = _rows(HERE / "purpose_split" / "adjudicated.tsv")
    corpus = {r["repo"]: r for r in _rows(HERE / "corpus.tsv")}
    rebuilt = [{"row_idx": r["row_idx"], "repo": r["repo"], "commit": corpus[r["repo"]]["commit"],
                "function": r["function"], "old_label": r["label"], "category": category[r["repo"]],
                "evidence": r["evidence"], "reason": r["reason"]} for r in counted if r["label"] in ("U", "C")]
    checks.ok(rebuilt == inp, f"purpose_split/input.tsv is the {len(inp)} U and C rows of final.tsv with their "
              "commit, Google Play category, evidence and reason")
    keys = [(r["row_idx"], r["function"]) for r in inp]
    la = {(r["row_idx"], r["function"]): r["new_label"] for r in qa}
    lb = {(r["row_idx"], r["function"]): r["new_label"] for r in qb}
    checks.ok(sorted(la) == sorted(lb) == sorted(keys) == sorted((r["row_idx"], r["function"]) for r in pu),
              "the purpose passes and their settlement judge exactly the rows of input.tsv")
    checks.ok(all((r["pass_a"], r["pass_b"]) == (la[(r["row_idx"], r["function"])], lb[(r["row_idx"], r["function"])])
                  for r in pu), "purpose_split/adjudicated.tsv carries the two passes' labels as stored")
    checks.ok(all(r["final"] == r["pass_a"] for r in pu if r["how"] == "agreed")
              and all(r["pass_a"] == r["pass_b"] for r in pu if r["how"] == "agreed"),
              "the purpose split keeps every label it marks agreed")
    po, k = _kappa([(la[x], lb[x]) for x in keys])
    cover = lambda label: label in ("S", "A")
    po2, k2 = _kappa([(cover(la[x]), cover(lb[x])) for x in keys])
    v["purpose_agree"] = (len(keys), sum(la[x] == lb[x] for x in keys), f"{100 * po:.1f}", f"{k:.3f}",
                          sum(cover(la[x]) == cover(lb[x]) for x in keys), f"{k2:.3f}")
    v["purpose_input"] = collections.Counter(r["old_label"] for r in inp)
    v["purpose_final"] = collections.Counter(r["final"] for r in pu)
    v["purpose_by_old"] = {o: collections.Counter(r["final"] for r in pu if r["old_label"] == o) for o in "UC"}
    v["purpose_futacha"] = collections.Counter(r["final"] for r in pu if r["repo"] == "inqueuet/futacha")
    v["purpose_settled"] = {(r["repo"].split("/")[1], r["function"]): (r["pass_a"], r["pass_b"], r["final"])
                            for r in pu if r["how"] != "agreed"}
    v["purpose_split_n"] = sum(t[0] != t[1] for t in v["purpose_settled"].values())
    v["purpose_override_n"] = sum(t[0] == t[1] for t in v["purpose_settled"].values())
    v["read_aloud_s"] = sum(r["repo"] == "inqueuet/futacha" and r["function"].startswith("thread_read_aloud_")
                            and r["final"] == "S" and r["how"] != "agreed" for r in pu)
    purpose = _load(HERE / "purpose_split" / "aggregate_purpose.py")
    counts, _ = purpose.counts_by_category()
    total = collections.Counter()
    for c in counts.values():
        total.update(c)
    v["purpose_total"] = total
    v["purpose_covered"] = sum(total[g] for g in purpose.COVERED)
    v["named"] = purpose.NAMED
    group_of = _load(HERE / "aggregate_category.py").group_of
    state_groups = collections.defaultdict(collections.Counter)  # aggregate_category.py's groups, by category
    for r in counted:
        state_groups[category[r["repo"]]][group_of(r, follows)] += 1
    for name, cats in (("named_three", purpose.NAMED[:3]), ("named_four", purpose.NAMED)):
        n_all = sum(sum(counts[c].values()) for c in cats)
        v[name] = (_pct(sum(state_groups[c]["state"] for c in cats), n_all, 1),
                   _pct(sum(counts[c][g] for c in cats for g in purpose.COVERED), n_all, 1))
    checks.ok(_load(HERE / "aggregate_category.py").NAMED == purpose.NAMED,
              "aggregate_category.py and aggregate_purpose.py group the same four categories")
    v["purpose_rows"] = {}
    for m in re.finditer(r"^(.+?)\s+apps\s+(\d+)\s+functions\s+(\d+)\s+covered\s+([\d.]+)%\s+\((.*)\)$",
                         _printed(purpose), re.MULTILINE):
        groups = dict(re.findall(r"([a-z ]+?) (\d+)(?:\s{2}|$)", m.group(5)))
        v["purpose_rows"][m.group(1).strip()] = (m.group(2), m.group(3), m.group(4) + "%", groups["external"],
                                                 groups["special"], groups["screen"])
    v["purpose_external"] = (total["external"], v["external_split"][1], v["external_split"][2],
                             sum(r["final"] == "X" for r in pu))
    return v


# ── where the numbers are reported ───────────────────────────────────────────────────────────────────────────
def _results(checks: Checks, v: dict) -> None:
    """The numbers of results.md, recomputed."""
    text = (HERE / "results.md").read_text()
    doc = "results.md"
    lab, n = v["labels"], v["counted"]
    checks.stated(text, doc, "functions listed, not counted, counted, apps, apps left with none",
                  r"함수 (\d+)개 중 (\d+)개는 N 이라 세지 않았고, 남은 (\d+)개\(앱 (\d+)개\)를 센다\. 함수가 하나도 남지 않은 "
                  r"앱 (\d+)개는", (v["listed"], v["listed"] - n, n, v["apps"], len(v["zero_apps"])))
    m = re.search(r"함수가 하나도 남지 않은 앱 \d+개는([^\n]*)", text)
    named = sorted(x for group in re.findall(r"\(([^)]+)\)", m.group(1)) for x in group.split("·")) if m else None
    checks.ok(named == v["zero_apps"], "the apps left with no counted function, by name",
              f"{doc} names {named}, final.tsv gives {v['zero_apps']}")
    checks.stated(text, doc, "R·W and the other labels",
                  r"R·W\(저장된 row 를 읽고 바꾸기만 함\)는 (\d+)개 중 (\d+)개, (\d+)% 다\.\*\* R 이 (\d+)개, W 가 (\d+)개다\. "
                  r"나머지는 E (\d+)개\((\d+)%\)·U (\d+)개\((\d+)%\)·X (\d+)개\((\d+)%\)·C (\d+)개\((\d+)%\)다\. U 의 (\d+)개는",
                  (n, v["rw"], _pct(v["rw"], n), lab["R"], lab["W"], lab["E"], _pct(lab["E"], n), lab["U"],
                   _pct(lab["U"], n), lab["X"], _pct(lab["X"], n), lab["C"], _pct(lab["C"], n), v["futacha_u"]))
    records = v["by_kind"]["records"]
    checks.stated(text, doc, "records apps",
                  r"records\) (\d+)개에서는 함수 (\d+)개 중 (\d+)개, (\d+)% 가 R·W 다\.\*\* 이 (\d+)개 중 (\d+)개는 함수의 80% 이상이",
                  (records[0], records[1], v["records_rw"], records[2].rstrip("%"), records[0], records[3]))
    rows = _table(_section(text, "호출 중에 일어나는 일로 나눈 결과"), 5)
    checks.ok(rows == v["by_kind"], "the table by app kind", f"{doc} has {rows}, results.json gives {v['by_kind']}")
    checks.stated(text, doc, "apps with half or more R·W, and the mean app share",
                  r"앱 하나를 하나로 치면 (\d+)개 중 (\d+)개가 함수의 절반 이상이 R·W 이고, 앱별 비율의 평균은 (\d+)% 다",
                  (v["apps"], v["apps_half"], v["app_mean"]))
    checks.stated(text, doc, "outside apps' share", r"outside 앱이 (\d+)% 인 것은", (v["by_kind"]["outside"][2][:-1],))
    checks.stated(text, doc, "R·W with a later effect, and across apps",
                  r"R·W 가운데 (\d+)개는 앱이 나중에 스스로 하는 일이 따르고\(`side_effect=yes`\), (\d+)개는 다른 앱의",
                  (v["side_effect"], v["cross_app"]))
    a, meta = v["agreement"], v["split_by_app"]
    checks.ok(abs(v["three_way"][0] - a["agree_zone"]) < 1e-12 and abs(v["three_way"][1] - a["kappa_zone"]) < 1e-12,
              "agreement.json's zone agreement is over three classes: R or W, N, and the rest",
              f"over those three the passes give {v['three_way']}, agreement.json {a['agree_zone'], a['kappa_zone']}")
    checks.stated(text, doc, "agreement of the two passes: seven labels, three classes, and two over all and counted",
                  r"두 갈래는 (\d+)개 중 (\d+)개\(([\d.]+)%\)에서 같은 기호를 붙였다\(Cohen's kappa ([\d.]+)\)\. 기호를 R·W, "
                  r"N, 나머지 셋으로 묶으면 ([\d.]+)%\(kappa ([\d.]+)\)이고, N 을 나머지에 넣어 R·W 인지 아닌지 둘로 묶으면 "
                  r"(\d+)개에서 ([\d.]+)%\(kappa ([\d.]+)\), 센 (\d+)개에서 ([\d.]+)%\(kappa ([\d.]+)\)다\. 갈린 (\d+)개 중 "
                  r"(\d+)개는 서비스는 등록했지만 메타데이터가 어긋난 세 앱\(reminder-kotlin (\d+)·Arshiam (\d+)·Remindly (\d+)\)",
                  (a["functions"], a["functions"] - a["label_disagreements"], f"{100 * a['agree7']:.1f}",
                   f"{a['kappa7']:.3f}", f"{100 * a['agree_zone']:.1f}", f"{a['kappa_zone']:.3f}", *v["two_way"],
                   a["label_disagreements"], meta["reminder-kotlin"] + meta["Arshiam"] + meta["Remindly"],
                   meta["reminder-kotlin"], meta["Arshiam"], meta["Remindly"]))
    checks.ok(v["recheck_extra_repos"] == {"WillieCubed/logdate-mobile"}, "the rows the third reading added are "
              "logdate-mobile's", f"recheck.tsv adds rows of {sorted(v['recheck_extra_repos'])}")
    checks.stated(text, doc, "what the third reading read",
                  r"세 번째 판정은 갈린 (\d+)개와, 두 갈래가 모두 N 을 붙였지만 개발자 플래그로 켜지는 logdate-mobile (\d+)개, "
                  r"앱 종류가 갈린 (\d+)개를", v["recheck"])
    checks.stated(text, doc, "one pass alone, and without the flagged apps",
                  r"갈래 하나만 써도 R·W 는 (\d+)%\(A\)·(\d+)%\(B\)다\. 메타데이터가 어긋난 세 앱과 플래그로만 켜지는 "
                  r"logdate-mobile 을 빼도 전체 (\d+)%, records (\d+)% 다", (v["one_pass"]["a"], v["one_pass"]["b"],
                                                                         *v["without_flagged"]))

    s = v["state"]
    checks.stated(text, doc, "agreement of the state split",
                  r"두 갈래가 따로 판정한 E·X (\d+)개 중 (\d+)개\(([\d.]+)%\)가 같았고 Cohen's kappa 는 ([\d.]+) 이다\. "
                  r"갈린 둘\(Soundscape 의 (\w+)·(\w+)\)은 경로 지점을 옮긴 뒤 그 지점을 한 번 말하므로 지시의 규칙대로 (\w+) 으로",
                  (*v["state_agree"], *v["state_split_rows"], *v["state_split_final"]))
    fin, fol = s[("final", "all")], s[("follows", "all")]
    checks.stated(text, doc, "the state boundary under the brief's reading",
                  r"저장된 row 만 건드리는 함수 (\d+)개\((\d+)%\)에 앱 runtime state 만 건드리는 함수 (\d+)개를 더하면 (\d+)개 중 "
                  r"(\d+)개, (\d+)% 다\. OS·기기 state (\d+)개까지 더하면 (\d+)% 다\. records 앱 (\d+)%, device 앱 (\d+)%\(OS "
                  r"까지 (\d+)%\), playback 앱 (\d+)% 다",
                  (fin[4], fin[1], fin[5], fin[0], int(fin[4]) + int(fin[5]), fin[2], fin[6], fin[3],
                   s[("final", "records")][2], s[("final", "device")][2], s[("final", "device")][3],
                   s[("final", "playback")][2]))
    checks.stated(text, doc, "the follows reading",
                  r"흘려보내는 함수 (\d+)개와 경로 지점을 옮긴 뒤 안내를 말하는 (\d+)개, 모두 (\d+)개를 AR 로 세면 전체 (\d+)%"
                  r"\(OS 까지 (\d+)%\), playback (\d+)% 다\. runtime state 로 센 함수는 모두 (\d+)개다",
                  (*v["follows_moved"], fol[2], fol[3], s[("follows", "playback")][2], fol[5]))
    rows = _table(_section(text, "app state 경계로 다시 나눈 결과"), 5)
    want = {}
    for kind, name in (("records", "records"), ("playback", "playback"), ("outside", "outside"), ("other", "other"),
                       ("device", "device"), ("comms", "comms"), ("all", "전체")):
        f = s[("follows", kind)]
        want[name] = (str(v["kind_apps"][kind] if kind != "all" else v["apps"]), f[0], f[1] + "%", f[2] + "%")
    checks.ok(rows == want, "the table of the state boundary by app kind",
              f"{doc} has {rows}, aggregate_state.py gives {want}")
    checks.stated(text, doc, "comms apps", r"futacha 의 함수 (\d+)개가 모두 앱 화면만 띄우는 U 이기 때문이다\. 나머지 세 앱"
                  r"\(amethyst·Meshtastic-Android·meshcore-mobile\)은 (\d+)개 중 (\d+)개다",
                  (v["futacha_u"], *v["comms_rest"]))

    rows = _table(_section(text, "Google Play 범주로 나눈 결과"), 7)
    want = {("productivity·finance·education·health & fitness" if k == "named four" else "전체" if k == "all" else k):
            (r[0], r[1], *(x + "%" for x in r[2:])) for k, r in v["category_rows"].items()}
    checks.ok(rows == want, "the table by Google Play category", f"{doc} has {rows}, aggregate_category.py gives {want}")
    tot = v["purpose_total"]
    checks.stated(text, doc, "external tool, screen and state functions",
                  r"external tool (\d+)개 중 (\d+)개는 운영체제·기기, (\d+)개는 다른 서비스·사람에 닿는다\. screen (\d+)개 중 "
                  r"(\d+)개는 게시판 앱 futacha 하나에서 나왔다\. state 만인 (\d+)개 중 (\d+)개는 읽기\(R\)이고, (\d+)개는 앱을 "
                  r"바꾼다: 저장된 state 에 쓰기\(W\) (\d+)개, runtime state 를 바꾸기 (\d+)개",
                  (*v["external_split"], lab["U"], v["futacha_u"], lab["R"] + lab["W"] + v["runtime"], lab["R"],
                   lab["W"] + v["runtime"], lab["W"], v["runtime"]))

    checks.stated(text, doc, "the functions judged again by purpose", r"화면\(U\) (\d+)개와 앱의 계산\(C\) (\d+)개를",
                  (v["purpose_input"]["U"], v["purpose_input"]["C"]))
    checks.stated(text, doc, "agreement of the purpose passes",
                  r"두 갈래는 (\d+)개 중 (\d+)개\(([\d.]+)%\)에 같은 기호를 붙였다\(Cohen's kappa ([\d.]+)\)\. cover 하는지"
                  r"\(S·A\)와 아닌지로만 보면 같은 (\d+)개, kappa ([\d.]+) 다", v["purpose_agree"])
    settled = v["purpose_settled"]
    split = {k: t for k, t in settled.items() if t[0] != t[1]}
    checks.stated(text, doc, "how many purpose rows were split and settled", r"\*\*갈린 (\d+)개의 판정\*\*", (len(split),))
    for pattern, rows_named in (
            (r"kairos `getDailyBriefing` 은 (\w)\(", [("kairos-android-app", "getDailyBriefing")]),
            (r"futacha 의 설정 메뉴 둘\(`open_catalog_settings`·`open_thread_settings`\)은 (\w)\(",
             [("futacha", "open_catalog_settings"), ("futacha", "open_thread_settings")]),
            (r"futacha 의 낭독 시작·다음·이전 셋은 (\w)\(",
             [("futacha", f"thread_read_aloud_{x}") for x in ("start", "next", "previous")]),
            (r"audio-reader `runMagpieRequest` 는 (\w)\(", [("audio-reader", "runMagpieRequest")])):
        finals = {settled[r][2] for r in rows_named if r in split}
        checks.stated(text, doc, f"the settled label of {', '.join(f for _, f in rows_named)}", pattern,
                      tuple(finals) if len(finals) == 1 else ("several",))
    override = {k: t for k, t in settled.items() if t[0] == t[1]}
    checks.ok(list(override) == [("BirthdayBuddy", "addBirthdayToContact")], "the one agreed purpose label changed",
              f"purpose_split/adjudicated.tsv changes {list(override)}")
    checks.stated(text, doc, "the agreed label changed",
                  r"\*\*두 갈래가 같았지만 바꾼 (\d+)개\*\*: BirthdayBuddy `addBirthdayToContact` 는 두 갈래 모두 .*? (\w) 를 붙였지만"
                  r".*? (\w) 로 정했다", (len(override), *next(iter(override.values()))[1:]) if override else ("?",))
    pf, by_old, fut = v["purpose_final"], v["purpose_by_old"], v["purpose_futacha"]
    checks.stated(text, doc, "the purpose labels",
                  r"(\d+)개 중 S (\d+) · A (\d+) · X (\d+) · H (\d+) · K (\d+)\. U (\d+)개는 S (\d+) · X (\d+) · H (\d+), "
                  r"C (\d+)개는 A (\d+) · K (\d+) 가 됐다\. futacha 의 (\d+)개 중 (\d+)개는 [^\n]*?\(S\), (\d+)개는 [^\n]*?\(X\), "
                  r"(\d+)개는 [^\n]*?\(H\)다",
                  (sum(pf.values()), pf["S"], pf["A"], pf["X"], pf["H"], pf["K"], sum(by_old["U"].values()),
                   by_old["U"]["S"], by_old["U"]["X"], by_old["U"]["H"], sum(by_old["C"].values()), by_old["C"]["A"],
                   by_old["C"]["K"], v["futacha_u"], fut["S"], fut["X"], fut["H"]))
    covered, ext = v["purpose_covered"], v["purpose_external"]
    changing = tot["write"] + tot["runtime"]
    checks.stated(text, doc, "what an agent covers through the app's state",
                  r"전체 (\d+)개 중 (\d+)개, ([\d.]+)% 를 agent 가 앱의 state 로 이룰 수 있다 — 읽기 (\d+) · 쓰기 (\d+) · runtime "
                  r"state 바꾸기 (\d+) · 화면을 거치던 것 (\d+) · agent 가 계산하는 것 (\d+)\. 앱을 바꾸는 함수\(쓰기와 runtime\)만 "
                  r"(\d+)개, 전체의 ([\d.]+)% 다\. 밖에 남는 것은 external tool (\d+)개\(([\d.]+)%: 운영체제·기기 (\d+), 다른 "
                  r"서비스·사람 (\d+), 화면이 바깥 내용·다른 앱·시스템 화면을 여는 것 (\d+)\), 앱만의 계산 (\d+)개\(([\d.]+)%\), "
                  r"화면 자체 (\d+)개\(([\d.]+)%\)다",
                  (n, covered, _pct(covered, n, 1), tot["read"], tot["write"], tot["runtime"], tot["via screen"],
                   tot["agent computes"], changing, _pct(changing, n, 1), ext[0], _pct(ext[0], n, 1), ext[1], ext[2],
                   ext[3], tot["special"], _pct(tot["special"], n, 1), tot["screen"], _pct(tot["screen"], n, 1)))
    rows = _table(_section(text, "목적 기준으로 다시 판정한 결과"), 7)
    want = {("productivity·finance·education·health & fitness" if k == "named four" else "전체" if k == "all" else k):
            r for k, r in v["purpose_rows"].items()}
    checks.ok(rows == want, "the table of covered functions by Google Play category",
              f"{doc} has {rows}, aggregate_purpose.py gives {want}")

    checks.stated(text, doc, "records apps among the counted apps",
                  r"사용자의 기록을 모아 두는 앱이 절반을 넘는다\((\d+)개 중 (\d+)개\)", (v["apps"], v["kind_apps"]["records"]))
    big = v["largest"]
    checks.ok(sorted(big.values())[-2:] == [big["MoneyTalk"], big["futacha"]], "futacha and MoneyTalk have the most "
              "counted functions")
    checks.stated(text, doc, "the largest apps and the mean app share",
                  r"함수가 많은 앱\(futacha (\d+)개, MoneyTalk (\d+)개\)이 전체 비율을 크게 움직인다\. 앱별 평균\((\d+)%\)",
                  (big["futacha"], big["MoneyTalk"], v["app_mean"]))
    _reproduction(checks, _section(text, "재현"), v)


def _reproduction(checks: Checks, text: str, v: dict) -> None:
    """The numbers of results.md §재현, recomputed; what only the sessions' transcripts hold is skipped."""
    doc = "results.md §재현"
    checks.stated(text, doc, "the frozen files and their fingerprint",
                  r"모두 (\d+)개다\(`run\.py` 의 `FROZEN`\)\. 파일마다 sha256 과 경로를 한 줄로 이은 글의 sha256 은 `([0-9a-f]{64})`",
                  (len(FROZEN), _fingerprint()))
    checks.stated(text, doc, "the months the apps first took AppFunctions",
                  r"AppFunctions 를 (\d{4}-\d\d) 과 (\d{4}-\d\d) 사이에 처음 들였다", v["first_months"])
    web, web_n = v["web_apps"]
    checks.stated(text, doc, "the apps whose logic is in Dart or JavaScript",
                  r"로직이 그쪽에 있는 앱 (\S+)\(heart-of-yours 는 Flutter, Arshiam·harvestschools 는 Capacitor\)의 함수 (\d+)개",
                  (WORD[len(web)], web_n))
    checks.ok(web == sorted(["heart-of-yours", "Arshiam", "harvestschools"], key=str), "those apps, by name",
              f"the survey's storage column gives {web}")
    m = re.search(r"A3 만 바뀐 README 를 다시 읽어 (\S+)을 고쳤다: ([^.]*)\.", text)
    pairs = re.findall(r"(\w+) ([NURWEXC])\b", m.group(2)) if m else []
    checks.ok(bool(pairs) and m.group(1) == WORD[len(pairs)] and all(v["a3"].get(f) == lab for f, lab in pairs),
              "the functions A3 relabelled carry those labels in passes/a3.tsv",
              f"{doc} names {pairs}" if m else f"{doc} no longer names them in its form")
    m = re.search(r"두 다시 판정이 읽은 판의 예는 (.*?) 이고 모두 최종 기호와 같다", text)
    pairs = re.findall(r"([\w-]+)\.(\w+) ([NURWEXC])\b", m.group(1)) if m else []
    checks.ok(len(pairs) == 8 and all(v["final"].get((app, fn)) == lab for app, fn, lab in pairs),
              "the rules' example functions carry their stated labels in final.tsv", f"{doc} names {pairs}")
    for commit in (STATE_README, PURPOSE_README):
        listed = [(*x.split(".", 1), label) for label, xs in
                  _examples(_git_show(f"{commit}:experiments/app_scope/README.md") or "").items() for x in xs]
        checks.ok(pairs == listed, f"they are the examples of README.md at {commit}, in its order", f"it has {listed}")
    seen = _examples((HERE / "prompts" / "README_at_passes_2026-10-17.md").read_text())
    (x_app, x_fn), (c_app, c_fn) = ((seen.get(label) or ["?.?"])[0].split(".", 1) for label in "XC")
    x_labels = {v["passes_by_name"][p].get((x_app, x_fn)) for p in "ab"}
    checks.stated(text, doc, "the X and C examples of the README the passes read, and how they were labelled",
                  r"첫 판정의 갈래들이 읽은 판의 X 예는 ([\w-]+)\.(\w+) 였고\(두 갈래 모두 (\w)\), C 예는 ([\w-]+) 의 (\w+) "
                  r"였다\(최종 (\w)\)",
                  (x_app, x_fn, x_labels.pop() if len(x_labels) == 1 else "split", c_app, c_fn,
                   v["final"].get((c_app, c_fn))))
    checks.stated(text, doc, "the functions the third reading read",
                  r"갈린 (\d+)개와 앱 종류 (\S+) 말고, 두 갈래가 모두 N 을 붙인 (\d+)개 가운데 규칙 7 로 세는 logdate-mobile 의 "
                  r"(\S+)을", (v["recheck"][0], WORD[v["recheck"][2]], v["both_n"], WORD[v["recheck"][1]]))
    checks.stated(text, doc, "the third reading's label unlike either pass",
                  r"갈린 \d+개 가운데 (\w+) 의 (\w+) 는 어느 갈래와도 다른 (\w) 로 정해졌다",
                  tuple(x for (app, fn), lab in v["unlike_both"] for x in (app, fn, lab)))
    checks.stated(text, doc, "the follows rows and Soundscape's callouts left OUT",
                  r"`follows` 읽기의 (\d+)개는 .*?Soundscape 의 따로 하는 안내 (\S+),", (v["follows_moved"][2],
                                                                           WORD[v["soundscape_out"]]))
    s = v["state"]
    checks.stated(text, doc, "the two readings' totals the user saw", r"두 읽기의 전체 몫\((\d+)%, (\d+)%\)을 함께 본 뒤 (\d+)% 쪽",
                  (s[("final", "all")][2], s[("follows", "all")][2], s[("follows", "all")][2]))
    rows = v["category_rows"]
    checks.stated(text, doc, "the state shares when the fourth category was added",
                  r"health & fitness 의 state 몫\(([\d.]+)%\)은 food & drink\(([\d.]+)%\)·books & reference\(([\d.]+)%\)",
                  (rows["Health & Fitness"][2], rows["Food & Drink"][2], rows["Books & Reference"][2]))
    three, four = v["named_three"], v["named_four"]
    checks.stated(text, doc, "the named categories' shares with and without the fourth",
                  r"앞의 세 범주만 묶으면 state 몫은 ([\d.]+)%, 목적 기준의 cover 는 ([\d.]+)% 이고, 넷을 묶으면 ([\d.]+)%, ([\d.]+)% 다",
                  (*three, *four))
    checks.stated(text, doc, "the purpose rows settled by hand, and futacha's read-aloud",
                  r"목적 판정: 갈린 (\S+)과 바꾼 (\S+)\(.*?futacha 의 낭독 (\S+)에는",
                  (WORD[v["purpose_split_n"]], WORD[v["purpose_override_n"]], WORD[v["read_aloud_s"]]))
    checks.ok(v["how"]["adjudicated"] == len(_rows(HERE / "adjudicated.tsv")) - v["recheck"][2],
              "final.tsv takes the third reading's verdict on every function it judged",
              f"final.tsv marks {v['how']['adjudicated']} rows adjudicated")
    _prompts(checks, text)
    checks.skip("models, effort, Claude Code versions, durations, the clones' file types",
                "read from the sessions' transcripts, not from the stored files")


def _prompts(checks: Checks, text: str) -> None:
    """The files in prompts/ against the stored passes and what results.md §재현 says of them, the briefs against the
    text the later passes read, and every path that prompts/ names by PROMPT_PATHS."""
    doc = "results.md §재현"
    folder = HERE / "prompts"
    frozen = sorted(p for p in FROZEN if p.startswith("prompts/"))
    present = sorted(f"prompts/{p.name}" for p in folder.iterdir())
    checks.ok(present == frozen, f"prompts/ holds its {len(frozen)} files in FROZEN and nothing else",
              f"it holds {present}")
    key = lambda r: (int(r["row_idx"]), r["repo"].strip(), r["function"].strip())
    functions = [key(r) for r in _rows(HERE / "functions.tsv")]
    names = ("A1", "A2", "A3", "B1", "B2", "B3")
    told = []
    for name in names:
        prompt = (folder / f"Pass_{name}.txt").read_text()
        span = re.search(r"rows whose row_idx is (\d+) to (\d+) ", prompt)
        rest = re.search(r"rows whose row_idx (?:leaves remainder (\d) when divided by 3|is divisible by 3)", prompt)
        out = re.search(r"/passes/(\w+\.tsv)", prompt)
        if span:
            told += [span[1], span[2]]
            want = {f for f in functions if int(span[1]) <= f[0] <= int(span[2])}
        elif rest:
            told.append(rest[1] or "0")
            want = {f for f in functions if f[0] % 3 == int(rest[1] or 0)}
        else:
            told.append("?")
            want = set()
        got = {key(r) for r in _rows(HERE / "passes" / out[1])} if out else set()
        checks.ok(bool(want) and got == want, f"passes/{out[1] if out else '?'} holds exactly the rows that "
                  f"prompts/Pass_{name}.txt gives", f"it holds {len(got)} rows, the prompt gives {len(want)}")
    checks.stated(text, doc, "the rows the pass prompts give",
                  r"A 는 행 번호 (\d+)–(\d+)·(\d+)–(\d+)·(\d+)–(\d+), B 는 행 번호를 3으로 나눈 나머지 (\d)·(\d)·(\d)\)",
                  tuple(told))

    rules = lambda t: [int(n) for n in re.findall(r"^(\d+)\. ", _section(t, JUDGMENT), re.MULTILINE)] or [0]
    seen = {k: rules((folder / f"README_at_{k}_2026-10-17.md").read_text()) for k in ("passes", "adjudication")}
    adjudication = (folder / "Adjudicate_45_disputed_function_labels.txt").read_text()
    checks.ok(seen == {"passes": list(range(1, 7)), "adjudication": list(range(1, 10))},
              "the README the six passes read holds rules 1-6, and the one A3 re-read and adjudicate read rules 1-9",
              f"they number {seen}")
    named = [re.search(r"rules 1–(\d+)", (folder / f"Pass_{name}.txt").read_text()) for name in names]
    checks.ok(all(m and int(m[1]) == seen["passes"][-1] for m in named)
              and f"rules 1–{seen['adjudication'][-1]}" in adjudication,
              "each prompt names the rules of the README its agent read")
    checks.stated(text, doc, "the rules the passes read", r"README §판정\(그때는 규칙 (\d)–(\d)\)",
                  (seen["passes"][0], seen["passes"][-1]))
    m = re.search(r"recheck\.tsv — (\d+) rows", adjudication)
    n = len(_rows(HERE / "recheck.tsv"))
    checks.ok(m is not None and int(m[1]) == n, f"the adjudication prompt gives the {n} rows of recheck.tsv",
              f"it says {m[1] if m else 'no count'}")

    for brief, commit in (("state_split/BRIEF.md", STATE_BRIEF), ("purpose_split/BRIEF.md", PURPOSE_BRIEF)):
        then = _git_show(f"{commit}:experiments/app_scope/{brief}")
        renamed = then and then.replace("DataApp", "ExoApp").replace("experiments/app_scope/",
                                                                     "experiments/app_state_coverage/")
        checks.ok(renamed == (HERE / brief).read_text(), f"{brief} is the text the passes read (commit {commit}) "
                  "with only the system's name and the folder's path changed")

    mentions = set()
    for path in sorted(folder.iterdir()):
        body = path.read_text()
        if path.suffix == ".txt":  # absolute paths
            mentions |= {(path.name, (m.rstrip(".,;:)"),)) for m in re.findall(r"/(?:Users|private)/[^\s`'\"]+", body)}
        else:  # a README version: relative to experiments/app_scope/, the paper's relative to the repository
            mentions |= {(path.name, (posixpath.normpath(f"experiments/app_scope/{m}"),)
                          + (() if m.startswith("..") else (m,)))
                         for m in re.findall(r"`([\w./-]+\.(?:md|tsv|tex|py|json))`", body)}
    unresolved = sorted(f"{name}: {candidates[0]}" for name, candidates in mentions
                        if not any(_resolves(c) for c in candidates))
    checks.ok(not unresolved, f"every path that the files in prompts/ name resolves by PROMPT_PATHS "
              f"({len({c for _, c in mentions})} paths)", f"unresolved: {unresolved}")
    readme = sorted(_today("experiments/app_scope/README.md")[0])
    versions = sorted(f"experiments/app_state_coverage/{p}" for p in frozen if p.endswith(".md"))
    checks.ok(readme == versions, "the README.md that the prompts name resolves to the versions in prompts/, not to "
              "today's README.md", f"it resolves to {readme}")


def _paper(checks: Checks, v: dict) -> None:
    """The numbers that Section 3.1's scope paragraph states from this classification (README.md §보일 것).

    The paper keeps the GUI's state in the state schema (dataact REQUIREMENTS.md §목표, @user 2026-11-18), so the
    functions judged to need the screen itself, which only show or close one of the app's own screens, count as
    writes there: the paragraph's "cannot do" number leaves them out and names them in the next sentence
    (results.md §목적 기준으로 다시 판정한 결과).
    """
    doc = "paper/sections/3.architecture.tex"
    text = (HERE.parent.parent / doc).read_text()
    t = v["purpose_total"]
    english = {2: "two", 4: "four"}
    checks.stated(text, doc, "the scope paragraph's functions, apps and those the state cannot do",
                  r"Of the (\d+) functions that (\d+) open-source Android apps open to agents through AppFunctions"
                  r"~\\cite\{android2026appfunctions\}, an agent cannot do (\d+) by reading and writing",
                  (v["counted"], v["apps"], v["counted"] - v["purpose_covered"] - t["screen"]))
    checks.stated(text, doc, "the scope paragraph's external tools and app computations",
                  r": (\d+) need an external tool, such as another service, another app or the operating system, "
                  r"and (\w+) need the app's own computation\.",
                  (t["external"], english.get(t["special"], t["special"])))
    checks.stated(text, doc, "the scope paragraph's functions that only show or close the app's own screens",
                  r"\n(\w+) more only show or close one of the app's own screens",
                  (english.get(t["screen"], t["screen"]).capitalize(),))


def _readme(checks: Checks, v: dict) -> None:
    """The numbers README.md states, and the table and rules that frozen inputs cite there by name and number."""
    text = (HERE / "README.md").read_text()
    doc = "README.md"
    body = _section(text, JUDGMENT)
    checks.ok(list(_table(body, 2)) == list(v["codes"]),
              "README.md §판정 keeps the label table that the briefs cite, one row per label of aggregate.py",
              f"its rows are {list(_table(body, 2))}")
    numbered = re.findall(r"^(\d+)\. ", body, re.MULTILINE)
    checks.ok(numbered == [str(i) for i in range(1, 10)],
              "README.md §판정 keeps rules 1-9, which the briefs and the stored settlements cite by number",
              f"rules numbered {numbered}")
    m = re.search(r"앱마다 주된 일로 종류 하나를 붙인다: ([^\n]+)", body)
    kinds = re.findall(r"(\w+)(?:\(|,|\.$)", m.group(1)) if m else []
    checks.ok(kinds == list(v["kinds"]), "README.md names the app kinds of aggregate.py, in its order",
              f"it names {kinds}")
    checks.stated(text, doc, "apps and functions of the sample", r"오픈소스 앱 (\d+)개와 그 함수 (\d+)개",
                  (v["corpus_apps"], v["listed"]))
    checks.stated(text, doc, "subagents per pass", r"갈래마다 첫 판정 subagent (\S+)이 앱을", (WORD[v["pass_files"]["a"]],))
    checks.ok(v["pass_files"]["a"] == v["pass_files"]["b"], "both passes have as many subagents' files",
              f"{v['pass_files']}")
    checks.stated(text, doc, "the E and X functions split again", r"E·X 함수 (\d+)개를", (v["ex"],))
    checks.stated(text, doc, "the U and C functions judged again", r"화면\(U\)과 계산\(C\) 함수 (\d+)개를",
                  (sum(v["purpose_input"].values()),))
    checks.stated(text, doc, "the functions the follows reading counts as AR, with the state split's split rows",
                  r"`follows` 읽기로 AR 로 센 (\d+)개\(app state 경계에서 갈린 (\S+)을 포함\)",
                  (v["follows_moved"][2], WORD[len(v["state_split_rows"])]))
    checks.ok(set(v["state_split_rows"]) <= set(v["follows_moved_rows"]),
              "the state split's split rows are among the functions the follows reading counts as AR",
              f"split {v['state_split_rows']}")
    checks.stated(text, doc, "futacha's read-aloud functions settled S", r"futacha 의 낭독 (\S+)은 지시가 X 로 두는",
                  (WORD[v["read_aloud_s"]],))
    checks.stated(text, doc, "the purpose rows settled by hand",
                  r"목적 판정에서 갈린 (\S+)과 두 갈래가 같았지만 규칙 4 와 어긋나 바꾼 (\S+)\.",
                  (WORD[v["purpose_split_n"]], WORD[v["purpose_override_n"]]))
    checks.stated(text, doc, "the subagents of the first judgment", r"(\S+) subagent 가운데 하나만 읽었다",
                  (WORD[sum(v["pass_files"].values())],))
    checks.stated(text, doc, "the apps judged from glue code", r"로직이 그쪽에 있는 앱 (\S+)은", (WORD[len(v["web_apps"][0])],))
    named = "·".join(c.lower() for c in v["named"])
    checks.stated(text, doc, "the four categories counted together", r"함께 묶어 세는 범주는 ([^\n]+?) 다\.",
                  (named,))
    checks.stated(text, doc, "the fourth category", r"넷째 범주\(([^)]+)\): 사용자가", (v["named"][3].lower(),))


def repro() -> bool:
    checks = Checks()
    checks.ok(all((HERE / p).exists() for p in FROZEN), "every frozen file is here")
    survey = _survey(checks)
    with tempfile.TemporaryDirectory(prefix="app-state-coverage-") as tmp:
        (Path(tmp) / "first").mkdir()
        _first(checks, Path(tmp) / "first")
    v = _numbers(checks, survey)
    _results(checks, v)
    _readme(checks, v)
    _paper(checks, v)
    print(f"{checks.failed} checks failed" if checks.failed else "every check passed")
    return checks.failed == 0


if __name__ == "__main__":
    main(STAGES, HERE, repro)
