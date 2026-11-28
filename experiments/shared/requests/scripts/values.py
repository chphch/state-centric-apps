"""Short values: what a request's answer, and each check of a change, is (README.md, "짧은 값").

Code reads an agent's answer and compares values, so no model judges what an answer means. A value has
one of five types:
  number   a count or an amount, in digits; the question fixes what is counted and in which unit
  date     YYYY-MM-DD
  time     HH:MM, 24-hour
  yes_no   "yes" or "no"
  options  one or more of the options the question names, in its words (a list)
An options answer may carry one of two readings of its own:
  yes_no   {"yes": <option>, "no": <option>}: a question that asks which of its two options holds ("is it due
           today, or do I have till later?"), so a bare yes or no also names one of them
  role     {"word": <role word>, "option": <option>}: a question that asks which option is which ("which one is
           going to ping me, and which is just sitting there"); its value is every option, and an answer gives the
           option it says the role of
A check of a change may have None before or after it: there is nothing to answer about yet, or any more.
The grader (../../eval/grade.py) reads answers with this module too (read, target). Standard library only.
"""
import datetime as dt
import math
import re

TYPES = ("number", "date", "time", "yes_no", "options")
ARTICLES = ("a", "an", "the")
MAX_CHECKS = 3
# Words that turn a clause that names a role into one that denies it (rule C of
# ../../../archived/feature_expansion/README.md §채점 고치기).
NEGATIONS = ("not", "no", "never", "won't", "wont", "doesn't", "doesnt", "isn't", "isnt", "don't", "dont")
# The same for an option of a question paired with yes and no, in words() form ("isn't" is "isn t").
DENIALS = {"not", "no", "never", "nothing", "none", "nobody", "nowhere", "neither", "nor", "t", "cannot"}


def words(text: str) -> str:
    """Lowercase words and digits joined by single spaces; every other character separates."""
    return " ".join("".join(c if c.isalnum() else " " for c in str(text).lower()).split())


def option_key(option: str) -> str:
    """An option as it is matched: its words without a leading article."""
    tokens = words(option).split()
    while tokens and tokens[0] in ARTICLES:
        tokens = tokens[1:]
    return " ".join(tokens)


def _inside(part: str, whole: str) -> bool:
    return bool(part) and f" {part} " in f" {whole} "


def _as_list(value) -> list:
    return value if isinstance(value, list) else [value]


def canonical(kind: str, value):
    """A value in the form two values are compared in; None stays None."""
    if value is None:
        return None
    if kind == "number":
        return round(float(value), 2)
    if kind == "date":
        return dt.date.fromisoformat(str(value)).isoformat()
    if kind == "time":
        hour, minute = str(value).split(":")
        return f"{int(hour):02d}:{int(minute):02d}"
    if kind == "yes_no":
        return str(value).strip().lower()
    if kind == "options":
        return frozenset(option_key(v) for v in _as_list(value))
    raise ValueError(f"unknown type {kind!r}")


def same(kind: str, a, b) -> bool:
    return canonical(kind, a) == canonical(kind, b)


def value_problems(kind: str, value, options: list | None = None, allow_none: bool = False) -> list[str]:
    """What is wrong with a value of a type; empty if nothing."""
    if value is None:
        return [] if allow_none else ["the value is missing"]
    if kind == "number":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        return [] if ok else [f"{value!r} is not a number"]
    if kind == "date":
        try:
            ok = isinstance(value, str) and dt.date.fromisoformat(value).isoformat() == value
        except ValueError:
            ok = False
        return [] if ok else [f"{value!r} is not a date as YYYY-MM-DD"]
    if kind == "time":
        m = re.fullmatch(r"(\d{2}):(\d{2})", str(value)) if isinstance(value, str) else None
        ok = bool(m) and int(m.group(1)) < 24 and int(m.group(2)) < 60
        return [] if ok else [f"{value!r} is not a time as HH:MM"]
    if kind == "yes_no":
        return [] if isinstance(value, str) and value.strip().lower() in ("yes", "no") else [f"{value!r} is not yes or no"]
    if kind == "options":
        keys = {option_key(o) for o in options or []}
        given = _as_list(value)
        if not given or not all(isinstance(v, str) for v in given):
            return [f"{value!r} is not a list of options"]
        out = [f"{v!r} is not one of the options" for v in given if option_key(v) not in keys]
        if len({option_key(v) for v in given}) != len(given):
            out.append(f"{value!r} names an option twice")
        return out
    return [f"{kind!r} is not a type ({', '.join(TYPES)})"]


