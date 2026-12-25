#!/usr/bin/env python3
"""Capacitance of the tracks and pads of the core board to ground: writes strays.json for run.py.

    python3 hardware/shared/sim/strays.py            # after a change of the layout or the tracks
    python3 hardware/shared/sim/strays.py --check    # strays.json belongs to the current tracks

An upper estimate: every track and pad counts as a line over solid ground at the distance of the nearest inner layer (Hammerstad's
microstrip formula), although other tracks interrupt the copper there. Coupling between tracks is not in it.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'tzdm-minmax-3u-core/cad'))
import layout as L  # noqa: E402
import route  # noqa: E402

OUT = HERE / 'strays.json'
# JLCPCB's standard 1.6 mm four-layer stack: 0.21 mm of prepreg between an outer and the next inner layer, relative permittivity 4.4.
HEIGHT, PERMITTIVITY = 0.21, 4.4
VIA_PF = 0.4        # 0.6 mm pad, 0.3 mm hole, 1.6 mm long: pad area on four layers and the barrel


def per_mm(width: float) -> float:
    """pF per mm of a line of this width in mm."""
    u = width / HEIGHT
    e = (PERMITTIVITY + 1) / 2 + (PERMITTIVITY - 1) / 2 / math.sqrt(1 + 12 / u)
    z = 60 / math.sqrt(e) * math.log(8 / u + u / 4) if u <= 1 else 120 * math.pi / math.sqrt(e) / (u + 1.393 + 0.667 * math.log(u + 1.444))
    return math.sqrt(e) / (299.792458 * z) * 1e3


def strays() -> dict[str, float]:
    routes, out = json.loads(route.OUT.read_text()), {}
    for net, _, width, points in routes['tracks']:
        out[net] = out.get(net, 0) + per_mm(width) * sum(math.dist(a, b) for a, b in zip(points, points[1:]))
    for net, *_ in routes['vias']:
        out[net] = out.get(net, 0) + VIA_PF
    for pad in route.copper():
        if pad['net']:
            shape = pad['shape']
            w, h = (shape[3], shape[3]) if shape[0] == 'circle' else (shape[3] - shape[1], shape[4] - shape[2])
            out[pad['net']] = out.get(pad['net'], 0) + per_mm(min(w, h)) * max(w, h)
    return {k: round(v, 2) for k, v in sorted(out.items()) if k not in route.spec.GLOBAL and not k.startswith('/PWR')}


def text() -> str:
    return json.dumps({'method': __doc__.split('\n\n')[2].replace('\n', ' ').strip(), 'routes_sha256': route.hashlib.sha256(route.OUT.read_bytes()).hexdigest(),
                       'picofarad': strays()}, indent=1) + '\n'


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    if not ap.parse_args().check:
        OUT.write_text(text())
        print(OUT.read_text())
        return 0
    if OUT.read_text() != text():
        print('FAIL strays.json does not belong to these tracks: run hardware/shared/sim/strays.py, then run.py')
        return 1
    print('PASS the track capacitances belong to the current tracks')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
