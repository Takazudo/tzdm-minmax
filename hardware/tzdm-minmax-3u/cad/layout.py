"""Geometry of the 3U front board and panel: the only maintained source, with stack.py for what both boards share. Standard library only.

Front-view panel millimetres, X right, Y down, origin at the top left corner of the panel. Rear parts and tracks are
therefore given as seen through the board. The board carries the jacks on the front, and on the rear the plugs and spacers
that hold the core board (../../tzdm-minmax-3u-core).
"""
from __future__ import annotations

import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'shared/gen'))
import spec  # noqa: E402
from stack import (BEHIND, BOARD_H, BOARD_T, BOARD_W, BOARD_X, BOARD_Y, CONNECTORS, GAP, HP, HP_PITCH, JACK_PITCH, JACK_X,  # noqa: E402, F401
                   JACKS, PANEL_H, PANEL_W, SETS, SPACERS)

VARIANT = 'tzdm-minmax-3u'
REVISION = 'r1'

PANEL_T = 1.5                       # black anodised aluminium: https://tzdm.zudolab.dev/docs/architecture/panels/
FIX_L, FIX_D = 5.2, 3.2             # M3 slots, long side across the panel
FIX = {'H1': (6.295, 3.0), 'H2': (3.505, 125.5)}    # top right and bottom left; logo and name use the other two corners
JACK_BORE_D = 7.0                   # thread 6.0; the washer in front hides the rest: https://tzdm.zudolab.dev/docs/architecture/panels/

F, B = 'F.Cu', 'B.Cu'
SIGNAL = 0.3
TIP, SWITCH = -4.5, 3.5             # pads of a jack, from its axis
PIN_X, PIN_Y = 2.54, 1.6            # pads of a plug, from its middle: pin 1 left and down, pin 2 up at the tip pad of its jack, pin 3 right and down
LINK_X = 1.4                        # input 1 to the switch of input 2: down the front, left of the pads of the jacks
STITCH = [(8.3, 23.0), (8.3, 36.7), (8.3, 50.4), (8.3, 64.0), (8.3, 77.7), (8.3, 91.4), (8.3, 105.1), (8.3, 118.0)]


def positions() -> dict[str, tuple[float, float, float]]:
    return JACKS | CONNECTORS | SPACERS


def rear() -> set[str]:
    return {*CONNECTORS, *SPACERS}


def copper():
    """(tracks, vias) of the whole board. Tracks: (net, layer, width, points). Vias: (net, x, y)."""
    tracks, left = [], JACK_X - PIN_X
    tip, switch = (lambda ref, dy=dy: JACKS[ref][1] + dy for dy in (TIP, SWITCH))

    def add(net, layer, *points):
        tracks.append((f'/FRONT/{net}', layer, SIGNAL, list(points)))
    names = dict(zip((r for refs in SETS.values() for r in refs), spec.SIGNALS))
    for plug, own in BEHIND.items():        # pin 2 to the tip of the jack in front of it
        add(names[own], B, (JACK_X, CONNECTORS[plug][1] - PIN_Y), (JACK_X, tip(own)))
    for (one, two, *_), plug in zip(SETS.values(), ('P1', 'P3')):       # each input also feeds the switch contact of the other one
        pin, down, side = CONNECTORS[plug][1] + PIN_Y, switch(one), JACK_X - LINK_X
        add(names[two], B, (left, pin), (left, tip(two) - PIN_X), (JACK_X, tip(two)))
        add(names[two], B, (left, down), (JACK_X, down))
        add(names[one], F, (JACK_X, tip(one)), (LINK_X, tip(one) + side), (LINK_X, switch(two) - side), (JACK_X, switch(two)))
    for plug, to in (('P2', 'J4'), ('P4', 'J7')):       # pin 1 to the other output of the set, past the sleeve pads
        pin, end = CONNECTORS[plug][1] + PIN_Y, tip(to)
        add(names[to], B, (left, pin), (left, end + math.copysign(PIN_X, pin - end)), (JACK_X, end))
    return tracks, [(spec.GND, x, y) for x, y in STITCH]


POUR_INSET = 0.4
