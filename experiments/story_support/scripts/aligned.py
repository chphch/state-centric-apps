"""The user stories that Figure 2 and Figure 7 share (@user 2026-12-02, dataact REQUIREMENTS.md §평가, the line on
the shared story set).

    python3 aligned.py rules <app>        # an app with no request set (Firefly III, Grocy): the stories that the first
                                          # experiment's rules for leaving a story out would leave out, from the story
                                          # alone; writes ../apps/<app>/api_set/feasible/fig7_rules.json
    python3 aligned.py fetch --src DIR    # on a machine that reaches casablanca: copy there the first experiment's
                                          # files that build reads (SOURCES: <app>/request_set.jsonl, left_out.jsonl,
                                          # facts_excluded.jsonl, requests_excluded.jsonl), each checked against
                                          # SOURCES' sha256
    python3 aligned.py build --src DIR    # ../inputs/aligned_stories.json: per app, the stories Figure 2 leaves out
                                          # and why; refuses unless every file it reads is the one SOURCES records
    python3 aligned.py record --src DIR   # write SOURCES anew from DIR and the repository's files (for a new build
                                          # on changed inputs; the build that made aligned_stories.json used SOURCES)
    python3 aligned.py shared             # after trajectory.py: ../../story_success/inputs/shared_stories.json, the
                                          # stories of each app of the first experiment that both figures use, with the
                                          # request of each (the list Figure 7 is drawn on)
    python3 aligned.py report             # refresh the current alignment section of ../results.md; no model

Figure 2 keeps a story of an app of the first experiment only when the first experiment measures it: the story is in
the story list the experiment registered (../../story_success/apps/<app>/stories.jsonl) and its request is not left
out, whether by a rule (a part our framework does not support, or a result no condition can be graded on), because no
request could be written over the facts table, or because it relies on a fact some condition's start holds otherwise
(../../story_success/analysis.json without_load_mismatch). Firefly III and Grocy have no requests, so only the rules a
story's own text can decide apply. Every model call is claude-opus-5-5 at high effort through stories.ask; a call that
did not write an answer checks it, and a third decides where the two differ (principle 5). Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import stories as st
from feasible import INSTALL_CANDIDATE, fdir, has_all, story_text

HERE = Path(__file__).resolve().parent
OUT = st.INPUTS / "aligned_stories.json"
SOURCES = st.INPUTS / "aligned_sources.json"
"""What build read that this repository does not keep: per app of the first experiment, the four files of its request
set on casablanca (their path under the first experiment's folder there, casablanca_root(), and their sha256), and
the first experiment's files in this repository it read (their path, the commit that has them as read, and their
sha256). The request sets stay on casablanca with the rest of the first experiment's outputs (dataact REQUIREMENTS.md
§평가, the line on where outputs live); this record lets a rebuild tell that it reads the same files."""
E1 = HERE.parents[1] / "story_success"
SHARED = E1 / "inputs" / "shared_stories.json"
E1_APPS = ("immich", "listenbrainz", "wger", "tasksorg", "zotero", "joplin")

# The rules of ../../story_success/README.md §사실의 표·요청·기대 결과 that a story's text alone can decide, in two
# groups: what our framework does not support, and what no condition's result can be graded on in the experiment.
FRAMEWORK = ("files only on the user's devices", "the result happens in a program outside the app")
RULES = {
    "files only on the user's devices": (
        "framework", "what the story needs is only on the user's own device: files or records on their laptop or "
        "phone, changes made offline and not yet uploaded (syncing them later), drafts not sent; the assistant does "
        "not reach the user's devices and the app keeps no state there"),
    "the result happens in a program outside the app": (
        "framework", "the result the story wants happens in a program outside the app (a feed reader, the user's own "
        "sync or calendar server, another app on their computer), so it cannot be seen in the app"),
    "the result needs real photo or video files on the app's server, or a face recognition rerun that leaves nothing in the app": (
        "grading", "the result depends on the bytes of real files: reading or making photos, videos or attachments "
        "(metadata, thumbnails, transcoding, playback, the text inside an attachment, resizing an image), or running "
        "recognition again on images"),
    "the result is reference data from outside the app that the facts do not hold": (
        "grading", "the story only looks up and shows reference data from outside the app (a music database, a "
        "product by barcode, place coordinates, exchange rates or prices from a service) rather than the user's own data"),
    "its expected result relies on a result worked out over many other users' records, which cannot be put into every condition in the same shape": (
        "grading", "the result relies on a figure worked out over many other users' records (a site-wide ranking, "
        "who listened most)"),
}

RULES_SYSTEM = "You sort user stories for an experiment by rules. Answer with one JSON object only."
RULES_BODY = """An experiment gives an AI assistant requests over one person's data in {name}, {about}, and grades each result with a program on what the app holds afterwards, or on the assistant's short answer. The assistant works only through the app; the person's data is a table of facts written for the experiment, so there are no real photo, video or attachment files and no outside services.

