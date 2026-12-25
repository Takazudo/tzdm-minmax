"""Geometry that both boards of the 3U module share: outline, jack column, board connectors and spacers. Standard library only.

Front-view panel millimetres, X right, Y down, origin at the top left corner of the panel, for both boards. The panel carries
the front board on its jacks. The core board stands behind it, on two spacers, with its parts in the gap.
"""
from __future__ import annotations

# Panel height, 2HP width and slot Y: Doepfer A-100 construction details (https://doepfer.de/a100_man/a100m_e.htm).
HP = 2
HP_PITCH = 5.08
PANEL_W, PANEL_H = 9.80, 128.50
BOARD_T = 1.6
BOARD_W, BOARD_H = 9.4, 109.8       # 110 is the project height limit; 0.2 is left for the routed edge
BOARD_X = ((PANEL_W - BOARD_W) / 2, (PANEL_W + BOARD_W) / 2)
BOARD_Y = ((PANEL_H - BOARD_H) / 2, (PANEL_H + BOARD_H) / 2)
GAP = 12.0                          # length of the spacers, between the two boards

SETS = {'A': ('J1', 'J2', 'J3', 'J4'), 'B': ('J5', 'J6', 'J7', 'J8')}      # input 1, input 2, MAX, MIN from the top
JACK_X, JACK_Y0, JACK_PITCH = PANEL_W / 2, 15.40, 13.68
# reference: (x, y, KiCad rotation); rotation 180 has the sleeve pad down, which leaves room for the first jack at the top edge
JACKS = {ref: (JACK_X, round(JACK_Y0 + JACK_PITCH * i, 3), 180.0) for i, ref in enumerate(r for refs in SETS.values() for r in refs)}

# Connector: the jack that it stands behind, between the switch pad and the tip pad. Their uneven spacing, and that of the
# spacers, lets the core board go on one way only.
BEHIND = {'P1': 'J1', 'P2': 'J3', 'P3': 'J5', 'P4': 'J8'}
CONNECTORS = {ref: (JACK_X, round(JACKS[jack][1] - 0.27, 3), 0.0) for ref, jack in BEHIND.items()}     # rotation 0: pin 1 left, ground right
SPACERS = {ref: (6.2, round(JACKS[jack][1] - 0.5, 3), 0.0) for ref, jack in {'M1': 'J2', 'M2': 'J6'}.items()}
