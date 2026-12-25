#!/usr/bin/env python3
"""Part geometry: placed features for fit checks, the KiCad jack model and the assembly GLB.

    python3 model_geometry.py --receipt [--check]   # circuit/cad-receipts/geom-*.receipt.json

Features live in the footprint frame (x right, y down; h = height above the face the part sits on, h < 0 goes
through the board). placed_features() moves them to board coordinates, where z is the height above the board's
front face: rear parts sit at z < -board thickness. Fidelity labels:
  derived   parametric from a dimension on the manufacturer drawing
  envelope  a labelled bounding volume (surface-mount parts: courtyard x maximum height) or project trial size
  family    a KiCad library package model, for display only
Nothing here is vendor CAD or fit proof. Importable with plain python3; write_glb() needs KiCad's python + trimesh.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import spec  # noqa: E402
from core import child, children, parse  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
PACKAGES = ROOT / 'hardware/shared/lib/packages'
RECEIPTS = ROOT / 'circuit/cad-receipts'
DRAWING = {'source_id': 'src-hycw-pj301cm-146b-drawing', 'document': 'HOAUC drawing HYC-2610161150, PJ-301CM (LCSC mirror)',
           'sha256': '11dd26fcf8772144fb2e8bfc59a616cdcbe0c14c4f26210f0fd56e4a5efd9532',
           'locator': 'PDF index 0, SHEET NO. 1 OF 1: side view, front views, bottom view, board openings, nut'}

# name: (mm, status, locator). 'trial' values have no supplier source.
PARAMS = {
    'body_w': (9.0, 'dimensioned', 'front view, 9.00 +/-0.15'),
    'axis_to_tip_side': (5.7, 'dimensioned', 'front views, 10.50 +/-0.20 less 4.80'),
    'axis_to_sleeve_side': (4.8, 'dimensioned', 'front view with the step, 4.80 from the axis to the body edge on the sleeve side'),
    'body_depth': (9.0, 'dimensioned', 'side view, 9.00 +/-0.15'),
    'collar_h': (1.0, 'dimensioned', 'bottom view, 10.00 +/-0.15 less 9.00: a step in front of the body; the panel lies on it'),
    'step_w': (7.9, 'dimensioned', 'front view with the step, 7.90 +/-0.15'),
    'step_l': (6.2, 'dimensioned', 'front view with the step, 6.20 +/-0.15 along the terminals'),
    'bushing_h': (5.6, 'dimensioned', 'side view, 5.60 +/-0.15 from the body to the end of the thread'),
    'thread_d': (6.0, 'dimensioned', 'side view, thread dia 6.00'),
    'terminal_len': (3.3, 'dimensioned', 'side view, 12.30 +/-0.20 less 9.00 behind the body'),
    'sleeve_tab_w': (0.8, 'dimensioned', 'rear view, sleeve terminal 0.80 wide'),
    'sleeve_tab_out': (1.6, 'dimensioned', 'side view: middle of the sleeve terminal 8.00 + 2.75 - 4.50 from the axis, half of its 0.30, less 4.80'),
    'tolerance': (0.15, 'dimensioned', 'side and front views, +/-0.15 on width and depth; +/-0.20 on 10.50'),
    'washer_d': (9.0, 'dimensioned', 'seller table: outer 8.91 to 8.96, inner 6.03 to 6.15; chosen by the owner, https://ja.aliexpress.com/item/32918722399.html, 6x9x0.5'),
    'washer_h': (0.5, 'dimensioned', 'seller table, 0.45 to 0.5'),
    'nut_h': (1.9, 'dimensioned', 'nut figure, 1.90'),
    'nut_d': (8.0, 'dimensioned', 'nut figure, dia 8.00'),
}
P = {k: v[0] for k, v in PARAMS.items()}
WURTH_SHA256 = '261f22de9c40c0fbcee220d51adb132114c6bc2d45d9c75bbb358244b5105cde'
# Parts between and behind the two boards. The values of the shrouded header are those of tzdm-osc (geom-idc2-54-01-05pzs).
D, S, T = 'dimensioned', 'scaled', 'trial'
STACK_PARAMS = {
    'box': {
        'length': (20.3, D, 'B + 7.6 = 20.30 +/-0.3'), 'width': (8.9, D, 'top view, 8.90 +/-0.15'), 'body_depth': (8.9, D, 'front view, 8.90 +/-0.15'),
        'cavity': (6.5, D, 'front view, 6.50 from the rim to the floor'), 'terminal_len': (3.2, D, 'front view, 3.20 +/-0.25'),
        'socket_length': (17.38, D, 'Wurth Open view L +/-0.15'), 'socket_width': (6.0, D, 'Wurth bottom view 6.0 body width'),
        'socket_h': (15.7, S, 'Wurth Close view: body 6.9 plus strain relief 8.8 from the line work; hold +/-0.9'),
        'bend': (10.0, T, 'UNSOURCED, project trial cable bend above the strain relief (12 worst)'),
    },
    'plug': {
        'length': (7.62, D, 'table, B = 7.62 at 3 pins, +0.1/-0.5'), 'width': (2.5, D, 'side view, 2.50'), 'insulator': (2.5, D, 'front view, 2.50'),
        'top': (3.2, D, 'side view, 3.20 +/-0.2 from the underside of the feet to the top of the insulator'), 'pin_above': (6.0, D, 'side view, 6.00 +/-0.2 above the insulator'), 'contact': (0.64, D, '0.64 SQ'), 'lead_span': (5.0, D, 'side view, 5.00 +/-0.25 over the feet'),
    },
    'socket': {
        'length': (8.12, D, 'table, 8.12 +/-0.40 at 3 pins'), 'width': (2.5, D, 'top view, 2.50'), 'body_depth': (8.5, D, 'side view, 8.50 +/-0.15'),
        'terminal_len': (3.2, D, 'side view, 3.20 +/-0.20'),
    },
    'spacer': {
        'length': (12.0, D, 'drawing, 12.00 +/-0.13'), 'body_d': (5.56, D, 'drawing, 5.56 +/-0.13'), 'boss_d': (4.09, D, 'drawing, 4.09 +0/-0.15'),
        'boss_h': (1.53, D, 'drawing, 1.53 +0/-0.15'), 'hole_in_sheet': (4.22, D, 'family table row M3, 4.22 +0.08'), 'min_land_d': (6.2, D, 'family table row M3, minimum solder pad 6.2'),
        'thread_depth': (7.0, D, 'drawing, thread depth 7.00 minimum'),
        'hole_d': (3.4, T, 'project clearance hole for M3 in the core board'), 'head_d': (5.6, T, 'UNSOURCED, project trial M3 pan head'),
        'head_h': (2.4, T, 'UNSOURCED, project trial M3 pan head'), 'screw': (6.0, T, 'project choice, M3 x 6'),
    },
}
SP = {kind: {k: v[0] for k, v in values.items()} for kind, values in STACK_PARAMS.items()}
STACK_KIND = {spec.BOX_FP: 'box', spec.PLUG_FP: 'plug', spec.SOCKET_FP: 'socket', spec.SPACER_FP: 'spacer'}
# kind: (asset, record, maker, MPN, [(source, hash, document)], open physical checks)
WURTH = ('src-61201023021-ds', WURTH_SHA256, 'Wurth Elektronik 61201023021 rev 001.001, page 1/6: a fit reference, not a fitted part')
STACK_MODELS = {
    'box': ('geom-idc2-54-01-05pzs', 'rec-idc2-54-01-05pzs', 'XUNPU', 'IDC2.54-01-05PZS',
            [('src-idc2-54-01-05pzs-drawing', '6f20837d258eca403f1293ee810dce4edfd65b1278723b3ccd79851bca26cc60', 'XUNPU drawing IDC2.54-01-NPZS rev A (LCSC mirror): SHEET 1F1'), WURTH],
            ['side of the key slot against pin 1', 'height of a mated cable']),
    'plug': ('geom-hx-pz2-54-1x3p-tp', 'rec-hx-pz2-54-1x3p-tp-yq', 'hanxia', 'HX PZ2.54-1x3P TP-YQ',
             [('src-hx-pz2-54-1x3p-tp-yq-drawing', 'bcb55b093f592e5105617553f96cd4e70e9b2b408439eba11a2b0054e0ab13b5', 'hanxia drawing HX PZ2.54-1xNP TP rev A, type A (LCSC mirror)')],
             ['which way the foot of pin 1 points on a real part', 'height after soldering', 'mated height with the socket']),
    'socket': ('geom-pm254v-11-03-h85', 'rec-pm254v-11-03-h85', 'XFCN', 'PM254V-11-03-H85',
               [('src-pm254v-11-03-h85-drawing', '3b351a2a70788c1de2a45cf47a399dc79d186bc231e7d38c097aee7055221c51', 'XFCN drawing PM254V-11-XX-H85 rev A1 (LCSC mirror)')],
               ['mated height with the plug']),
    'spacer': ('geom-smtso30120ctj-b', 'rec-smtso30120ctj-b', 'Sinhoo', 'SMTSO30120CTJ-B',
               [('src-smtso30120ctj-b-drawing', '5def6ff313e1821c1bb98cb36dd636ef3aafac5697d26a6b73e075ea3c5b97a2', 'Sinhoo drawing SMTSO30120CTJ-B rev A of 2017-05-25 (LCSC mirror): sheet 1 of 1'),
                ('src-smtso-family-ds', 'dd78fc3fd046f9baff84c92b1ffc0d4337211abc056d0300a79c88a5f1615a45', 'Sinhoo PCB SMD NUT data sheet (LCSC mirror of SMTSO30110CTJ-B): page 2, row M3x0.5')],
               ['solder joint on the smaller land of 6.0', 'height after soldering against the connectors', 'screw head']),
}

# Maximum height above the board, mm, by footprint: the highest fitted part of each, from the data sheets (owner bundles).
HEIGHTS = {'TSSOP-14_4.4x5mm_P0.65mm': 1.20, 'SOT-23': 1.12, 'D_SMA': 2.44, 'R_0603_1608Metric': 0.55, 'C_0603_1608Metric': 0.95,
           'R_1206_3216Metric': 1.45, 'C_1206_3216Metric': 1.80}
BODY = ('rect', -P['body_w'] / 2, -P['axis_to_sleeve_side'], P['body_w'] / 2, P['axis_to_tip_side'])
FRONT_Z = P['body_depth'] + P['collar_h']   # the panel lies on the step of the jacks, which is too wide for the panel hole


@functools.cache
def _footprint(name: str):
    return parse((ROOT / f'hardware/shared/lib/{spec.LIB}.pretty/{name}.kicad_mod').read_text())


def pads(footprint: str = spec.JACK_FP) -> dict[str, dict]:
    """Library pads in the footprint frame: {name: {shape, at, size, drill}}; drill 0 for surface-mount pads."""
    out = {}
    for pad in children(_footprint(footprint), 'pad'):
        at, size, drill = (child(pad, k) for k in ('at', 'size', 'drill'))
        out[pad[1]] = dict(shape=pad[3], at=(float(at[1]), float(at[2])), size=(float(size[1]), float(size[2])),
                           drill=float(drill[1]) if drill else 0.0)
    return out


def courtyard(footprint: str):
    """Bounding rectangle of the front courtyard."""
    points = []
    for item in _footprint(footprint):
        if isinstance(item, list) and item[0].startswith('fp_') and (child(item, 'layer') or ['', ''])[1] == 'F.CrtYd':
            corners = [child(item, 'start'), child(item, 'end'), *children(child(item, 'pts') or [], 'xy')]
            points += [(float(p[1]), float(p[2])) for p in corners if p]
    xs, ys = zip(*points)
    return ('rect', min(xs), min(ys), max(xs), max(ys))


def jack_shell() -> list[dict]:
    """Drawing-derived features, which do not depend on the footprint."""
    d, w = P['body_depth'], P['sleeve_tab_w'] / 2
    return [dict(name='body', shape=BODY, h=(0.0, d), fid='derived'),
            dict(name='collar', shape=('rect', -P['step_w'] / 2, -P['step_l'] / 2, P['step_w'] / 2, P['step_l'] / 2), h=(d, d + P['collar_h']), fid='derived'),
            dict(name='thread', shape=('circle', 0.0, 0.0, P['thread_d']), h=(d + P['collar_h'], d + P['bushing_h']), fid='derived'),
            # The drawing dimensions the tab at the body face only; its bend toward the board is not dimensioned.
            dict(name='sleeve-tab', shape=('rect', -w, BODY[2] - P['sleeve_tab_out'], w, BODY[2]), h=(0.0, P['sleeve_tab_out']), fid='derived')]


def features() -> list[dict]:
    """The jack itself, without panel hardware."""
    out = jack_shell()
    for name, pad in sorted(pads().items()):
        # Terminal sections are unproven. A terminal that fits cannot be larger than its hole, so the envelope is the drill.
        out.append(dict(name=f'terminal-{name}', shape=('circle', *pad['at'], pad['drill']),
                        h=(-P['terminal_len'], 0.0), fid='envelope'))
    return out


def hardware(panel_t: float) -> list[dict]:
    """Trial washer and nut in front of a panel of the given thickness that lies on the step of the jack."""
    h0 = FRONT_Z + panel_t
    ring = lambda d: ('circle', 0.0, 0.0, d)
    return [dict(name='washer', shape=ring(P['washer_d']), h=(h0, h0 + P['washer_h']), fid='envelope'),
            dict(name='nut', shape=ring(P['nut_d']), h=(h0 + P['washer_h'], h0 + P['washer_h'] + P['nut_h']), fid='envelope')]


def stack_features(footprint: str) -> list[dict]:
    """Shrouded header with its mated cable, board plug, board socket and spacer in their footprint frames."""
    kind = STACK_KIND[footprint]
    p, lib = SP[kind], pads(footprint)
    xs, ys = zip(*(pad['at'] for pad in lib.values()))
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    box = lambda w, l, x=cx, y=cy: ('rect', x - w / 2, y - l / 2, x + w / 2, y + l / 2)
    f = lambda name, shape, a, b, fid='derived', **more: dict(name=name, shape=shape, h=(a, b), fid=fid, **more)
    # A terminal that fits cannot be larger than its hole, so the envelope is the drill.
    tails = lambda: [f(f'terminal-{n}', ('circle', *pad['at'], pad['drill']), -p['terminal_len'], 0.0, 'envelope') for n, pad in lib.items()]
    if kind == 'box':
        floor, cable = p['body_depth'] - p['cavity'], box(p['socket_width'], p['socket_length'])
        return [f('insulator', box(p['width'], p['length']), 0.0, p['body_depth']),
                f('idc-socket', cable, floor, floor + p['socket_h'], 'envelope', group='harness'),
                f('cable-bend', cable, floor + p['socket_h'], floor + p['socket_h'] + p['bend'], 'envelope', group='harness'), *tails()]
    if kind == 'plug':
        seat, c = p['top'], p['contact']
        return [f('insulator', box(p['length'], p['width'], 0.0, 0.0), seat - p['insulator'], seat),
                *(f(f'foot-{n}', box(c, p['lead_span'] / 2, pad['at'][0], math.copysign(p['lead_span'] / 4, pad['at'][1])), 0.0, c) for n, pad in lib.items()),
                *(f(f'pin-{n}', box(c, c, pad['at'][0], 0.0), seat, seat + p['pin_above'], group='mate') for n, pad in lib.items())]
    if kind == 'socket':
        return [f('insulator', box(p['length'], p['width']), 0.0, p['body_depth']), *tails()]
    return [f('spacer', ('circle', 0.0, 0.0, p['body_d']), 0.0, p['length']), f('boss', ('circle', 0.0, 0.0, p['boss_d']), -p['boss_h'], 0.0)]


def stack_screws(places: dict[str, tuple[float, float]], board_t: float, gap: float) -> list[dict]:
    """Trial M3 screws from the rear of the core board into the spacers, in the frame of the board that carries the spacers."""
    rear, p = -2 * board_t - gap, SP['spacer']
    return [f for ref, (x, y) in places.items() for f in (
        dict(ref=ref, name='head', fid='envelope', group='hardware', shape=('circle', x, y, p['head_d']), z=(rear - p['head_h'], rear)),
        dict(ref=ref, name='shank', fid='envelope', group='hardware', shape=('circle', x, y, 3.0), z=(rear, rear + p['screw'])))]


def lifted(features: list[dict], dz: float, prefix: str = '', group: str | None = None) -> list[dict]:
    """Features of a second board in the frame of the first: dz higher, with prefixed references and one group for its parts."""
    return [dict(f, ref=prefix + f['ref'], z=(f['z'][0] + dz, f['z'][1] + dz), group=group if group and f['group'] in ('front', 'rear') else f['group']) for f in features]


def placed_features(part: dict, board_t: float, panel_t: float | None = None) -> list[dict]:
    """Features of one entry of exports.parts() in board coordinates: name, shape, z range, group, fid.

    Every body sits on its own face of the board; terminals go through it. A surface-mount part is its
    courtyard at the maximum height. panel_t adds the trial washer and nut in front of a panel of that thickness."""
    mpn, rear = part['mpn'], part['rear']
    if mpn == 'HYCW-PJ301CM-146B':
        local = features() + ([dict(f, group='hardware') for f in hardware(panel_t)] if panel_t is not None else [])
    elif part['footprint'] in STACK_KIND:
        local = stack_features(part['footprint'])
    else:
        local = [dict(name='package', shape=courtyard(part['footprint']), h=(0.0, HEIGHTS[part['footprint']]), fid='envelope')]
    out = []
    for f in local:
        a, b = f['h']
        out.append(dict(ref=part['ref'], name=f['name'], fid=f['fid'], group=f.get('group', 'rear' if rear else 'front'),
                        shape=place(f['shape'], part['x'], part['y'], part['rot'], rear), z=(-board_t - b, -board_t - a) if rear else (a, b)))
    return out


def conflicts(features: list[dict], gap: float = 0.0, mated=frozenset()) -> list[str]:
    """Features of different parts closer than gap in the plane while they overlap in height.

    mated holds pairs of references that are meant to touch."""
    out = []
    for i, a in enumerate(features):
        for b in features[i + 1:]:
            if a['ref'] != b['ref'] and frozenset((a['ref'], b['ref'])) not in mated and min(a['z'][1], b['z'][1]) - max(a['z'][0], b['z'][0]) > 1e-6:
                space = clearance(a['shape'], b['shape'])
                if space < gap - 1e-6:
                    out.append(f'{a["ref"]} {a["name"]} to {b["ref"]} {b["name"]}: {space:.3f} mm, needs {gap:.3f}')
    return out


def pad_shape(name: str, footprint: str = spec.JACK_FP):
    """Copper outline of a pad in the footprint frame, for clearance checks and drawings."""
    pad = pads(footprint)[name]
    (x, y), (sx, sy) = pad['at'], pad['size']
    if pad['shape'] == 'circle':
        return ('circle', x, y, sx)
    return ('rect', x - sx / 2, y - sy / 2, x + sx / 2, y + sy / 2)  # exact for rect pads, conservative for others


# --- placement and planar clearance ---------------------------------------------------------------------------

def xform(px, py, x: float, y: float, rot: float, rear: bool = False):
    """Footprint-frame point to board coordinates. A rear part mirrors its local y before it turns, as KiCad stores it."""
    if rear:
        py = -py
    a = math.radians(rot)
    c, s = round(math.cos(a)), round(math.sin(a))
    if abs(c) + abs(s) != 1 or abs(math.cos(a) - c) > 1e-9:
        raise ValueError(f'rotation {rot} is not a multiple of 90')
    return x + px * c + py * s, y - px * s + py * c


def place(shape, x: float, y: float, rot: float, rear: bool = False):
    """Footprint-frame shape to board coordinates (KiCad rotation, multiples of 90)."""
    point = lambda px, py: xform(px, py, x, y, rot, rear)
    if shape[0] == 'circle':
        return ('circle', *point(shape[1], shape[2]), shape[3])
    (ax, ay), (bx, by) = point(shape[1], shape[2]), point(shape[3], shape[4])
    return ('rect', min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))


def grow(shape, by: float):
    if shape[0] == 'circle':
        return (*shape[:3], shape[3] + 2 * by)
    return ('rect', shape[1] - by, shape[2] - by, shape[3] + by, shape[4] + by)


def clearance(a, b) -> float:
    """Signed planar gap of two shapes; negative means overlap."""
    if a[0] == b[0] == 'circle':
        return math.hypot(a[1] - b[1], a[2] - b[2]) - (a[3] + b[3]) / 2
    if a[0] == 'circle':
        a, b = b, a
    r = b[3] / 2 if b[0] == 'circle' else 0.0
    box = (b[1], b[2], b[1], b[2]) if b[0] == 'circle' else b[1:]
    dx, dy = max(a[1] - box[2], box[0] - a[3]), max(a[2] - box[3], box[1] - a[4])
    return (math.hypot(max(dx, 0.0), max(dy, 0.0)) if max(dx, dy) > 0 else max(dx, dy)) - r


# --- meshes ---------------------------------------------------------------------------------------------------

COLOURS = {'body': (52, 52, 56), 'collar': (188, 190, 194), 'thread': (188, 190, 194), 'sleeve': (188, 190, 194),
           'washer': (150, 152, 156), 'nut': (150, 152, 156), 'spacer': (188, 190, 194), 'boss': (188, 190, 194), 'screw': (150, 152, 156), 'insulator': (30, 30, 32), 'idc': (96, 100, 108), 'cable': (150, 154, 160)}
TERMINAL = (214, 168, 96)


def polygon(shape, sections=48):
    if shape[0] == 'rect':
        _, x0, y0, x1, y1 = shape
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    _, x, y, d = shape
    return [(x + d / 2 * math.cos(2 * math.pi * i / sections), y + d / 2 * math.sin(2 * math.pi * i / sections)) for i in range(sections)]


def prism_faces(n: int):
    """Triangles of an n-gon prism whose vertices are the bottom ring then the top ring, for a ring that runs
    clockwise seen from above (+h) in an x-right, y-down frame."""
    out = []
    for i in range(n):
        j = (i + 1) % n
        out += [(i, n + j, j), (i, n + i, n + j)]
    for i in range(1, n - 1):
        out += [(0, i, i + 1), (n, n + i + 1, n + i)]
    return out


def wrl() -> str:
    """KiCad VRML model (0.1 inch units, x right, y up, z out of the board) of the jack body, bushing and tab."""
    k, out = 1 / 2.54, ['#VRML V2.0 utf8', '# Generated by hardware/shared/gen/model_geometry.py from the manufacturer drawing; not vendor CAD']
    for f in jack_shell():
        ring = polygon(f['shape'])
        points = [(x * k, -y * k, h * k) for h in f['h'] for x, y in ring]
        rgb = ' '.join(f'{c / 255:.3f}' for c in COLOURS[f['name'].split('-')[0]])
        # The y flip turns the winding inside out, so swap two corners of every triangle.
        faces = ', '.join(f'{a}, {c}, {b}, -1' for a, b, c in prism_faces(len(ring)))
        out.append(f'Shape {{ appearance Appearance {{ material Material {{ diffuseColor {rgb} }} }}\n geometry IndexedFaceSet {{ solid FALSE\n'
                   f'  coord Coordinate {{ point [ {", ".join(" ".join(f"{v:.5f}" for v in p) for p in points)} ] }}\n'
                   f'  coordIndex [ {faces} ] }} }}')
    return '\n'.join(out) + '\n'


def prism(shape, y0: float, y1: float, colour):
    """A feature as a mesh. y0 < y1: heights in the model frame."""
    import numpy as np
    import trimesh
    ring = polygon(shape)
    v = np.array([(px, y, pz) for y in (y0, y1) for px, pz in ring]) / 1000
    mesh = trimesh.Trimesh(vertices=v, faces=np.array(prism_faces(len(ring))), process=False)
    mesh.visual.vertex_colors = np.tile((*colour, 255), (len(v), 1))
    return mesh


def write_glb(board: Path, panel: list | Path, out: Path, parts: dict[str, dict], board_t: float, panel_t: float,
              limit=5_000_000, nuts: dict[str, tuple] | None = None, core: dict | None = None) -> None:
    """Board, panel, parts, trial hardware and power cable in one GLB. parts: exports.parts(board); board and panel
    files must share their coordinates. Frame: metres, x right, y out of the board front, z = KiCad y.
    Part nodes are named REF~feature~group~fidelity.

    panel: meshes in this frame, or the file of a bare panel. nuts: colours of the dress nuts by reference.
    core: the board behind the first one, as dict(board, parts, drop, extra): its file, its parts, how much lower its front face
    lies, and more features in the frame of the first board. Its nodes are named core.REF and core."""
    import numpy as np
    import trimesh
    scene = trimesh.Scene()
    front = FRONT_Z
    with tempfile.TemporaryDirectory() as d:
        for name, pcb, lift in (('board', board, 0.0), ('panel', panel, board_t + front), *([('core', core['board'], -core['drop'])] if core else [])):
            if isinstance(pcb, list):        # metal and print of the finished panel, from hardware/shared/panel
                for mesh in pcb:
                    scene.add_geometry(mesh, geom_name=name)
                continue
            glb = Path(d) / f'{name}.glb'
            subprocess.run(['kicad-cli', 'pcb', 'export', 'glb', '-f', '--no-components', '--include-pads', '--include-soldermask',
                            '--include-silkscreen', '-o', str(glb), str(pcb)], check=True, capture_output=True)
            for mesh in trimesh.load(str(glb), force='scene').dump():
                mesh.apply_translation([0, lift / 1000, 0])
                scene.add_geometry(mesh, geom_name=name)
    def add(ref, part, drop, prefix, group):
        for f in lifted(placed_features(part, board_t, None if prefix else panel_t), -drop, prefix, group):
            if f['name'] != 'package':
                solid(f)
        model = PACKAGES / f'{part["footprint"]}.glb'
        if model.exists():
            mesh = trimesh.load(str(model), force='scene').dump(concatenate=True)
            v = np.array(mesh.vertices)          # mm: x, height, KiCad y
            px, pz = xform(v[:, 0], v[:, 2], part['x'], part['y'], part['rot'], part['rear'])
            mesh.vertices = np.column_stack([px, (-v[:, 1] if part['rear'] else board_t + v[:, 1]) - drop, pz]) / 1000
            name = f'{prefix}{ref}~package~{group or ("rear" if part["rear"] else "front")}~family'
            scene.add_geometry(mesh, geom_name=name, node_name=name)

    def solid(f):
        mesh = prism(f['shape'], board_t + f['z'][0], board_t + f['z'][1], ((nuts or {}).get(f['ref']) if f['name'] == 'nut' else None) or COLOURS.get(f['name'].split('-')[0], TERMINAL))
        name = f'{f["ref"]}~{f["name"]}~{f["group"]}~{f["fid"]}'
        scene.add_geometry(mesh, geom_name=name, node_name=name)

    for ref, part in sorted(parts.items()):
        add(ref, part, 0.0, '', None)
    if core:
        for ref, part in sorted(core['parts'].items()):
            add(ref, part, core['drop'], 'core.', 'core')
        plate = np.array([mesh.bounds for name, mesh in scene.geometry.items() if re.fullmatch(r'core(_\d+)?', name)]) * 1000
        (x0, _, y0), (x1, _, y1) = plate[:, 0].min(axis=0), plate[:, 1].max(axis=0)
        for f in core['extra']:
            _, x, y, _ = f['shape']
            if not (x0 < x < x1 and y0 < y < y1):
                raise SystemExit(f'{out}: {f["ref"]} at {x:.1f}, {y:.1f} is not on the core board')
            solid(f)
    data = scene.export(file_type='glb')
    data = re.sub(rb'"generated_at":"[^"]*"', lambda m: re.sub(rb'\d', b'0', m[0]), data)
    if len(data) >= limit:
        raise SystemExit(f'{out}: {len(data)} bytes, over the {limit} limit')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)


# --- receipt --------------------------------------------------------------------------------------------------

def receipt() -> dict:
    canon = json.dumps(features(), sort_keys=True)
    digest = lambda b: hashlib.sha256(b).hexdigest()
    lib = f'hardware/shared/lib/{spec.LIB}'
    footprint, model = f'{lib}.pretty/{spec.JACK_FP}.kicad_mod', f'{lib}.3dshapes/{spec.JACK_FP}.wrl'
    trial = [k for k, v in PARAMS.items() if v[1] == 'trial']
    return {
        'receipt_version': 1,
        'identity': {'asset_id': 'geom-hycw-pj301cm-146b', 'record_id': 'rec-hycw-pj301cm-146b', 'manufacturer': 'HOAUC', 'mpn': 'HYCW-PJ301CM-146B',
                     'package': spec.JACK_FP, 'variant_notes': 'Parametric geometry for fit checks and views; not vendor CAD'},
        'acquisition': {'provider': 'project-generated (hardware/shared/gen/model_geometry.py)', 'library_release_tag': None,
                        'source_url': None, 'acquired_on': None, 'original_filenames': [], 'sha256': {}},
        'representation': {'files': [model], 'formats': ['wrl', 'features written into the variant assembly GLBs'],
                           'units': 'mm (footprint frame: x right, y down, origin on the barrel axis); WRL in KiCad 0.1 inch units',
                           'original_paths': []},
        'fidelity': {'class': 'derived',
                     'reason': 'Primitives from the dimensions under derivation.parameters. Features marked envelope are labelled '
                               f'bounding volumes. Trial parameters without a supplier source: {", ".join(trial)}.',
                     'evidence': [f"{DRAWING['document']}: {DRAWING['locator']}"]},
        'derivation': {'derived': True,
                       'input_sha256': {DRAWING['source_id']: DRAWING['sha256'], footprint: digest((ROOT / footprint).read_bytes())},
                       'tool': 'hardware/shared/gen/model_geometry.py', 'tool_version': 'committed with this receipt',
                       'parameters': {k: {'value': v[0], 'status': v[1], 'locator': v[2]} for k, v in PARAMS.items()},
                       'output_sha256': {model: digest(wrl().encode()), 'features (canonical JSON)': digest(canon.encode())}},
        'cad_use': {'symbol': None, 'footprint': f'{spec.LIB}:{spec.JACK_FP}',
                    'model_path': f'${{KIPRJMOD}}/../../shared/lib/{spec.LIB}.3dshapes/{spec.JACK_FP}.wrl',
                    'transform': {'offset': ['0', '0', '0'], 'rotation': ['0', '0', '0'], 'scale': ['1', '1', '1']},
                    'seating_plane': 'h = 0 is the board front face; the panel lies on the step of the body at 10.0'},
        'checks': {'performed': ['drawing dimensions against the parameters', 'pad positions against the drawing'],
                   'remaining_physical_checks': ['terminal fit in the drilled holes', 'panel stack, nut, washer and panel hole',
                                                 'sleeve tab bend']},
        'publication': {'preview_selected': False, 'download_published': False,
                        'permitted_scope': 'project-authored geometry; no vendor file copied'},
    }


def stack_receipt(kind: str) -> dict:
    asset, record, maker, mpn, sources, remaining = STACK_MODELS[kind]
    footprint = next(f for f, k in STACK_KIND.items() if k == kind)
    digest = lambda b: hashlib.sha256(b).hexdigest()
    path = f'hardware/shared/lib/{spec.LIB}.pretty/{footprint}.kicad_mod'
    open_values = [k for k, v in STACK_PARAMS[kind].items() if v[1] != D]
    return {
        'receipt_version': 1,
        'identity': {'asset_id': asset, 'record_id': record, 'manufacturer': maker, 'mpn': mpn, 'package': footprint,
                     'variant_notes': 'Parametric geometry for fit checks and views; not vendor CAD'},
        'acquisition': {'provider': 'project-generated (hardware/shared/gen/model_geometry.py)', 'library_release_tag': None,
                        'source_url': None, 'acquired_on': None, 'original_filenames': [], 'sha256': {}},
        'representation': {'files': [], 'formats': ['features written into the assembly GLB'],
                           'units': 'mm (footprint frame: x right, y down; h above the mounting face)', 'original_paths': []},
        'fidelity': {'class': 'derived',
                     'reason': 'Primitives from the dimensions under derivation.parameters. Features marked envelope are labelled bounding volumes. '
                               f'Not printed on a drawing: {", ".join(open_values) or "none"}.',
                     'evidence': [doc for _, _, doc in sources]},
        'derivation': {'derived': True, 'input_sha256': {**{s: h for s, h, _ in sources}, path: digest((ROOT / path).read_bytes())},
                       'tool': 'hardware/shared/gen/model_geometry.py', 'tool_version': 'committed with this receipt',
                       'parameters': {k: {'value': v[0], 'status': v[1], 'locator': v[2]} for k, v in STACK_PARAMS[kind].items()},
                       'output_sha256': {'features (canonical JSON)': digest(json.dumps(stack_features(footprint), sort_keys=True).encode())}},
        'cad_use': {'symbol': None, 'footprint': f'{spec.LIB}:{footprint}', 'model_path': None,
                    'transform': {'offset': ['0', '0', '0'], 'rotation': ['0', '0', '0'], 'scale': ['1', '1', '1']},
                    'seating_plane': 'h = 0 is the face of the board that the body sits on'},
        'checks': {'performed': ['drawing dimensions against the parameters', 'pad positions against the footprint'], 'remaining_physical_checks': remaining},
        'publication': {'preview_selected': False, 'download_published': False, 'permitted_scope': 'project-authored geometry; no vendor file copied'},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--receipt', action='store_true', required=True)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    stale = 0
    for data in (receipt(), *map(stack_receipt, STACK_KIND.values())):
        path = RECEIPTS / f'{data["identity"]["asset_id"]}.receipt.json'
        text = json.dumps(data, indent=2) + '\n'
        if not a.check:
            path.write_text(text)
        elif not path.exists() or path.read_text() != text:
            print(f'FAIL {path.name} is stale')
            stale = 1
    if a.check and not stale:
        print('PASS geometry receipts are current')
    return stale


if __name__ == '__main__':
    raise SystemExit(main())
