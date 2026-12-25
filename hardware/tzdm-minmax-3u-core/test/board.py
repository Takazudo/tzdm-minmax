#!/usr/bin/env python3
"""Checks of the 3U core board with KiCad.

    /usr/bin/python3 hardware/tzdm-minmax-3u-core/test/board.py
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'shared/test'))
import board_check as C  # noqa: E402


def faults(B) -> dict:
    T, L = B.T, B.L
    import route
    if json.loads(route.OUT.read_text())['input_sha256'] != route.digest():
        raise SystemExit('FAIL routes.json was made from another layout; run route.py')
    print('PASS the tracks belong to this layout and circuit')

    def bridge(pcb):  # the two signal pins of one socket, drawn on one net
        x, y, _ = L.CONNECTORS['P2']
        T.track(pcb, '/A_MIN', [(x - 2.54, y), (x, y)], B.LAYERS[L.B])

    def join(pcb):  # an output of set A down to one of set B through the ground plane, where the design has no track
        x, a, b = L.JACK_X, L.CONNECTORS['P2'][1], L.CONNECTORS['P4'][1]
        T.track(pcb, '/A_MAX', [(x, a), (x, b)], B.LAYERS[L.IN2])

    def moved(pcb):
        fp = pcb.FindFootprintByReference('C3')
        fp.SetPosition(T.at(L.REAR['C3'][0], L.REAR['C3'][1] + 3.0))

    inner = lambda t: t.GetLayer() == B.LAYERS[L.IN1]
    return {'two outputs joined at a socket': (bridge, '/A_MIN'), 'set A joined to set B on the ground plane': (join, '/B_MIN'),
            'a cut MAX bus of set B': (C.cut('/B/MAX_BUS'), '/B/MAX_BUS'), 'the inner tracks of +12 V missing': (C.cut('VCC', inner), 'VCC'),
            'a capacitor pushed onto a socket pin': (moved, '/A_MIN'), 'missing ground copper': (C.no_ground, 'ground pour on In2.Cu')}


if __name__ == '__main__':
    raise SystemExit(C.run('tzdm-minmax-3u-core', (0.3, 0.4, 0.65, 0.25), faults))
