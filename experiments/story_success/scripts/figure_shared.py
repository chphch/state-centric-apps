"""Write Figure 7's data from figure7_counts.json (scripts/shared_counts.py) and Figure 2's ticks (figure2_ticks.py).

    python3 scripts/figure_shared.py && python3 ../../scripts/figures/fig_eval_stories.py

Bars are the completed shares on the shared stories; ticks follow REQUIREMENTS.md (the Figure 7 line): Original and
Ported from Figure 2's support sets on the evaluated shared stories, Built the plotted random-order median.
"""
import hashlib
import json
from pathlib import Path
import sys

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base / 'scripts'))
import figure2_ticks

shared_file = base / 'inputs/shared_stories.json'
shared = json.loads(shared_file.read_text())['apps']
counts = json.loads((base / 'figure7_counts.json').read_text())
path = base.parents[1] / 'scripts/figures/data/story_success.json'
data = json.loads(path.read_text())
data['date'] = '20261203'
data['note'] = ('Verified complete-condition grades on the shared story populations, except Immich, which retains '
                'the earlier measured population until its remaining agent runs and grading finish.')
data['analysis'] = 'shared_stories_with_immich_sample'
data['source_sha256']['shared_stories.json'] = hashlib.sha256(shared_file.read_bytes()).hexdigest()
for app in data['apps']:
    name = app['key']
    values = counts[name]
    app['grade_source_sha256'] = values['hashes']
    if name == 'immich':
        if values['n'] != app['n']:
            raise ValueError('immich: the earlier evaluated sample changed size')
        n = app['n']
    else:
        app['n'] = n = values['n']
        app['shared_stories'] = shared[name]['stories']
    for field in ('bound', 'bound_confirmed', 'bound_undecided', 'interval', 'figure2_reference', 'analysis_left_out'):
        app.pop(field, None)
    for index, key in enumerate(('api', 'same', 'random')):
        app['completed'][key] = values['completed'][index]
        app['success'][key] = app['completed'][key] / n
        app['graded'][key] = n
    data['success_aggregate_sha256'].pop(name, None)
data = figure2_ticks.with_sources(data)
path.write_text(json.dumps(data, indent=1) + '\n')