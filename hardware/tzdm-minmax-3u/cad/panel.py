"""Names and signal path printed on the panel. The positions come from layout.py; panel_art.py draws the rest."""
from __future__ import annotations

import layout as L
import panel_art as A

NAMES = [(ref, kind, f'{group}{name}' if kind == 'in' else name) for group, refs in L.SETS.items()
         for ref, (kind, name) in zip(refs, (('in', '1'), ('in', '2'), ('out', 'MAX'), ('out', 'MIN')))]
# The owner wants the names under the jacks of this module. Below the last one only a one-line module name fits.
PANEL = A.Panel(
    'minmax', L.PANEL_W, L.PANEL_H, [A.Part(ref, kind, *L.JACKS[ref][:2], name, L.JACK_BORE_D, dy=5.5, size=2.0) for ref, kind, name in NAMES],
    [list(refs) for refs in L.SETS.values()], one_line_name=True)     # from the inputs down through the outputs; 2HP has no room for a line beside the jacks