def spec_problems(spec: dict, question: str) -> list[str]:
    """What is wrong with a value's type and options for a question; empty if nothing."""
    kind = spec.get("type")
    if kind not in TYPES:
        return [f"{kind!r} is not a type ({', '.join(TYPES)})"]
    if kind != "options":
        return []
    options = spec.get("options")
    if not isinstance(options, list) or not all(isinstance(o, str) and option_key(o) for o in options):
        return ["options must be a list of the options the question names"]
    keys = [option_key(o) for o in options]
    out = []
    if len(set(keys)) < 2:
        out.append("the question must name at least two different options")
    out += [f"the option {o!r} is not in the question's words" for o, k in zip(options, keys)
            if not _inside(k, words(question))]
    out += [f"the option {a!r} is part of the option {b!r}; options must not contain one another"
            for a, ka in zip(options, keys) for b, kb in zip(options, keys) if ka != kb and _inside(ka, kb)]
    if "yes_no" in spec and "role" in spec:
        out.append("an answer is read by a yes-or-no pairing or by a role, not both")
    pairs = spec.get("yes_no")
    if pairs is not None:
        if not isinstance(pairs, dict) or set(pairs) != {"yes", "no"}:
            out.append("yes_no must pair 'yes' and 'no' with an option each")
        elif len(set(keys)) != 2:
            out.append("a yes-or-no pairing needs exactly two options")
        elif {option_key(str(pairs["yes"])), option_key(str(pairs["no"]))} != set(keys):
            out.append("yes_no must pair 'yes' and 'no' with the two different options")
        elif "value" in spec and len(_as_list(spec["value"])) != 1:
            out.append("a question paired with yes and no has one option as its answer")
    role = spec.get("role")
    if role is not None:
        if not isinstance(role, dict) or not str(role.get("word", "")).strip() or \
                option_key(str(role.get("option", ""))) not in keys:
            out.append("role must give a role word and the option that has the role")
    return out


def request_problems(action: str, request: str, answer, checks) -> list[str]:
    """What is wrong with a request's result for its action ("ask" or a change); empty if nothing."""
    if not isinstance(request, str) or not request.strip():
        return ["the request is empty"]
    if action == "ask":
        if checks:
            return ["a question has an answer, not checks"]
        if not isinstance(answer, dict):
            return ["a question needs an answer: {type, value, options}"]
        out = spec_problems(answer, request)
        return out or value_problems(answer["type"], answer.get("value"), answer.get("options"))
    if answer not in (None, {}):
        return ["a change has checks, not an answer"]
    if not isinstance(checks, list) or not 1 <= len(checks) <= MAX_CHECKS:
        return [f"a change needs one to {MAX_CHECKS} checks"]
    out = []
    for i, c in enumerate(checks, 1):
        if not isinstance(c, dict) or not str(c.get("question", "")).strip():
            out.append(f"check {i} has no question")
            continue
        found = spec_problems(c, c["question"])
        if not found:
            for when in ("before", "after"):
                found += [f"{when}: {p}" for p in value_problems(c["type"], c.get(when), c.get("options"),
                                                                 allow_none=True)]
        out += [f"check {i}: {p}" for p in found]
    if not out and all(same(c["type"], c.get("before"), c.get("after")) for c in checks):
        out.append("no check's answer differs between before and after the change")
    return out


