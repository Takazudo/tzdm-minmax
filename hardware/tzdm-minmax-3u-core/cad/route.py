#!/usr/bin/env python3
"""Make the tracks of the core board: writes routes.json from layout.py with the grid router in route.cpp.

    python3 hardware/tzdm-minmax-3u-core/cad/route.py          # needs g++

Only needed after a change of layout.py or of the circuit. build.py reads routes.json, and the board test compares the
digest in it with the current input, so stale tracks are reported. The router comes from tzdm-osc.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
CAD = Path(__file__).resolve().parent
sys.path.insert(0, str(CAD))
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402
import spec  # noqa: E402

OUT = CAD / 'routes.json'
STEP = 0.1
FRONT, REAR, ALL = 1, 4, 7          # bits of L.ROUTED


def copper() -> list[dict]:
    """Every pad: net, routed layers it is on, shape."""
    nets, out, rear, placed = spec.nets(L.VARIANT), [], L.rear(), spec.placed(L.VARIANT)
    for ref, (x, y, rot) in sorted(L.positions().items()):
        fp = placed[ref]['footprint']
        for name, pad in G.pads(fp).items():
            out.append(dict(ref=ref, pad=name, net=nets[ref, name], layers=ALL if pad['drill'] else REAR if ref in rear else FRONT, through=pad['drill'] > 0,
                            shape=G.place(G.pad_shape(name, fp), x, y, rot, ref in rear)))
    return out


def _shape(s) -> str:
    return f'0 {s[1]:.4f} {s[2]:.4f} {s[3] / 2:.4f} 0' if s[0] == 'circle' else '1 ' + ' '.join(f'{v:.4f}' for v in s[1:])


def problem() -> tuple[str, list[str]]:
    pads = copper()
    names = sorted({p['net'] for p in pads if p['net']})
    number = {n: i for i, n in enumerate(names)}
    rows = [f'{L.BOARD_X[0]} {L.BOARD_Y[0]} {L.BOARD_X[1]} {L.BOARD_Y[1]} {len(L.WIDTHS)}', ' '.join(str(w / 2) for w in L.WIDTHS), str(len(pads))]
    # An open pin gets a number of its own, so nothing connects to it.
    rows += [f'{number[p["net"]] if p["net"] else 1000 + i} {p["layers"]} {_shape(p["shape"])}' for i, p in enumerate(pads)]
    blocks = [f'7 0 0 {x} {y} {L.SCREW_KEEPOUT_D / 2 + 0.05} 0' for x, y in L.HOLES.values()]
    routes, owner = [], []                      # (name, net, width, layers, plane, via cost, pads)

    def add(name, net, width, layers, plane, via, members):
        routes.append(f'{name} {number[net]} {L.WIDTHS.index(width)} {layers} {int(plane)} {via} {len(members)} {" ".join(map(str, members))}')
        owner.append(net)
    members = {n: [i for i, p in enumerate(pads) if p['net'] == n] for n in names}
    for i in members[spec.GND]:
        if not pads[i]['through']:
            add(f'GND:{pads[i]["ref"]}.{pads[i]["pad"]}', spec.GND, L.GROUND, pads[i]['layers'], True, 1, [i])
    span = lambda net: sum(max(c) - min(c) for c in zip(*[pads[i]['shape'][1:3] for i in members[net]]))
    rails = {**L.POWER_NETS, **L.RAIL_NETS}
    for net, width in rails.items():
        add(net, net, width, ALL, False, 25, members[net])
    for net in sorted((n for n in names if n not in rails and n != spec.GND and len(members[n]) > 1), key=span):
        add(net, net, L.SIGNAL, ALL, False, 15, members[net])
    # Room for the thermal spokes of the ground pins and for the inner copper around them.
    others = [i for i, n in enumerate(owner) if n != spec.GND]
    soft = [f'6 1.6 7 {_shape(p["shape"])} {len(others)} {" ".join(map(str, others))}' for p in pads if p['through'] and p['net'] == spec.GND]
    rows += [str(len(blocks)), *blocks, str(len(routes)), *routes, str(len(soft)), *soft]
    return '\n'.join([*rows, str(number[spec.GND])]) + '\n', owner


def digest() -> str:
    return hashlib.sha256(problem()[0].encode() + (CAD / 'route.cpp').read_bytes()).hexdigest()


def main() -> int:
    text, owner = problem()
    widths = {**{n: L.SIGNAL for n in owner}, spec.GND: L.GROUND, **L.POWER_NETS, **L.RAIL_NETS}
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / 'in').write_text(text)
        subprocess.run(['g++', '-O2', '-std=c++17', '-o', d / 'route', CAD / 'route.cpp'], check=True)
        if subprocess.run([d / 'route', d / 'in', d / 'out']).returncode:
            print('FAIL routing is not complete; routes.json is unchanged')
            return 1
        tracks, vias = [], []
        for line in (d / 'out').read_text().splitlines():
            kind, *v = line.split()
            v = [int(x) for x in v]
            mm = [round(x * STEP, 1) for x in v]
            if kind == 'track':
                tracks.append([owner[v[0]], L.ROUTED[v[1]], widths[owner[v[0]]], [[a, b] for a, b in zip(mm[2::2], mm[3::2])]])
            elif kind == 'via':
                vias.append([owner[v[0]], *mm[1:]])
            else:
                vias.append([spec.GND, *mm])
    lines = lambda rows: ',\n'.join('  ' + json.dumps(r) for r in rows)
    OUT.write_text(f'{{"input_sha256": "{digest()}",\n "tracks": [\n{lines(tracks)}],\n "vias": [\n{lines(vias)}]}}\n')
    print(f'{len(tracks)} tracks, {len(vias)} vias')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
