#!/usr/bin/env python3
"""Mechanical fit of the committed 3U files: front board, core board and panel. Standard library only.

    python3 hardware/tzdm-minmax-3u/test/fit.py [--mutate] [--report]

Positions are read back from the .kicad_pcb files, not from the layouts. Every limit below is a calculation from drawings,
maximum part heights and project trial values; none of it is fit proof.
"""
from __future__ import annotations

import argparse
import copy
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CAD = HERE.parent / 'cad'
sys.path[:0] = [str(CAD), str(HERE.parents[1] / 'shared/gen')]
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402
import spec  # noqa: E402
from core import child, children, parse  # noqa: E402

ORIGIN = 100.0          # board_tools.ORIGIN, which needs pcbnew to import
BODY_TOL = G.P['tolerance']
AXIS_ERR = 0.10         # jack or card placement error, as used for tzdm-ao
ROUTE_TOL = 0.20        # routed board edge
BORE_TOL = 0.10
CARD_MAX_H = 110.0
EDGE_COPPER = 0.30
HOLE_TO_HOLE = 0.45
SCREW_HEAD_D = 6.0      # trial M3 oval head
PLUG_D, PLUG_D_WIDE = 8.0, 10.0  # trial plug barrels; only the first is a limit
PLUG_ALLOW = 0.6        # combined barrel diameter and position allowance, as used for tzdm-ao
WEB_MIN = 1.0           # trial panel material beside a hole
SLOT_WEB_MIN = 0.5      # trial panel material between a screw slot and the panel side
PANEL_T_TOL = 0.10      # relative
NUT_TOL = 0.10
SPARE_THREAD_MIN = 0.3  # trial: the whole nut is on the thread, with some thread left
SLOT = L.HP * L.HP_PITCH  # 10.16
SLOT_SIDE = (SLOT - L.PANEL_W) / 2  # half of the gap to the next panel
SOCKET_TOL = 0.075      # half of the +/-0.15 on the socket width
SOLDER_GAP = 0.4        # trial room around the solder joints of the jacks
COPPER_GAP = 0.20       # trial room between the copper of a spacer or plug and a jack pad
PART_GAP = 1.0          # trial room between a part of one board and a part of the other
LINE_TOL = 0.20         # position of a plug against its socket: two placements of 0.10
ENGAGE_MIN = 3.0        # trial: pin inside a socket, screw inside a spacer
# Heights in the stack: spacer, plug insulator, socket insulator, plug pins. From the drawings, added as root sum of squares.
SPACER_TOL, PLUG_TOL, HOUSING_TOL, PIN_TOL = 0.13, 0.20, 0.15, 0.20
DECOUPLING_MAX = 4.0    # trial: 100 nF capacitor to its supply pin
NEAR_MAX = 6.0          # trial: compensation capacitor to its op amp section; the simulation counts the tracks themselves
CORE_CAD = HERE.parents[1] / spec.CORE / 'cad'
MATED = {frozenset(pair) for k in (1, 2, 3, 4) for pair in ((f'P{k}', f'core.P{k}'), (f'M{k}', f'S{k}'))}


def _rect(tree):
    xs, ys = [], []
    for s in children(tree, 'gr_line'):
        if child(s, 'layer')[1] == 'Edge.Cuts':
            for p in (child(s, 'start'), child(s, 'end')):
                xs.append(float(p[1]) - ORIGIN)
                ys.append(float(p[2]) - ORIGIN)
    return ('rect', min(xs), min(ys), max(xs), max(ys))


def _parts(tree):
    out = {}
    for fp in children(tree, 'footprint'):
        name = {p[1]: p[2] for p in children(fp, 'property')}
        at = [float(v) for v in child(fp, 'at')[1:]]
        ref = name['Reference']
        out[ref] = dict(ref=ref, x=at[0] - ORIGIN, y=at[1] - ORIGIN, rot=(at + [0.0])[2], value=name['Value'], mpn=name.get('MPN', ''),
                        rear=child(fp, 'layer')[1] == 'B.Cu', footprint=fp[1].split(':')[-1],
                        drill=[float(child(p, 'drill')[1]) for p in children(fp, 'pad') if child(p, 'drill') and child(p, 'drill')[1] != 'oval'],
                        slot=[tuple(map(float, child(p, 'drill')[2:4])) for p in children(fp, 'pad') if child(p, 'drill') and child(p, 'drill')[1] == 'oval'])
    return out