A story is left out when it falls under one of these rules:
{rules}

For each story, give the rule it falls under, or null when none applies. A story falls under a rule only when what the story wants cannot be done or seen without that thing; a story that only reads or changes what the app stores about such things (a photo's date, an attachment's name, a recurring transaction's rule) falls under none.

{stories}

Answer with JSON only: {{"stories": [{{"sid": "<story id>", "rule": "<the rule's name exactly as above>" | null, "why": "<one sentence>"}}]}}"""
RULES_CHECK_BODY = """Another reader sorted these stories by the rules below. Give your own decision for each.

""" + RULES_BODY.split("For each story", 1)[0] + """For each story, give the rule it falls under, or null when none applies. A story falls under a rule only when what the story wants cannot be done or seen without that thing; a story that only reads or changes what the app stores about such things falls under none.

{stories}

Answer with JSON only: {{"stories": [{{"sid": "<story id>", "rule": "<the rule's name exactly as above>" | null, "why": "<one sentence>"}}]}}"""
CHUNK = 20


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


SRC_FILES = {"request_set.jsonl": "requests/request_set.jsonl", "left_out.jsonl": "requests/left_out.jsonl",
             "facts_excluded.jsonl": "facts/excluded.jsonl", "requests_excluded.jsonl": "requests/excluded.jsonl"}
"""The name build reads each request-set file by, and its path under <app>/ in the first experiment's folder on
casablanca."""


def casablanca_root() -> str:
    """The first experiment's folder on casablanca: beside the app builder's archive folder (runs.ROOT, as
    ../../story_success/scripts/casa.py OUT)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("runs", HERE.parents[1] / "shared" / "app_builder" / "runs.py")
    runs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runs)
    return str(runs.ROOT.parent / "story_success")


def verify(src: Path) -> None:
    """Refuse unless every file build reads is the one SOURCES records."""
    rec = json.loads(SOURCES.read_text())
    bad = []
    for app in E1_APPS:
        for name, v in rec["apps"][app].items():
            p = src / app / name if "casablanca" in v else HERE.parents[2] / v["repo"]
            if not p.exists() or sha_file(p) != v["sha256"]:
                bad.append(str(p))
    p = HERE.parents[2] / rec["analysis.json"]["repo"]
    if not p.exists() or sha_file(p) != rec["analysis.json"]["sha256"]:
        bad.append(str(p))
    if bad:
        raise SystemExit("these files are not the ones aligned_sources.json records (a repository file can be read at "
                         "the commit it names):\n" + "\n".join(bad))


def fetch(dst: Path) -> None:
    """Copy the request-set files SOURCES names from casablanca into dst/<app>/, then check them."""
    import subprocess
    rec = json.loads(SOURCES.read_text())
    root = casablanca_root()
    for app in E1_APPS:
        (dst / app).mkdir(parents=True, exist_ok=True)
        for name, v in rec["apps"][app].items():
            if "casablanca" in v:
                subprocess.run(["scp", "-q", "-o", "BatchMode=yes", f"casablanca:{root}/{v['casablanca']}",
                                str(dst / app / name)], check=True)
    verify(dst)
    print(f"fetched and checked the request-set files into {dst}")