def read_answer(kind: str, answer, options: list | None = None):
    """The value an agent's answer gives, in canonical form, or None if it does not give exactly one."""
    if answer is None:
        return None
    text = ", ".join(map(str, answer)) if isinstance(answer, list) else str(answer)
    if kind == "number":
        found = {round(float(n), 2) for n in re.findall(r"(?<![\d.])-?\d+(?:\.\d+)?",
                                                        re.sub(r"(?<=\d),(?=\d{3}\b)", "", text))}
        return found.pop() if len(found) == 1 else None
    if kind == "date":
        found = set()
        for y, m, d in re.findall(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
            try:
                found.add(dt.date(int(y), int(m), int(d)).isoformat())
            except ValueError:
                return None
        return found.pop() if len(found) == 1 else None
    if kind == "time":
        found = set()
        for h, m, half in re.findall(r"\b(\d{1,2}):(\d{2})(?:\s*([ap])\.?m\b\.?)?", text, flags=re.IGNORECASE):
            hour, minute = int(h), int(m)
            if half:
                if not 1 <= hour <= 12:
                    return None
                hour = hour % 12 + (12 if half.lower() == "p" else 0)
            if hour > 23 or minute > 59:
                return None
            found.add(f"{hour:02d}:{minute:02d}")
        return found.pop() if len(found) == 1 else None
    if kind == "yes_no":
        first = words(text).split()[:1]
        return first[0] if first and first[0] in ("yes", "no") else None
    if kind == "options":
        found = frozenset(k for k in {option_key(o) for o in options or []} if _inside(k, words(text)))
        return found or None
    raise ValueError(f"unknown type {kind!r}")


def _text(answer) -> str:
    return ", ".join(map(str, answer)) if isinstance(answer, list) else str(answer)


def _role_option(text: str, options: list, role: dict):
    """The option the answer gives the role: the first clause that says the role and does not deny it decides, as
    the set of the one option it names; None when no clause says the role or that clause names no option or both.
    (Rule C of ../../../archived/feature_expansion/README.md §채점 고치기, which its strict_count.py first applied.)"""
    keys = {option_key(o) for o in options}
    for clause in re.split(r"[,;\n]|\band\b|\bwhile\b|\bbut\b", text, flags=re.IGNORECASE):
        w = words(clause)
        if str(role["word"]).lower() not in w or any(n in w.split() for n in NEGATIONS):
            continue
        named = frozenset(k for k in keys if _inside(k, w))
        return named if len(named) == 1 else None
    return None


def _denied(text: str, key: str) -> bool:
    """Whether a clause of the answer that names an option also holds a word that denies (not, no, n't, never,
    nothing, ...), outside the option's own words: "there's no actual reminder" names "an actual reminder"."""
    for clause in re.split(r"[,;.!?\n]|\band\b|\bbut\b|\bwhile\b", text, flags=re.IGNORECASE):
        w = f" {words(clause)} "
        if f" {key} " in w and set(w.replace(f" {key} ", " ").split()) & DENIALS:
            return True
    return False


def read(spec: dict, answer):
    """The value an agent's answer gives for a question's answer spec (type, options and the reading the options
    carry), in canonical form, or None when code cannot read it as one value. An options answer paired with yes
    and no reads a bare yes or no as its option, and reads as no value an answer whose yes or no and named option
    disagree, that names both options, or that names one in a clause that denies it; a role question reads the
    option the answer gives the role (_role_option)."""
    if answer is None:
        return None
    kind, options = spec["type"], spec.get("options")
    if kind == "options" and spec.get("role"):
        return _role_option(_text(answer), options or [], spec["role"])
    got = read_answer(kind, answer, options)
    if kind != "options" or not spec.get("yes_no"):
        return got
    first = words(_text(answer)).split()[:1]
    said = option_key(spec["yes_no"][first[0]]) if first and first[0] in ("yes", "no") else None
    if got is None:
        return frozenset({said}) if said else None
    if len(got) == 1 and not _denied(_text(answer), next(iter(got))):
        return got if said is None or said in got else None
    return None


def target(spec: dict):
    """What an answer must give, in canonical form: the value, or for a role question the option with the role."""
    if spec["type"] == "options" and spec.get("role"):
        return canonical("options", [spec["role"]["option"]])
    return canonical(spec["type"], spec["value"])


def form_text(spec: dict) -> str:
    """An answer spec's form in words, for a reader who must read an answer as one value of it."""
    kind = spec["type"]
    if kind != "options":
        return {"number": "one number", "date": "one date (YYYY-MM-DD)", "time": "one time of day (HH:MM, 24-hour)",
                "yes_no": "yes or no"}[kind]
    names = "; ".join(f"'{o}'" for o in spec.get("options") or [])
    if spec.get("role"):
        return (f"the one option among {names} that the answer says is the one that {spec['role']['word']}s — the "
                "question asks which option is which")
    if spec.get("yes_no"):
        p = spec["yes_no"]
        return (f"one of the two options {names}; a bare yes means '{p['yes']}' and a bare no means '{p['no']}'")
    return f"the options it names among {names} (one or more)"


def from_rows(kind: str, rows: list, options: list | None = None):
    """The value a check's SELECT gives, in canonical form: the first column of its one row (of each row,
    for options); None when it gives no row or NULL. Raises ValueError when the rows are not such a value."""
    cells = [next(iter(r.values()), None) if isinstance(r, dict) else r[0] for r in rows]
    if kind == "options":
        found = {option_key(c) for c in cells if c is not None}
        unknown = found - {option_key(o) for o in options or []}
        if unknown:
            raise ValueError(f"{sorted(unknown)} are not among the options")
        return frozenset(found) or None
    if len(cells) > 1:
        raise ValueError(f"{len(cells)} rows, not one value")
    cell = cells[0] if cells else None
    if cell is None:
        return None
    if kind == "yes_no" and isinstance(cell, (int, float)) and not isinstance(cell, bool):
        cell = "yes" if cell else "no"
    if kind == "number" and isinstance(cell, str):
        cell = float(cell)
    wrong = value_problems(kind, cell, options)
    if wrong:
        raise ValueError("; ".join(wrong))
    return canonical(kind, cell)


def shown(kind: str, value) -> str:
    """A value as a person reads it."""
    if value is None:
        return "none"
    if kind == "options":
        return " and ".join(_as_list(value))
    return str(value)


def expected_text(request: dict) -> str:
    """A request's expected result in words, for prompts and pages."""
    if request.get("answer"):
        a = request["answer"]
        return f"The answer is {shown(a['type'], a['value'])} ({a['type']})."
    return "\n".join(f"After the change, \"{c['question']}\" is answered {shown(c['type'], c['after'])} "
                     f"(now {shown(c['type'], c['before'])})." for c in request.get("checks") or [])
