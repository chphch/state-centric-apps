"""Figure 7's counts on the shared story population, from the final graded folders (run on casablanca).

    python3 -I scripts/shared_counts.py > figure7_counts.json

For each app and condition: the stories completed among shared_stories.json's stories (Immich: the kept stories
of its earlier evaluated sample until its full grading is in), the successes outside Figure 2's support sets, the
code-only and reader counts, and the paired counts the evaluation text quotes (Ported losses and gains, Built gains,
those classified no_place, Built failures with a cause other than no_place). Every grade file read is hashed.
Grades: runs/<app>-<cond>-<date>/grades.jsonl after the place reader (story_grade.py place); ListenBrainz
condition 1 is the old and new cohorts; causes from the same folders.
"""
import json
import hashlib
import os
from pathlib import Path

root = Path(os.environ['STORY_SUCCESS_OUT'])
runs = root / 'runs'
shared = json.loads(Path('inputs/shared_stories.json').read_text())['apps']
support = json.loads(Path('inputs/figure2_bound.json').read_text())['apps']
budgets = json.loads(Path('inputs/median_order.json').read_text())['apps']
output = {}
for app, entry in shared.items():
    mapping = {cid: sid for sid, cid in entry['stories'].items()}
    if app == 'immich':
        kept = set(json.loads(Path('inputs/feasibility_population.json').read_text())['apps'][app]['kept'])
        mapping = {row['cid']: row['sid'] for row in map(json.loads, (root / app / 'requests/request_set.jsonl').read_text().splitlines()) if row['sid'] in kept and not row.get('excluded')}
    date = '20261202' if app in ('listenbrainz', 'wger') else '20261201'
    counts, outside, hashes = [], [], {}
    codes, reads, successes, causes = [], [], [], []
    for cond, key in zip(('c1', 'c2', 'c3'), ('api', 'same', 'random')):
        folder = runs / f'{app}-{cond}-{date}'
        paths = [folder / 'grades.jsonl']
        if app == 'listenbrainz' and cond == 'c1':
            paths = [Path(f'{folder}{suffix}') / 'grades.jsonl' for suffix in ('old', 'new')]
        causes.append({mapping[row['cid']]: row['final']
                       for row in map(json.loads, (folder / 'causes.jsonl').read_text().splitlines())
                       if row['cid'] in mapping})
        seen, success = set(), set()
        code_only = readers = 0
        for file in paths:
            hashes[str(file.relative_to(runs))] = hashlib.sha256(file.read_bytes()).hexdigest()
            for row in map(json.loads, file.read_text().splitlines()):
                cid = row['cid']
                if cid not in mapping:
                    continue
                if cid in seen or row['seed'] != 100 or row['sid'] != mapping[cid] or row['decided_by'] == 'pending':
                    raise ValueError(f'{file}: invalid grade {cid}')
                seen.add(cid)
                code_only += row['code_verdict'] == 'correct'
                readers += row['decided_by'] != 'code'
                if row['verdict'] == 'correct':
                    success.add(row['sid'])
        if seen != mapping.keys():
            raise ValueError(f'{app}/{cond}: missing shared grades: {mapping.keys() - seen}')
        counts.append(len(success))
        successes.append(success)
        outside.append(len(success - set(support[app]['sets'][key])))
        codes.append(code_only)
        reads.append(readers)
    api, ported, built = successes
    unsupported = (built - api) - set(support[app]['sets']['api'])
    no_place = {sid for sid in built - api if causes[0][sid] == 'no_place'}
    failed = set(mapping.values()) - built
    failures_with_state = sum(causes[2][sid] not in ('no_place', 'disputed') for sid in failed)
    output[app] = {'n': len(mapping), 'completed': counts, 'outside': outside, 'hashes': hashes,
                   'code_only': codes, 'readers': reads, 'ported_losses': len(api - ported),
                   'ported_gains': len(ported - api), 'ported_gains_outside': len((ported - api) - set(support[app]['sets']['api'])),
                   'built_gains': len(built - api), 'built_gains_outside': len(unsupported),
                   'built_gains_no_place': len(no_place), 'no_place_not_built_from': len(no_place - set(budgets[app]['stories'])),
                   'built_failed_with_state': failures_with_state}
print(json.dumps(output))