def record(src: Path) -> None:
    """SOURCES from the files in src and the repository's first-experiment files as HEAD has them."""
    import subprocess
    repo = HERE.parents[2]
    head = lambda rel: subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%H", "--", rel],
                                      capture_output=True, text=True, check=True).stdout.strip()
    apps = {}
    for app in E1_APPS:
        apps[app] = {name: {"casablanca": f"{app}/{path}", "sha256": sha_file(src / app / name)}
                     for name, path in SRC_FILES.items()}
        rel = f"experiments/story_success/apps/{app}/stories.jsonl"
        apps[app]["stories.jsonl"] = {"repo": rel, "commit": head(rel), "sha256": sha_file(repo / rel)}
    rel = "experiments/story_success/analysis.json"
    out = {"about": "the files aligned.py build read (aligned.SOURCES)", "apps": apps,
           "analysis.json": {"repo": rel, "commit": head(rel), "sha256": sha_file(repo / rel)}}
    SOURCES.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"-> {SOURCES}")


def rules(app: str) -> dict:
    st.set_app(app)
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = [r for r in st.read_jsonl(st.STORIES) if r.get("class") in ("S", "X")]
    spec = st.APPS[app]
    names = "\n".join(f'- "{k}": {v[1]}' for k, v in RULES.items())

    def valid_rule(ids):
        base = has_all("stories", ids)

        def check(ans):
            probs = base(ans)
            probs += [f"{x.get('sid')}: unknown rule {x.get('rule')!r}" for x in (ans or {}).get("stories", [])
                      if x.get("rule") is not None and x.get("rule") not in RULES]
            return probs
        return check

    def ask(group, step, body, key=""):
        ids = [r["sid"] for r in group]
        text = "\n\n".join(story_text(r, feats) for r in group)
        got = st.ask_json(step, ",".join(ids) + key, RULES_SYSTEM,
                          body.format(name=spec["name"], about=spec["about"], rules=names, stories=text),
                          valid_rule(ids), lenient=True)
        by = {x.get("sid"): x for x in got.get("stories", [])}
        return {s: by.get(s, {"rule": "?", "why": "no answer"}) for s in ids}

    groups = st.chunks(rows, CHUNK)
    first = {k: v for g in st.parallel(lambda g: ask(g, "falign", RULES_BODY), groups) for k, v in g.items()}
    second = {k: v for g in st.parallel(lambda g: ask(g, "falign-check", RULES_CHECK_BODY), groups)
              for k, v in g.items()}
    split = [r for r in rows if first[r["sid"]].get("rule") != second[r["sid"]].get("rule")]
    third = {k: v for g in st.parallel(lambda g: ask(g, "falign-third", RULES_BODY, "#third"),
                                       st.chunks(split, CHUNK)) for k, v in g.items()} if split else {}
    out = {"app": app, "rules": {k: v[0] for k, v in RULES.items()}, "stories": {}}
    for r in rows:
        s = r["sid"]
        d = third.get(s, first[s])
        out["stories"][s] = {"rule": d.get("rule"), "why": d.get("why", ""), "split": s in third,
                             "first": first[s].get("rule"), "check": second[s].get("rule")}
    out["left_out"] = sum(1 for v in out["stories"].values() if v["rule"] in RULES)
    (fdir(app) / "fig7_rules.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(app, "left out", out["left_out"], "of", len(rows), "split", len(split), flush=True)
    return out


def load_mismatch(app: str) -> set[str]:
    a = json.loads((E1 / "analysis.json").read_text())["subsets"]["without_load_mismatch"]["apps"].get(app, {})
    return {c for g in a.values() for part in g.values() for c in part.get("requests", [])}


def build(src: Path) -> dict:
    verify(src)
    out = {"rule": "dataact REQUIREMENTS.md §평가, the shared story set (@user 2026-12-02)", "apps": {}}
    for app in E1_APPS:
        d = src / app
        rs = st.read_jsonl(d / "request_set.jsonl")
        snap = {json.loads(l)["sid"] for l in (E1 / "apps" / app / "stories.jsonl").read_text().splitlines() if l.strip()}
        rule_of = {x["cid"]: x["rule"] for x in st.read_jsonl(d / "left_out.jsonl")}
        lm = load_mismatch(app)
        not_written = {}
        for f in ("facts_excluded.jsonl", "requests_excluded.jsonl"):
            for x in st.read_jsonl(d / f) if (d / f).exists() else []:
                not_written.setdefault(x["sid"], f"{x.get('kind', '')}: {x.get('reason', '')}"[:300])
        reason = {}
        for s in sorted(snap):
            reason[s] = None
        for s in sorted(not_written):
            reason[s] = {"why": "request_not_written", "detail": not_written[s]}
        for r in rs:
            s = r["sid"]
            if s not in snap:
                continue
            if r.get("excluded"):
                rule = rule_of.get(r["cid"])
                if rule in FRAMEWORK:
                    reason[s] = {"why": "framework_rule", "detail": rule, "cid": r["cid"]}
                elif rule:
                    reason[s] = {"why": "grading_rule", "detail": rule, "cid": r["cid"]}
                else:
                    reason[s] = {"why": "request_not_written", "detail": (r.get("exclude_reason") or "")[:300],
                                 "cid": r["cid"]}
            elif r["cid"] in lm:
                reason[s] = {"why": "load_mismatch", "cid": r["cid"]}
            else:
                reason.setdefault(s, None)
                if reason[s] is None:
                    reason[s] = {"keep": r["cid"]}
        for s_, v in reason.items():
            if v is None:  # a registered story with no request at all
                reason[s_] = {"why": "no_request"}
        out["apps"][app] = {
            "registered": sorted(snap),
            "keep": {s: v["keep"] for s, v in reason.items() if v and "keep" in v},
            "out": {s: v for s, v in reason.items() if v and "keep" not in v},
            "sources": {f.name: sha_file(f) for f in sorted(d.iterdir()) if f.suffix == ".jsonl"}
                       | {"analysis.json": sha_file(E1 / "analysis.json"),
                          "stories.jsonl": sha_file(E1 / "apps" / app / "stories.jsonl")}}
    for app in sorted(set(st.APPS) - set(E1_APPS)):
        p = fdir(app) / "fig7_rules.json"
        r = json.loads(p.read_text())
        out["apps"][app] = {
            "out": {s: {"why": f"{RULES[v['rule']][0]}_rule", "detail": v["rule"], "text": v["why"]}
                    for s, v in r["stories"].items() if v["rule"] in RULES},
            "sources": {"fig7_rules.json": sha_file(p)}}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    for app, v in out["apps"].items():
        whys = {}
        for x in v["out"].values():
            whys[x["why"]] = whys.get(x["why"], 0) + 1
        print(app, "keep", len(v.get("keep", {})), "out", whys)
    return out


def left_out(app: str, stories) -> set[str]:
    """Of these stories, the ones Figure 2 leaves out of an app (trajectory.setup_feasible); none before build. An app
    of the first experiment keeps only the stories the experiment measures; another loses the stories its rules
    leave out."""
    if not OUT.exists():
        return set()
    a = json.loads(OUT.read_text())["apps"].get(app)
    if a is None:
        return set()
    if "keep" in a:
        return set(stories) - set(a["keep"])
    return set(stories) & set(a["out"])


def shared() -> dict:
    import trajectory as tr
    al = json.loads(OUT.read_text())
    res = {"rule": al["rule"], "made_from": {"aligned_stories.json": sha_file(OUT)}, "apps": {}}
    for app in E1_APPS:
        d = st.app_dir(app)
        for name in ("api_support", "api_support_x", "api_support_n"):
            verdicts = json.loads((d / "feasible" / f"{name}.json").read_text())
            if len(verdicts.get("installed_rule", {}).get("passes", [])) < 2:
                raise ValueError(f"{app}/{name}: installed-code rejudgment is unfinished")
            checked = verdicts["installed_rule"]["sorted"]
            unchecked = [f"{tag}|{sid}" for tag, rows in verdicts["support"].items()
                         for sid, row in rows.items() if row.get("supported") and f"{tag}|{sid}" not in checked
                         and INSTALL_CANDIDATE.search(json.dumps({k: row.get(k, []) for k in ("steps", "tools")},
                                                               ensure_ascii=False))]
            if unchecked:
                raise ValueError(f"{app}/{name}: {len(unchecked)} installed-code candidates still need checking")
        s = tr.setup_feasible(app, d, d / "feasible")
        keep = al["apps"][app]["keep"]
        fig2 = set(s["stories"])
        trajectory_path = d / "trajectory.json"
        trajectory = json.loads(trajectory_path.read_text())
        if set(trajectory["real_order"]) != fig2 or trajectory["n"] != len(fig2):
            raise ValueError(f"{app}: regenerate trajectory.json before publishing the shared population")
        res["apps"][app] = {"stories": {sid: keep[sid] for sid in sorted(fig2)},
                            "trajectory_sha256": sha_file(trajectory_path),
                            "api_support_sha256": {name: sha_file(d / "feasible" / f"{name}.json") for name in
                                                   ("api_support", "api_support_x", "api_support_n")},
                            "measured_not_in_figure2": {sid: keep[sid] for sid in sorted(set(keep) - fig2)},
                            "figure2_dropped": {k: sorted(set(v) & set(keep)) for k, v in s["dropped"].items()}}
        print(app, len(fig2), "shared;", len(set(keep) - fig2), "measured stories Figure 2 does not count")
    SHARED.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
    return res


def report() -> None:
    """Generate the current results without rewriting the historical measurements below them."""
    import contextlib
    import io
    import feasible

    population = json.loads(SHARED.read_text())
    if population["made_from"]["aligned_stories.json"] != sha_file(OUT):
        raise ValueError("shared_stories.json is stale; rebuild it first")
    aligned = json.loads(OUT.read_text())["apps"]
    lines = ["## Figure 2·7 공통 집합으로 다시 센 결과 (2026-12-02)", "",
             "사용자가 정한 공통 집합 규칙(`REQUIREMENTS.md` §평가)을 적용한 현재 결과다. "
             "아래 이전 결과 기록은 집합을 맞추기 전의 수다. Figure 7의 실행·채점과 요청별 지원 추정은 "
             "별도로 갱신하며, 여기서는 공통 story 목록과 Figure 2의 story 수준 추정치를 만든다.", "",
             "| 앱 | 등록 story | 요청·환경 규칙 뒤 | 공통 story | API·state 판정으로 더 빠짐 |",
             "|---|---|---|---|---|"]
    for app in E1_APPS:
        a = aligned[app]
        d = st.app_dir(app)
        trajectory = json.loads((d / "trajectory.json").read_text())
        ids = set(population["apps"][app]["stories"])
        if ids != set(trajectory["real_order"]):
            raise ValueError(f"{app}: shared stories differ from Figure 2")
        lines.append(f"| {st.APPS[app]['name']} | {len(a['registered'])} | {len(a['keep'])} | "
                     f"{len(ids)} | {len(a['keep']) - len(ids)} |")
    lines += ["", "Figure 2에만 있는 Firefly III·Grocy에는 story 문장만으로 판정할 수 있는 "
              "기능 미지원·채점 규칙만 적용했다. 등록 뒤 Figure 2에 새로 들어온 story는 여섯 공통 앱에서 "
              "세지 않는다. wger의 등록 story 25개에는 요청도 제외 기록도 없어 `no_request`로 뺐다.", "",
              "### 제외 규칙의 기록", "",
              "| 앱 | 기능 미지원 | 채점 어려움 | 요청 못 씀 | 요청 없음 | 처음 state 불일치 |",
              "|---|---|---|---|---|---|"]
    for app, a in aligned.items():
        counts = {key: sum(v['why'] == key for v in a['out'].values()) for key in
                  ("framework_rule", "grading_rule", "request_not_written", "no_request", "load_mismatch")}
        lines.append(f"| {st.APPS[app]['name']} | " + " | ".join(str(n) for n in counts.values()) + " |")
    lines += ["", "### Figure 2의 지원 궤적", ""]
    for fn in (feasible.summary, feasible.steps_table):
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            fn()
        lines += [text.getvalue().strip(), ""]
    lines += ["### 설치한 코드에 기댄 API 판정", "",
              "지원된다는 기존 판정 중 설치 코드·장기 실행 감시·콜백 등록 후보를 다시 판정했다. "
              "후보 밖 표본에서 놓친 것을 발견해 필터를 넓힌 뒤 두 번째 검사를 했고, 완료한 검사는 "
             "재개할 때 건너뛴다. Joplin의 두 번째 표본이 새 CLI 명령 모듈 표현을 찾아 "
             "그 표현에 맞는 남은 판정은 추가로 검사했다. 모델은 `claude-opus-5-5`, effort는 `high`다.", "",
              "| 앱 | 가른 판정 | 설치 코드에 기댐 | 그중 호출만으로도 됨 | 지원에서 빠짐 |",
              "|---|---|---|---|---|"]
    for app in st.APPS:
        totals = [0, 0, 0]
        for name in ("api_support", "api_support_x", "api_support_n"):
            r = json.loads((st.app_dir(app) / "feasible" / f"{name}.json").read_text())["installed_rule"]
            if len(r.get("passes", [])) < 2:
                raise ValueError(f"{app}/{name}: expected at least two completed passes")
            for p in r["passes"]:
                totals[0] += p["candidates"] + p["audited"]
                totals[1] += p["installs"]
                totals[2] += p["still_supported"]
        lines.append(f"| {st.APPS[app]['name']} | {totals[0]} | {totals[1]} | {totals[2]} | "
                     f"{totals[1] - totals[2]} |")
    lines += ["", "조건 3의 앱·측정 릴리스·story 예산은 등록 때 그대로다. 평가에서 뺀 story라도 "
              "이미 Built 앱에 구현됐다면 그 story가 더한 state와 함수는 지우지 않는다. "
              "`feasible.py bound`는 전체 구현 목록의 기여를 보존해 공통 집합 위에서 지원을 센다. "
              "새 Figure 2 무작위 순서의 중앙값은 얼린 Built 앱의 지원 수와 같을 필요가 없다.", "",
              "같은 story 집합이어도 두 그림의 지원율이 같아지지는 않는다. Figure 2 빨강은 최신 스키마로 "
              "표시한 API 순서 story의 state와 릴리스의 실제 항목을 합친 개발 모형이다. 예를 들어 "
              "Joplin의 이른 삭제 story가 휴지통 항목을 모형에 더해도 실제 v1.4.10 Ported 앱에는 "
              "휴지통이 없다. 빨강의 이 계산은 이번 작업에서 바꾸지 않았다. Zotero U1-077 등은 "
              "story 전체와 달리 이미 인식이 끝난 항목의 제목을 묻는 요청이므로 실제 API로도 된다. "
              "Figure 7의 요청별 판정은 이 구체적 요청과 얼린 앱을 기준으로 하므로 별도로 보존한다.", "",
              "출처: `inputs/aligned_stories.json`(제외와 이유), "
              "`../story_success/inputs/shared_stories.json`(정확한 SID→CID), "
              "`apps/<app>/api_set/trajectory.json`(Figure 2), "
              "`apps/<app>/api_set/feasible/api_support*.json`(설치 코드 판정과 두 검사 기록)."]
    begin, end = "<!-- aligned:begin -->", "<!-- aligned:end -->"
    path = st.HERE / "results.md"
    original = path.read_text()
    prefix, rest = original.split(begin, 1)
    _, suffix = rest.split(end, 1)
    path.write_text(prefix + begin + "\n" + "\n".join(lines) + "\n" + end + suffix)
    print(f"updated {path}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["rules", "fetch", "build", "record", "shared", "report"])
    ap.add_argument("app", nargs="?")
    ap.add_argument("--src", type=Path)
    a = ap.parse_args()
    if a.step == "rules":
        rules(a.app)
    elif a.step == "fetch":
        fetch(a.src)
    elif a.step == "build":
        build(a.src)
    elif a.step == "record":
        record(a.src)
    elif a.step == "shared":
        shared()
    else:
        report()


if __name__ == "__main__":
    main()
