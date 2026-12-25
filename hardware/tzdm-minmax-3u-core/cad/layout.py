"""Geometry of the core board: the only maintained source, with stack.py for what both boards share. Standard library only.

Front-view panel millimetres, X right, Y down, origin at the top left corner of the panel. Rear parts are therefore given as
seen through the board. Parts stand on both sides. The board sockets are on the front, in the gap behind the front board; the
power header is on the rear. The tracks are in routes.json, which route.py makes from this file.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'shared/gen'))
from stack import BOARD_H, BOARD_T, BOARD_W, BOARD_X, BOARD_Y, CONNECTORS, HP, HP_PITCH, JACK_X, PANEL_H, PANEL_W, SETS, SPACERS  # noqa: E402, F401

VARIANT = 'tzdm-minmax-3u-core'
REVISION = 'r1'

HEADER_X, HEADER_Y = JACK_X, 58.0   # middle of the header; pins 1-2 (-12 V) at the bottom
SCREW_HOLE_D = 3.4                  # M3, into the spacers of the front board
SCREW_KEEPOUT_D = 6.2               # no parts and no tracks under the spacer or the screw head
HOLES = {f'H{ref[1:]}': (x, y) for ref, (x, y, _) in SPACERS.items()}

F, IN1, IN2, B = 'F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu'
ROUTED = (F, IN1, B)                # routes.json counts these; In2 is the unbroken ground plane and carries no track

# reference: (x, y, KiCad rotation), front side
PARTS = {
    'C1': (3.15, 50.15, 180),
    'C6': (2.1, 77.3, 180),
    'C8': (6.7, 96.65, 180),
    'C9': (7.55, 34.4, 90),
    'C10': (2.2, 31.3, 270),
    'C11': (2, 44.75, 180),
    'C12': (7.55, 39.35, 90),
    'C13': (2.1, 75.35, 180),
    'C14': (7.8, 77.15, 180),
    'C17': (3.6, 94.65, 0),
    'C18': (7.4, 94.55, 0),
    'C19': (7.85, 79.25, 180),
    'C20': (1.35, 80, 270),
    'D1': (7.7, 48.2, 270),
    'D2': (6.05, 66.6, 0),
    'D3': (5.35, 23.55, 270),
    'D10': (7.3, 99.65, 180),
    'D11': (6.85, 105.8, 270),
    'D12': (2.9, 101.6, 180),
    'F2': (1.38, 64.0, 90),
    'R2': (2.35, 18.15, 270),
    'R4': (2.3, 23.65, 270),
    'R7': (2.05, 46.7, 180),
    'R9': (2.35, 27.85, 270),
    'R10': (4.75, 46.55, 90),
    'R11': (5.25, 73.65, 90),
    'R12': (8.25, 73.65, 90),
    'R13': (2.15, 73.4, 180),
    'R16': (3.15, 90.6, 0),
    'R18': (3.25, 96.95, 0),
    'R19': (6.9, 102.65, 0),
    'R20': (3.1, 104.6, 180),
    'R21': (3.3, 92.55, 0),
    'R22': (7.05, 92.55, 0),
    'R24': (6.9, 90.45, 0),
    'R25': (5.55, 87.55, 180),
    'R26': (1.5, 84.25, 270),
    'R27': (4.4, 79.25, 0),
    'U1': (3.5, 37.1, 90),
}
# Rear side
REAR = {
    'C2': (3.3, 72.3, 180),
    'C3': (2.4, 39.1, 90),
    'C4': (1.1, 31.65, 270),
    'C5': (8.8, 77.3, 270),
    'C7': (5.7, 105.55, 270),
    'C15': (7.65, 105.55, 90),
    'C16': (1.65, 103.05, 270),
    'D4': (2.3, 23.55, 270),
    'D5': (6.65, 35.4, 180),
    'D6': (2.3, 35.4, 180),
    'D7': (2.2, 45.65, 90),
    'D8': (7.5, 39.5, 0),
    'D9': (7.5, 89.3, 180),
    'D13': (3.1, 93.5, 270),
    'D14': (7.2, 93.5, 270),
    'F1': (6.75, 46.2, 180),
    'R1': (5.9, 18.5, 0),
    'R3': (5.3, 23.65, 270),
    'R5': (7.25, 32.4, 180),
    'R6': (3.8, 32.4, 180),
    'R8': (4.35, 39.75, 90),
    'R14': (7.85, 72.95, 180),
    'R15': (2.4, 89, 270),
    'R17': (4.35, 88.95, 270),
    'R23': (3.75, 105.55, 270),
    'R28': (1.35, 82.1, 90),
    'U2': (4.2, 77.3, 180),
    'U3': (5.7, 99.75, 90),
}

POWER_NETS = {'/PWR/POS_RAW': 0.4, '/PWR/NEG_RAW': 0.4, '/PWR/POS_D': 0.4, '/PWR/NEG_D': 0.4}
RAIL_NETS = {'VCC': 0.4, 'VEE': 0.4}
SIGNAL, GROUND = 0.2, 0.4
WIDTHS = (SIGNAL, 0.4)
POUR_INSET = 0.4


def positions() -> dict[str, tuple[float, float, float]]:
    return PARTS | REAR | CONNECTORS | {'P5': (HEADER_X - 1.27, HEADER_Y + 5.08, 0)}


def rear() -> set[str]:
    return {*REAR, 'P5'}
