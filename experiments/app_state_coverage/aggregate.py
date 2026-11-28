"""Compare the two classification passes and compute the shares for the scope of the paper's design goals (Section 3.1).

Usage:
    python3 aggregate.py compare   # agreement + disagreements.tsv for the third check
    python3 aggregate.py final     # final.tsv + the numbers, once adjudicated.tsv exists

Rules for the labels are in README.md (section on 판정). Zone 1 = R or W:
the call only reads or changes stored records. N is not counted.
"""
import collections
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABELS = ['N', 'U', 'R', 'W', 'E', 'X', 'C']
KINDS = ['records', 'device', 'playback', 'comms', 'outside', 'other']


def read_tsv(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def key(row):
    return (int(row['row_idx']), row['repo'].strip(), row['function'].strip())


def load_pass(prefix):
    """Merge passes/<prefix>*.tsv; fail loudly on gaps or duplicates."""
    wanted = {key(r) for r in read_tsv(HERE / 'functions.tsv')}
    got = {}
    for path in sorted((HERE / 'passes').glob(f'{prefix}*.tsv')):
        for r in read_tsv(path):
            k = key(r)
            if k in got:
                sys.exit(f'{prefix}: duplicate row {k} in {path.name}')
            if r['label'].strip() not in LABELS:
                sys.exit(f'{prefix}: bad label {r["label"]!r} for {k}')
            got[k] = r
    missing = wanted - set(got)
    extra = set(got) - wanted
    if missing or extra:
        sys.exit(f'{prefix}: {len(missing)} missing, {len(extra)} extra; '
                 f'e.g. {sorted(missing)[:3]} {sorted(extra)[:3]}')
    return got


def kappa(pairs):
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    ca = collections.Counter(a for a, _ in pairs)
    cb = collections.Counter(b for _, b in pairs)
    pe = sum(ca[x] * cb[x] for x in set(ca) | set(cb)) / (n * n)
    return po, (po - pe) / (1 - pe) if pe < 1 else 1.0


def app_kinds(rows):
    kinds = collections.defaultdict(set)
    for (_, repo, _), r in rows.items():
        kinds[repo].add(r['app_kind'].strip())
    return kinds


def compare():
    a, b = load_pass('a'), load_pass('b')
    keys = sorted(a)
    po7, k7 = kappa([(a[k]['label'], b[k]['label']) for k in keys])
    zone = lambda lab: 'in' if lab in 'RW' else ('N' if lab == 'N' else 'out')
    po2, k2 = kappa([(zone(a[k]['label']), zone(b[k]['label'])) for k in keys])
    ka, kb = app_kinds(a), app_kinds(b)
    kind_split = sorted(repo for repo in ka if ka[repo] != kb[repo] or len(ka[repo]) > 1)
    out = HERE / 'disagreements.tsv'
    with open(out, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow(['row_idx', 'repo', 'function', 'what', 'a_label', 'a_reason', 'a_evidence',
                    'b_label', 'b_reason', 'b_evidence'])
        n_label = 0
        for k in keys:
            if a[k]['label'] != b[k]['label']:
                n_label += 1
                w.writerow([*k, 'label', a[k]['label'], a[k]['reason'], a[k]['evidence'],
                            b[k]['label'], b[k]['reason'], b[k]['evidence']])
        for repo in kind_split:
            idx = next(k[0] for k in keys if k[1] == repo)
            w.writerow([idx, repo, '', 'app_kind', '/'.join(sorted(ka[repo])), '', '',
                        '/'.join(sorted(kb[repo])), '', ''])
    print(f'functions {len(keys)}: 7-label agreement {po7:.3f}, kappa {k7:.3f}; '
          f'in-zone agreement {po2:.3f}, kappa {k2:.3f}')
    print(f'label disagreements {n_label}; app-kind disagreements {len(kind_split)} -> {out.name}')
    json.dump({'functions': len(keys), 'agree7': po7, 'kappa7': k7, 'agree_zone': po2,
               'kappa_zone': k2, 'label_disagreements': n_label,
               'kind_disagreements': len(kind_split)},
              open(HERE / 'agreement.json', 'w'), indent=1)


def final():
    a, b = load_pass('a'), load_pass('b')
    adj = {}
    adj_kind = {}
    for r in read_tsv(HERE / 'adjudicated.tsv'):
        if r['what'] == 'app_kind':
            adj_kind[r['repo'].strip()] = r['final'].strip()
        else:
            adj[key(r)] = r
    ka, kb = app_kinds(a), app_kinds(b)
    kind = {}
    for repo in ka:
        if repo in adj_kind:
            kind[repo] = adj_kind[repo]
        elif ka[repo] == kb[repo] and len(ka[repo]) == 1:
            kind[repo] = next(iter(ka[repo]))
        else:
            sys.exit(f'no adjudicated app_kind for {repo}')
    rows = []
    for k in sorted(a):
        # The third check also re-reads rows the passes agreed on when a rule
        # added after them applies (README, 절차), so its verdict always wins.
        if k in adj:
            src, lab = adj[k], adj[k]['final'].strip()
            se, xa, how = adj[k]['side_effect'], adj[k]['cross_app'], 'adjudicated'
        elif a[k]['label'] == b[k]['label']:
            src, lab = a[k], a[k]['label']
            se = 'yes' if 'yes' in (a[k]['side_effect'], b[k]['side_effect']) else 'no'
            xa = 'yes' if 'yes' in (a[k]['cross_app'], b[k]['cross_app']) else 'no'
            how = 'agreed'
        else:
            sys.exit(f'no adjudicated label for {k}')
        if lab not in LABELS:
            sys.exit(f'bad final label {lab!r} for {k}')
        rows.append({'row_idx': k[0], 'repo': k[1], 'function': k[2], 'label': lab,
                     'side_effect': se, 'cross_app': xa, 'app_kind': kind[k[1]], 'how': how,
                     'evidence': src.get('evidence', ''), 'reason': src.get('reason', '')})
    with open(HERE / 'final.tsv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter='\t', lineterminator='\n')
        w.writeheader()
        w.writerows(rows)

    counted = [r for r in rows if r['label'] != 'N']
    apps = collections.defaultdict(list)
    for r in counted:
        apps[r['repo']].append(r)
    share = lambda rs: sum(r['label'] in 'RW' for r in rs) / len(rs)
    res = {'functions_listed': len(rows), 'not_counted': len(rows) - len(counted),
           'functions': len(counted), 'apps': len(apps),
           'labels': dict(collections.Counter(r['label'] for r in counted)),
           'zone1_share': share(counted),
           'w_side_effect': sum(r['label'] == 'W' and r['side_effect'] == 'yes' for r in counted),
           'cross_app': sum(r['cross_app'] == 'yes' and r['label'] in 'RW' for r in counted),
           'by_kind': {}}
    for kd in KINDS:
        ar = {app: rs for app, rs in apps.items() if kind[app] == kd}
        fr = [r for rs in ar.values() for r in rs]
        if not fr:
            continue
        c = collections.Counter(r['label'] for r in fr)
        res['by_kind'][kd] = {
            'apps': len(ar), 'functions': len(fr), 'zone1_share': share(fr),
            'labels': dict(c),
            'apps_zone1_at_least_80': sum(share(rs) >= 0.8 for rs in ar.values()),
            'mean_app_zone1_share': sum(share(rs) for rs in ar.values()) / len(ar)}
    json.dump(res, open(HERE / 'results.json', 'w'), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    {'compare': compare, 'final': final}[sys.argv[1]]()