def _copper(tree) -> list[tuple[str, str, tuple, tuple, float]]:
    """(net, layer, start, end, width) of every track and via."""
    out = []
    for kind in ('segment', 'via'):
        for t in children(tree, kind):
            ends = [tuple(float(v) - ORIGIN for v in child(t, k)[1:]) for k in (('start', 'end') if kind == 'segment' else ('at', 'at'))]
            size = float(child(t, 'width' if kind == 'segment' else 'size')[1])
            out += [(child(t, 'net')[1], layer, *ends, size) for layer in ([child(t, 'layer')[1]] if kind == 'segment' else ['F.Cu', 'B.Cu'])]
    return out


def read() -> dict:
    """Everything the checks need, from the three board files."""
    files = (CAD / f'{L.VARIANT}.kicad_pcb', CAD / f'{L.VARIANT}-panel.kicad_pcb', CORE_CAD / f'{spec.CORE}.kicad_pcb')
    board, panel, core = (parse(f.read_text()) for f in files)
    thickness = lambda t: float(child(child(t, 'general'), 'thickness')[1])
    holes, parts, behind = _parts(panel), _parts(board), _parts(core)
    return dict(card=_rect(board), core=_rect(core), face=_rect(panel), card_t=thickness(board), core_t=thickness(core), panel_t=thickness(panel),
                gap=G.SP['spacer']['length'], copper=_copper(core),
                parts={r: p for r, p in parts.items() if p['mpn'] != 'HYCW-PJ301CM-146B'},
                behind={r: p for r, p in behind.items() if p['mpn']},
                screws={f'S{r[1:]}': (p['x'], p['y'], p['drill'][0]) for r, p in behind.items() if r.startswith('H')},
                jacks={r: (p['x'], p['y'], p['rot']) for r, p in parts.items() if p['mpn'] == 'HYCW-PJ301CM-146B'},
                bores={p['value']: (p['x'], p['y'], p['drill'][0]) for r, p in holes.items() if r.startswith('B')},
                fix={r: (round(p['x'], 3), round(p['y'], 3), *p['slot'][0]) for r, p in holes.items() if r.startswith('H')})


def inside(shape, rect) -> float:
    """Smallest distance from a shape to the inside of a rectangle; negative when it sticks out."""
    if shape[0] == 'circle':
        r = shape[3] / 2
        shape = ('rect', shape[1] - r, shape[2] - r, shape[1] + r, shape[2] + r)
    return min(shape[1] - rect[1], shape[2] - rect[2], rect[3] - shape[3], rect[4] - shape[4])


def solids(d: dict) -> list[dict]:
    """Every body, terminal, screw and cable envelope of the module in the frame of the front board."""
    jacks = [dict(ref=r, x=x, y=y, rot=rot, rear=False, mpn='HYCW-PJ301CM-146B', footprint=spec.JACK_FP) for r, (x, y, rot) in d['jacks'].items()]
    front = [f for p in [*jacks, *d['parts'].values()] for f in G.placed_features(p, d['card_t'], d['panel_t'])]
    core = [f for p in d['behind'].values() for f in G.lifted(G.placed_features(p, d['core_t']), -d['card_t'] - d['gap'], 'core.', 'core')]
    return front + core + G.stack_screws({r: at[:2] for r, at in d['screws'].items()}, d['card_t'], d['gap'])


def pad(p: dict, name: str):
    return G.place(G.pad_shape(name, p['footprint']), p['x'], p['y'], p['rot'], p['rear'])


def middle(shape) -> tuple[float, float]:
    return (shape[1], shape[2]) if shape[0] == 'circle' else ((shape[1] + shape[3]) / 2, (shape[2] + shape[4]) / 2)


