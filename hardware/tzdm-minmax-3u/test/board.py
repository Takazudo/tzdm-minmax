#!/usr/bin/env python3
"""Checks of the 3U front board and panel with KiCad.

    /usr/bin/python3 hardware/tzdm-minmax-3u/test/board.py
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'shared/test'))
import board_check as C  # noqa: E402


def faults(B) -> dict:
    T, L = B.T, B.L
    front = B.LAYERS[L.F]
    tip, switch = (lambda ref, dy=dy: L.JACKS[ref][1] + dy for dy in (L.TIP, L.SWITCH))

    def bridge(pcb):  # drawn on net A, so only its copper tells
        T.track(pcb, '/FRONT/A_MIN', [(L.JACK_X, tip('J4')), (8.2, tip('J4') + 3.3), (8.2, tip('J5') - 3.3), (L.JACK_X, tip('J5'))], front)

    def closed_switch(pcb):
        T.track(pcb, '/FRONT/A_MAX', [(L.JACK_X, tip('J3')), (8.2, tip('J3') + 3.3), (8.2, switch('J3') - 3.3), (L.JACK_X, switch('J3'))], front)

    return {'a bridge from MIN of set A to input 1 of set B': (bridge, '/FRONT/A_MIN'),
            'an output without its plug pin': (C.cut('/FRONT/B_MAX'), '/FRONT/B_MAX'),
            'missing ground copper': (C.no_ground, 'ground pour on F.Cu'), 'a connected switch pad of an output': (closed_switch, 'J3.TN'),
            'input 1 not on the switch of input 2': (C.cut('/FRONT/A_IN1', lambda t: t.GetLayer() == front), '/FRONT/A_IN1'),
            'input 2 not on the switch of input 1': (C.cut('/FRONT/B_IN2', lambda t: t.GetStart().y == t.GetEnd().y), '/FRONT/B_IN2')}


if __name__ == '__main__':
    raise SystemExit(C.run('tzdm-minmax-3u', (0.5, 0.5), faults))
