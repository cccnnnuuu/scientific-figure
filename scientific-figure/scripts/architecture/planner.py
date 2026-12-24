"""Rank compatible compositions before drawing. Examples influence layout, never operators."""
import json
from pathlib import Path

PATTERNS = json.loads((Path(__file__).resolve().parents[2]/'assets'/'layout_patterns.json').read_text(encoding='utf8'))
COLORS = ['#2269A4', '#C2692B', '#0A8375', '#8456A2', '#B0325A']
WIDTH = 1800


def plan(spec, layout='auto', references=()):
    """Use the order of the declared streams for concatenation and their color identities."""
    if layout != 'auto' and layout not in PATTERNS:
        raise ValueError('Unknown layout '+layout)
    branches = spec['branches']
    n = len(branches)
    if not 1 <= n <= len(COLORS):
        raise ValueError('Automatic layouts support 1–5 branches. Split larger networks into panels.')
    study = spec.get('study', {})
    refs = list(references)
    ranked, rejected = [], {}
    for name, cfg in PATTERNS.items():
        why = []
        if n < cfg['minimum_branches']:
            why.append('too few branches')
        if name == 'backbone' and n > 4:
            why.append('more than four columns')
        missing = [k for k in cfg.get('requires', [])
                   if not isinstance(study.get(k), list) or not study[k]
                   or not all(isinstance(v,str) and v.strip() for v in study[k])]
        if missing:
            why.append('missing study fields: ' + ', '.join(missing))
        if why:
            rejected[name] = why
            continue
        score = {'branches': 6, 'backbone': 4, 'bands': 2}[name]
        matches = [r for r in refs if r in cfg['references']]
        if matches:
            score += 10 + 1/(refs.index(matches[0])+1)
        if spec.get('purpose') == 'workflow' and name == 'bands':
            score += 6
        if spec.get('purpose') == 'encoder' and name == 'backbone':
            score += 5
        ranked.append(dict(name=name,matched=matches,priority=score))
    ranked.sort(key=lambda c:-c['priority'])
    if layout in rejected:
        raise ValueError(layout+': '+' / '.join(rejected[layout]))
    if not ranked:
        raise ValueError('No compatible automatic layout')
    return dict(layout=ranked[0]['name'] if layout=='auto' else layout,
                candidates=ranked,rejected=rejected,references=refs,
                colors={b['id']:COLORS[i] for i,b in enumerate(branches)})


def flow(spec):
    """Logical edges stay independent of fragment lines, attention insets and panel borders."""
    edges=[]
    for b in spec['branches']:
        ids=[n['id'] for n in b['nodes']]
        edges.extend([a,b] for a,b in zip(ids,ids[1:]))
    if spec['head']:
        edges.extend([b['nodes'][-1]['id'],spec['head'][0]['id']] for b in spec['branches'])
        ids=[n['id'] for n in spec['head']]
        edges.extend([a,b] for a,b in zip(ids,ids[1:]))
    return edges


def distribute(weights, space, gap, minimum):
    spare=space-gap*(len(weights)-1)-len(weights)*minimum
    if spare < 0:
        raise ValueError('Insufficient space for this many distinct operators. Use a detail panel.')
    return [minimum+spare*w/sum(weights) for w in weights]