def measure(d: dict) -> list[tuple[str, float, float, str]]:
    """(check, nominal, what is left after the allowance, meaning of the allowance). Left over below 0 fails."""
    rows = []

    def row(name, nominal, allowance, why):
        rows.append((name, round(nominal, 3) + 0.0, round(nominal - allowance, 3) + 0.0, why))

    jacks = sorted(d['jacks'].items(), key=lambda kv: kv[1][1])
    part = {r: {f['name']: G.place(f['shape'], *j) for f in G.features()} for r, j in jacks}
    copper = {r: {p: G.place(G.pad_shape(p), *j) for p in G.pads()} for r, j in jacks}
    pairs = [(a, b) for a, _ in jacks for b, _ in jacks if a != b]
    holes = lambda r: [s for n, s in part[r].items() if n.startswith('terminal')]
    near = lambda f: min(f(a, b) for a, b in pairs)
    row('jack body to the next jack body', near(lambda a, b: G.clearance(part[a]['body'], part[b]['body'])),
        2 * BODY_TOL + 2 * AXIS_ERR, 'body 0.15 and position 0.10, both jacks')
    row('jack body to the next jack pad copper', near(lambda a, b: min(G.clearance(part[a]['body'], c) for c in copper[b].values())),
        BODY_TOL + AXIS_ERR, 'body 0.15, position 0.10')
    row('jack body to the next jack terminals', near(lambda a, b: min(
        G.clearance(part[a]['body'], s) for s in holes(b))),
        BODY_TOL + AXIS_ERR, 'body 0.15, position 0.10')
    row('terminal hole to the next jack terminal hole', near(lambda a, b: min(G.clearance(s, t) for s in holes(a) for t in holes(b))),
        HOLE_TO_HOLE, 'hole to hole 0.45')
    row('jack body to the next sleeve tab', near(lambda a, b: G.clearance(part[a]['body'], part[b]['sleeve-tab'])),
        2 * BODY_TOL + 2 * AXIS_ERR, 'body 0.15 and position 0.10, both jacks')

    card, face = d['card'], d['face']
    row('pad copper to the card edge', min(inside(c, card) for r in copper for c in copper[r].values()), EDGE_COPPER, 'copper to edge 0.30')
    row('jack body to the card end', min(min(b['body'][2] - card[2], card[4] - b['body'][4]) for b in part.values()),
        BODY_TOL, 'body 0.15')
    row('card height below 110', CARD_MAX_H - max(c[4] - c[2] for c in (card, d['core'])), ROUTE_TOL, 'routed edge 0.20')
    sides = lambda s: min(s[1] - face[1], face[3] - s[3])
    row('cards inside the 10.16 slot', min(sides(card), sides(d['core'])) + SLOT_SIDE, ROUTE_TOL + AXIS_ERR, 'routed edge 0.20, position 0.10')
    row('jack body inside the panel sides', min(sides(b['body']) for b in part.values()), BODY_TOL + AXIS_ERR, 'body 0.15, position 0.10')
    row('panel width inside 2HP', SLOT - (face[3] - face[1]), 0.0, 'none')

    if set(d['bores']) != set(d['jacks']) or {r: h[2:] for r, h in d['fix'].items()} != dict.fromkeys(L.FIX, (L.FIX_L, L.FIX_D)):
        raise SystemExit('FAIL panel holes do not match the jacks and two screw slots')
    off = max(max(abs(d['bores'][r][0] - x), abs(d['bores'][r][1] - y)) for r, (x, y, _) in d['jacks'].items())
    row('panel hole centre to jack axis (0.01 limit)', 0.01 - off, 0.0, 'none')
    row('jack thread in its panel hole, radial', min(b[2] for b in d['bores'].values()) / 2 - G.P['thread_d'] / 2 - off,
        (BORE_TOL + BODY_TOL) / 2 + AXIS_ERR, 'hole 0.10 and thread 0.15 on diameter, position 0.10')
    row('jack step beyond the edge of its panel hole, at the corners', math.hypot(G.P['step_w'], G.P['step_l']) / 2 - max(d['bores'][r][2] for r in d['bores'] if r.startswith('J')) / 2,
        (L.JACK_BORE_D - G.P['thread_d'] + BORE_TOL) / 2 + BODY_TOL + 0.5, 'thread at the side of its hole 0.55, step 0.15, trial 0.5')
    circle = lambda x, y, dia: ('circle', x, y, dia)
    bores = [circle(*h) for h in d['bores'].values()]
    slots = [('rect', x - length / 2, y - width / 2, x + length / 2, y + width / 2) for x, y, length, width in d['fix'].values()]
    row('panel material beside a hole', min(inside(h, face) for h in bores), WEB_MIN, 'trial minimum 1.0')
    row('screw slots where the layout has them (0.01 limit)', 0.01 - max(math.dist(d['fix'][r][:2], at) for r, at in L.FIX.items()), 0.0, 'none')
    row('panel material beside a screw slot', min(inside(s, face) for s in slots), SLOT_WEB_MIN + BORE_TOL / 2, 'trial minimum 0.5 at the round end of the slot')
    row('panel material between holes', min(G.clearance(a, b) for i, a in enumerate(bores + slots) for b in (bores + slots)[:i]), WEB_MIN, 'trial minimum 1.0')

    heads = [circle(x, y, SCREW_HEAD_D) for x, y, *_ in d['fix'].values()]
    slid = [circle(x + k, y, SCREW_HEAD_D) for x, y, length, _ in d['fix'].values() for k in ((3.0 - length) / 2, 0, (length - 3.0) / 2)]  # both ends of the slot too
    nuts = [circle(x, y, G.P['washer_d']) for x, y, _ in d['jacks'].values()]
    plugs = {w: [circle(x, y, w) for x, y, _ in d['jacks'].values()] for w in (PLUG_D, PLUG_D_WIDE)}
    row('screw head inside the panel sides', min(min(s[1] - 3 - face[1], face[3] - s[1] - 3) for s in heads), AXIS_ERR, 'position 0.10')
    row('washer inside the panel sides', min(min(n[1] - n[3] / 2 - face[1], face[3] - n[1] - n[3] / 2) for n in nuts), AXIS_ERR, 'position 0.10')
    row('screw head to a washer or 8 mm plug', min(G.clearance(a, b) for a in slid for b in nuts + plugs[PLUG_D]), PLUG_ALLOW, 'trial 0.6')
    column = lambda w: min(G.clearance(a, b) for i, a in enumerate(plugs[w]) for b in plugs[w][:i])
    beside = lambda w: SLOT - w  # the same jacks in a second module next to this one
    row('8 mm plug to the next plug in the column', column(PLUG_D), PLUG_ALLOW, 'trial 0.6')
    row('8 mm plug to a plug in the same module next door', beside(PLUG_D), PLUG_ALLOW, 'trial 0.6')

    # Plugs and spacers on the rear of the front board
    every = solids(d)
    pads = lambda p: [pad(p, n) for n in G.pads(p['footprint'])]
    plug = {r: p for r, p in d['parts'].items() if p['footprint'] == spec.PLUG_FP}
    spacer = {r: p for r, p in d['parts'].items() if p['footprint'] == spec.SPACER_FP}
    socket = {r: p for r, p in d['behind'].items() if p['footprint'] == spec.SOCKET_FP}
    header = next(p for p in d['behind'].values() if p['footprint'] == spec.BOX_FP)
    joints = [c for j in copper.values() for c in j.values()]
    row('spacer or plug copper to a jack pad', min(G.clearance(a, b) for p in d['parts'].values() for a, n in ((pad(p, n), n) for n in G.pads(p['footprint']))
                                                   for r, j in copper.items() for name, b in j.items() if not (p['footprint'] == spec.PLUG_FP and n == '2' and name == 'T')),
        COPPER_GAP, 'trial 0.2; pin 2 of a plug shares the net of the tip pad beside it')
    row('spacer or plug body to a jack solder joint', min(G.clearance(f['shape'], c) for f in every if f['name'] in ('spacer', 'insulator') and f['ref'] in d['parts'] for c in joints),
        SOLDER_GAP, 'trial 0.4')
    row('spacer and plug copper to the card edge', min(inside(c, card) for p in d['parts'].values() for c in pads(p)), EDGE_COPPER, 'copper to edge 0.30')

    # Core board
    row('part bodies inside the core board', min(inside(f['shape'], d['core']) for f in every if f['ref'].startswith('core.') and f['name'] in ('package', 'insulator')),
        0.0, 'courtyards, none')
    row('core pad copper to the board edge', min(inside(c, d['core']) for p in d['behind'].values() for c in pads(p)), EDGE_COPPER, 'copper to edge 0.30')
    row('core board in line with the front board (0.01 limit)', 0.01 - max(abs(a - b) for a, b in zip(card[1:], d['core'][1:])), 0.0, 'none')

    # The stack
    if set(plug) != set(socket) or {f'S{r[1:]}' for r in spacer} != set(d['screws']):
        raise SystemExit('FAIL plugs and sockets, or spacers and screw holes, do not belong together')
    pin = lambda p, n: G.place(('circle', G.pads(p['footprint'])[n]['at'][0], 0.0, G.SP['plug']['contact']), p['x'], p['y'], p['rot'], p['rear'])
    row('plug pins in line with their sockets, pin by pin', LINE_TOL - max(math.dist(middle(pin(p, n)), middle(pad(socket[r], n))) for r, p in plug.items() for n in '123'),
        LINE_TOL - 0.01, 'none; 0.01 limit')
    row('spacers in line with their screw holes (0.01 limit)', 0.01 - max(math.dist((p['x'], p['y']), d['screws'][f'S{r[1:]}'][:2]) for r, p in spacer.items()), 0.0, 'none')
    middle_x, middle_y = (d['core'][1] + d['core'][3]) / 2, (d['core'][2] + d['core'][4]) / 2
    turned = [(2 * middle_x - p['x'], 2 * middle_y - p['y']) for p in socket.values()]
    row('a core board turned upside down misses its plugs by', max(min(math.dist(t, (p['x'], p['y'])) for p in plug.values()) for t in turned), 2.54, 'one pin pitch')
    P, Q, M, drop = G.SP['plug'], G.SP['socket'], G.SP['spacer'], d['card_t'] + d['gap']
    rss = lambda *tol: math.hypot(*tol)
    row('air between plug and socket when the spacers are tight', d['gap'] - P['top'] - Q['body_depth'], rss(SPACER_TOL, PLUG_TOL, HOUSING_TOL),
        'spacer 0.13, plug 0.20, socket 0.15, root sum of squares; hold: measure the first pair')
    row('pin inside its socket', P['top'] + P['pin_above'] - (d['gap'] - Q['body_depth']), ENGAGE_MIN + rss(SPACER_TOL, PLUG_TOL, HOUSING_TOL, PIN_TOL), 'heights 0.35, trial minimum 3.0')
    row('pin tip to the core board', d['gap'] - P['top'] - P['pin_above'], 0.5 + rss(SPACER_TOL, PLUG_TOL, PIN_TOL), 'heights 0.31, trial 0.5')
    row('M3 screw inside its spacer', M['screw'] - d['core_t'], ENGAGE_MIN + d['core_t'] * 0.1, 'card 10 %, trial minimum 3.0')
    row('M3 screw to the bottom of its thread', M['thread_depth'] - (M['screw'] - d['core_t']), 0.5 + d['core_t'] * 0.1, 'card 10 %, trial 0.5')
    row('M3 screw in its hole, radial', min(h[2] for h in d['screws'].values()) / 2 - 1.5, 0.15, 'placement of spacer 0.10, hole 0.05')
    near_line = lambda x, y, a, b: math.dist((x, y), a) if a == b else math.dist((x, y), [p + max(0.0, min(1.0, sum(
        (q - p) * (r - p) for p, q, r in zip(a, b, (x, y))) / math.dist(a, b) ** 2)) * (q - p) for p, q in zip(a, b)])
    foreign = lambda layer, radius: min(near_line(x, y, a, b) - w / 2 - radius for x, y, _ in d['screws'].values() for net, l, a, b, w in d['copper'] if l == layer and net != spec.GND)
    row('spacer end to a track of another net', foreign('F.Cu', M['body_d'] / 2), 0.13 / 2 + 0.10, 'spacer 0.13 on diameter, position 0.10; solder mask between them too')
    row('screw head to a track of another net', foreign('B.Cu', M['head_d'] / 2), 0.20, 'play in the hole 0.20; solder mask between them too')
    hit = G.conflicts(every, mated=MATED)
    row('colliding bodies, terminals, screws and cable in this module' + (f' ({hit[0]})' if hit else ''), -float(len(hit)), 0.0, 'none')
    ours, theirs = ([f for f in every if f['ref'].startswith('core.') == k and f['ref'][0] != 'S' and f['group'] != 'harness'] for k in (False, True))
    between = [a['z'][0] - b['z'][1] for a in ours for b in theirs if frozenset((a['ref'], b['ref'])) not in MATED and G.clearance(a['shape'], b['shape']) < 0.3]
    row('front board part or terminal to a core board part behind it', min(between), PART_GAP, 'trial 1.0')
    beside_us = [dict(f, ref='next ' + f['ref'], shape=(f['shape'][0], f['shape'][1] + SLOT, f['shape'][2], f['shape'][3] + SLOT, f['shape'][4])
                      if f['shape'][0] == 'rect' else ('circle', f['shape'][1] + SLOT, *f['shape'][2:])) for f in every]
    hit = [c for c in G.conflicts(every + beside_us, mated=MATED | {frozenset(f'next {r}' for r in pair) for pair in MATED}) if c.count('next ') == 1]
    row('collisions with the same module next door' + (f' ({hit[0]})' if hit else ''), -float(len(hit)), 0.0, 'none')
    cable = next(f for f in every if f['ref'] == 'core.' + header['ref'] and f['name'] == 'idc-socket')
    row('cable socket inside the 10.16 slot', sides(cable['shape']) + SLOT_SIDE, SOCKET_TOL + AXIS_ERR, 'socket 0.075, position 0.10')

    # Electrical placement
    parts, nets = d['behind'], spec.nets(spec.CORE)
    chips = {ref: p for ref, p in parts.items() if ref[0] == 'U'}

    def reach(ref, name, to):       # from a pad of a capacitor to the nearest op amp pin on the same net, or to the pin that is given
        here = middle(pad(parts[ref], name))
        return min(math.dist(here, middle(pad(chips[u], n))) for (u, n), net in nets.items() if u in chips and (net == nets[ref, name] if to is None else (u, n) == to))
    supply = [reach(f'C{1 + n + 2 * k}', '1' if n == 0 else '2', (f'U{k}', '4' if n == 0 else '11')) for k in range(1, spec.AMPS + 1) for n in (0, 1)]
    loop = [reach(ref, n, None) for ref, p in parts.items() if p['value'].startswith(('47p', '560p')) for n in '12']
    row('100 nF within 4 mm of its supply pin', DECOUPLING_MAX - max(supply), 0.0, 'pad centres')
    row(f'compensation capacitor within {NEAR_MAX:.0f} mm of its op amp pins', NEAR_MAX - max(loop), 0.0, 'pad centres')

    row('drawn panel thickness', 0.001 - abs(d['panel_t'] - L.PANEL_T), 0.0, 'none')
    row('drawn thickness of both cards', 0.001 - max(abs(d[k] - L.BOARD_T) for k in ('card_t', 'core_t')), 0.0, 'none')
    row('jack terminal beyond the card rear', G.P['terminal_len'] - d['card_t'], BODY_TOL + d['card_t'] * 0.1 + 0.5,
        'terminal 0.15, card 10 %, trial 0.5 solder length')
    for t in (L.PANEL_T,):
        row(f'spare thread in front of the nut, {t} panel', G.P['bushing_h'] - G.P['collar_h'] - t - G.P['washer_h'] - G.P['nut_h'],
            BODY_TOL + t * PANEL_T_TOL + NUT_TOL + SPARE_THREAD_MIN, 'thread 0.15, panel 10 %, nut 0.10, trial 0.3 left')
    return rows


