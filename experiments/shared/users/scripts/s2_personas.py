"""Step 2 (README.md): write one profile card per persona, one after another, showing the cards
already written so each new person differs (Elicitron's sequential generation).

    python3 s2_personas.py            # resumes: skips personas that already have a card

Reads data/design.json, appends to data/personas.jsonl. The app category (../../categories/, chosen by
DATAACT_CATEGORY, default todo) gives what the study is about, one attribute line per persona axis, and what the
card's week, household and habit cover; data/ is its users folder.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "requests" / "scripts"))  # common, needs
from common import CATEGORY, USERS, append_jsonl, claude, fill, load_json, parse_json, read_jsonl  # noqa: E402

# One line per persona axis, filled from design.json; the tool-habit axis shows its type's description.
ATTRIBUTES = "\n".join(f"- {label}: {{{'habit_desc' if axis == 'habit' else axis}}}"
                       for axis, label, _ in CATEGORY.AXES)
PROMPT = fill("""We are writing short profiles of everyday people for a study of ${PROFILE_STUDY}. Write one profile.

This person must have these attributes:
${attributes}{lead}

Profiles already written (make this one clearly a different person: different name, background, routines and current concerns):
{previous}

Write the profile as a JSON object with these keys:
"name": first and last name,
"age": a number,
"occupation": one line,
"week": 2-4 sentences on the shape of a normal week: work or study hours, fixed commitments, ${WEEK_ROUTINE},
"household": 1-3 sentences: who they live with and ${HOUSEHOLD_SPLIT},
"habit": 2-3 sentences: ${HABIT_NOTES},
"current": a list of 2-3 short sentences: what is going on in their life over the coming weeks,
"voice": one sentence on how they talk.
Do not name any app, product or brand of software.
Answer with the JSON object only.""", attributes=ATTRIBUTES)


def summary(card: dict) -> str:
    return (f"- {card['name']}, {card['age']}, {card['occupation']}; {card['household']} "
            f"Current: {' '.join(card['current'])}")


def main() -> None:
    design = load_json(USERS / "design.json")
    out = USERS / "personas.jsonl"
    done = {r["pid"]: r for r in read_jsonl(out)}
    for p in design["personas"]:
        if p["pid"] in done:
            continue
        previous = "\n".join(summary(r["card"]) for r in done.values()) or "(none yet)"
        lead = f"\n- Something extreme about them: {p['lead_trait']}" if p.get("lead_trait") else ""
        prompt = PROMPT.format(lead=lead, previous=previous, **p)
        for attempt in range(3):
            text, meta = claude(prompt)
            try:
                card = parse_json(text)
                missing = {"name", "age", "occupation", "week", "household", "habit", "current",
                           "voice"} - set(card)
                if missing:
                    raise ValueError(f"missing {missing}")
                break
            except (ValueError, json.JSONDecodeError) as e:
                print(p["pid"], "retry", attempt, e)
        else:
            raise SystemExit(f"{p['pid']}: no valid card")
        row = {"pid": p["pid"], "card": card, "meta": meta}
        append_jsonl(out, row)
        done[p["pid"]] = row
        print(p["pid"], card["name"], card["age"], "|", card["occupation"], flush=True)


if __name__ == "__main__":
    main()