def reported(d: dict) -> list[str]:
    """Values without a pass limit."""
    ys = sorted(y for _, y, _ in d['jacks'].values())
    pitch = min(b - a for a, b in zip(ys, ys[1:]))
    x = d['fix']['H1'][0]
    f = {f['name']: f for f in solids(d) if f['ref'] == 'core.P5'}
    behind = lambda name: G.FRONT_Z - f[name]['z'][0]
    return [f'depth behind the panel: {behind("idc-socket"):.1f} to the top of the mated cable socket, {behind("cable-bend"):.1f} with '
            f'the {G.SP["box"]["bend"]:.0f} mm trial cable bend; {behind("insulator"):.1f} without a cable',
            f'10 mm plugs: {pitch - PLUG_D_WIDE:.2f} between plugs in the column, {SLOT - PLUG_D_WIDE:.2f} to the same module next door',
            f'upper fixing hole X {x:.2f}, {x - (d["face"][1] + d["face"][3]) / 2:+.2f} from the panel middle']


def failures(d: dict) -> list[str]:
    return [f'{name}: {left:+.3f} left' for name, _, left, _ in measure(d) if left < -1e-6]


def _move(d, ref, dx=0.0, dy=0.0):
    x, y, rot = d['jacks'][ref]
    d['jacks'][ref] = (x + dx, y + dy, rot)
    d['bores'][ref] = (x + dx, y + dy, d['bores'][ref][2])


def _shift(d, ref, dx=0.0, dy=0.0, where='behind', **fields):
    p = d[where][ref]
    d[where][ref] = dict(p, x=p['x'] + dx, y=p['y'] + dy, **fields)


def _front(d, ref, dx=0.0, dy=0.0, **fields):
    _shift(d, ref, dx, dy, 'parts', **fields)


def _track(d, layer, hole, dx):
    x, y, _ = d['screws'][hole]
    d['copper'].append(('VCC', layer, (x + dx, y - 2.0), (x + dx, y + 2.0), 0.4))


def _set(d, key, **fields):
    names = ('_', 'x0', 'y0', 'x1', 'y1')
    d[key] = tuple(fields.get(n, v) for n, v in zip(names, d[key]))


def _slot(d, ref, dx=0.0, dy=0.0):
    x, y, *size = d['fix'][ref]
    d['fix'][ref] = (x + dx, y + dy, *size)


MUTATIONS = {
    'two jacks 0.7 closer': ('next jack pad copper', lambda d: _move(d, 'J2', dy=-0.7)),
    'overlapping jacks': ('next jack body', lambda d: _move(d, 'J2', dy=-3.0)),
    'a jack turned around': ('next jack terminal hole', lambda d: d['jacks'].update(J3=(*d['jacks']['J3'][:2], 0.0))),
    'a column moved sideways': ('jack body inside the panel sides', lambda d: [_move(d, r, dx=-0.2) for r in d['jacks']]),
    'a column moved up': ('pad copper to the card edge', lambda d: [_move(d, r, dy=-0.4) for r in d['jacks']]),
    'a card that is too tall': ('card height', lambda d: _set(d, 'card', y1=d['card'][4] + 0.2)),
    'a card that is too wide': ('cards inside the 10.16 slot', lambda d: _set(d, 'card', x1=d['card'][3] + 0.3)),
    'a panel wider than 2HP': ('panel width', lambda d: _set(d, 'face', x1=10.2)),
    'a shifted panel hole': ('panel hole centre', lambda d: d['bores'].update(J6=(4.95, *d['bores']['J6'][1:]))),
    'a small panel hole': ('jack thread', lambda d: d['bores'].update(J6=(*d['bores']['J6'][:2], 6.2))),
    'a wide panel hole': ('jack step', lambda d: d['bores'].update(J6=(*d['bores']['J6'][:2], 9.0))),
    'a shifted screw slot': ('screw slots where', lambda d: _slot(d, 'H1', dx=-0.1)),
    'a screw slot at the side': ('beside a screw slot', lambda d: _slot(d, 'H2', dx=-0.4)),
    'a screw slot near a front part': ('screw head to a washer', lambda d: _slot(d, 'H1', dy=12.0)),
    'plugs that touch in the column': ('8 mm plug to the next plug', lambda d: _move(d, 'J2', dy=-5.5)),
    'a spacer on a jack pad': ('spacer or plug copper to a jack pad', lambda d: _front(d, 'M1', dy=0.3)),
    'a plug on a solder joint': ('body to a jack solder joint', lambda d: _front(d, 'P2', dy=2.0)),
    'a spacer at the edge': ('plug copper to the card edge', lambda d: _front(d, 'M2', dx=0.2)),
    'a part over the edge of the core board': ('part bodies inside', lambda d: _shift(d, 'D1', dx=0.8)),
    'a part at the edge of the core board': ('core pad copper', lambda d: _shift(d, 'R3', dx=4.0)),
    'a shifted core board': ('in line with the front board', lambda d: _set(d, 'core', y0=d['core'][2] + 0.1, y1=d['core'][4] + 0.1)),
    'a shifted socket': ('plug pins in line', lambda d: _shift(d, 'P3', dy=0.05)),
    'a socket turned around': ('plug pins in line', lambda d: _shift(d, 'P3', rot=180.0)),
    'a shifted screw hole': ('spacers in line', lambda d: d['screws'].update(S1=(6.3, *d['screws']['S1'][1:]))),
    'the 11 mm spacer': ('air between plug and socket', lambda d: d.update(gap=11.0)),
    'a 15 mm spacer': ('pin inside its socket', lambda d: d.update(gap=15.0)),
    'a small screw hole': ('M3 screw in its hole', lambda d: d['screws'].update(S2=(*d['screws']['S2'][:2], 3.0))),
    'a rail under a screw head': ('screw head to a track', lambda d: _track(d, 'B.Cu', 'S1', 2.8)),
    'a rail under a spacer': ('spacer end to a track', lambda d: _track(d, 'F.Cu', 'S2', -2.8)),
    'a part under a spacer': ('colliding bodies', lambda d: _shift(d, 'D3', dy=3.0)),
    'a header on the wrong side': ('colliding bodies', lambda d: _shift(d, 'P5', rear=False)),
    'a module that reaches next door': ('next door', lambda d: _shift(d, 'P5', rot=90.0)),
    'a header off the middle': ('cable socket inside', lambda d: _shift(d, 'P5', dx=2.0)),
    'a distant 100 nF capacitor': ('100 nF within', lambda d: _shift(d, 'C6', dy=5.0)),
    'a distant compensation capacitor': ('compensation capacitor', lambda d: _shift(d, 'C9', dy=8.0)),
    'a thick panel': ('drawn panel thickness', lambda d: d.update(panel_t=3.0)),
    'a thick card': ('jack terminal beyond the card', lambda d: d.update(card_t=3.0)),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mutate', action='store_true')
    ap.add_argument('--report', action='store_true', help='print every value as a Markdown table')
    a = ap.parse_args()
    good = read()
    rows = measure(good)
    if a.report:
        print('| Check | Nominal | Left after allowance | Allowance |\n| --- | --- | --- | --- |')
        for name, nominal, left, why in rows:
            print(f'| {name[0].upper() + name[1:]} | {nominal:.3f} | {left:.3f} | {why} |')
    for line in reported(good):
        print('REPORT', line)
    if bad := failures(good):
        print('\n'.join(f'FAIL {b}' for b in bad))
        return 1
    print(f'PASS 3U fit: {len(rows)} checks on the committed boards and panel')
    for label, (want, change) in MUTATIONS.items() if a.mutate else ():
        d = copy.deepcopy(good)
        change(d)
        hit = [f for f in failures(d) if want in f]
        if not hit:
            print(f'FAIL accepts {label}: {failures(d)}')
            return 1
        print(f'PASS rejects {label}: {hit[0]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
