#!/usr/bin/env python3
"""Write every generated file of the 3U front board and panel from layout.py, and the assembly model of the whole module
(KiCad's python + trimesh). The model reads the core board file, so build ../../tzdm-minmax-3u-core first.

    /usr/bin/python3 hardware/tzdm-minmax-3u/cad/build.py [--renders DIR]

--renders also writes KiCad pictures to DIR. They are for looking at and are not committed.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
CAD = Path(__file__).resolve().parent
sys.path[:0] = [str(CAD), str(CAD.parents[1] / 'shared/gen'), str(CAD.parents[1] / 'shared/panel')]
import pcbnew  # noqa: E402

import board_tools as T  # noqa: E402
import exports as X  # noqa: E402
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402
import panel_art as A  # noqa: E402
from panel import PANEL as FACE  # noqa: E402

PCB, PANEL = CAD / f'{L.VARIANT}.kicad_pcb', CAD / f'{L.VARIANT}-panel.kicad_pcb'
CORE = CAD.parents[1] / T.spec.CORE / f'cad/{T.spec.CORE}.kicad_pcb'
NOTES = ('1. Rear surface-mount plugs and spacers. 2. Jacks from the front.', '3. The core board goes onto the plugs, two M3 x 6 screws from its rear.')
LAYERS = {L.F: pcbnew.F_Cu, L.B: pcbnew.B_Cu}


def draw_board():
    board = T.new_board(L.BOARD_T, L.VARIANT, L.REVISION)
    T.place_parts(board, L.VARIANT, L.positions(), L.rear())
    (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
    T.outline(board, x0, y0, x1, y1)
    tracks, vias = L.copper()
    for net, layer, width, points in tracks:
        T.track(board, net, points, LAYERS[layer], width)
    for net, x, y in vias:
        T.via(board, net, x, y)
    T.gnd_pour(board, x0 + L.POUR_INSET, y0 + L.POUR_INSET, x1 - L.POUR_INSET, y1 - L.POUR_INSET)
    silk(board)
    return board


def silk(board):
    """Rear marks beside the sleeve pad of every jack: what it does, and its reference."""
    for name, refs in L.SETS.items():
        for ref, use in zip(refs, ('IN1', 'IN2', 'MAX', 'MIN')):
            y = L.JACKS[ref][1] + (6.4 if ref != 'J8' else 5.4)
            T.text(board, f'{name} {use}', 1.6, y, angle=90)
            T.text(board, ref, 8.2, y)


def draw_panel():
    if faults := A.check(FACE):
        raise SystemExit('FAIL panel print: ' + '; '.join(faults))
    panel = T.new_board(L.PANEL_T, f'{L.VARIANT} panel', L.REVISION)
    T.outline(panel, 0, 0, L.PANEL_W, L.PANEL_H)
    for ref, (x, y, _) in L.JACKS.items():
        T.npth(panel, f'B{ref[1:]}', x, y, L.JACK_BORE_D, ref)
    A.screws_on(panel, FACE)
    A.print_on(panel, FACE)
    return panel


def write(board, path: Path = PCB) -> None:
    T.save(board, path, T.BEHIND_JACKS)


def annotate(svg: Path) -> None:
    """Brackets of the two sets between the views (margins 6 and 12 of the shared drawing)."""
    x, items = 6 + L.BOARD_W + 1.5, []
    for name, refs in L.SETS.items():
        a, b = (12 + L.JACKS[r][1] - L.BOARD_Y[0] for r in (refs[0], refs[-1]))
        a, b = a - 5, b + 5
        items.append(f'<path d="M{x:.2f} {a:.2f}h1.5v{b - a:.2f}h-1.5" style="fill:none;stroke:#111;stroke-width:.25"/>')
        lines = [f'<tspan style="font-weight:bold">Set {name}</tspan>', *(f'{ref} {use}' for ref, use in zip(refs, ('IN 1', 'IN 2', 'MAX', 'MIN')))]
        items += [f'<text x="{x + 2.6:.2f}" y="{(a + b) / 2 - 5.2 + 2.6 * i:.2f}">{t}</text>' for i, t in enumerate(lines)]
    text = svg.read_text()
    svg.write_text(text.replace('\n</svg>', '\n' + '\n'.join(items) + '\n</svg>'))


def build() -> None:
    write(draw_board())
    T.panel_project(PANEL.with_suffix('.kicad_pro'))
    T.save(draw_panel(), PANEL, None)


def core() -> dict:
    """The core board behind this one, for the assembly model."""
    screws = {f'S{ref[1:]}': (T.ORIGIN[0] + at[0], T.ORIGIN[1] + at[1]) for ref, at in L.SPACERS.items()}
    return dict(board=CORE, parts=X.parts(CORE), drop=L.BOARD_T + L.GAP, extra=G.stack_screws(screws, L.BOARD_T, L.GAP))


def export() -> None:
    drawings, fab = CAD / 'drawings', CAD / 'fab'
    drawings.mkdir(exist_ok=True)
    fab.mkdir(exist_ok=True)
    X.gerbers(PCB, fab / 'gerber')
    X.gerbers(PANEL, fab / 'panel-gerber')
    X.bom(PCB, fab / f'{L.VARIANT}-bom.csv')
    X.placement(PCB, fab / f'{L.VARIANT}-placement.csv')
    X.check_placement(PCB, fab / f'{L.VARIANT}-bom.csv', fab / f'{L.VARIANT}-placement.csv')
    assembly = drawings / f'{L.VARIANT}-assembly.svg'
    X.assembly_drawing(PCB, assembly, L.VARIANT, notes_below=NOTES)
    annotate(assembly)
    X.layer_svg(PCB, drawings / 'board-front-copper.svg', 'F.Cu,Edge.Cuts')
    X.layer_svg(PCB, drawings / 'board-rear-copper.svg', 'B.Cu,Edge.Cuts', mirror=True)
    (drawings / 'panel-front.svg').write_text(A.svg(FACE))
    G.write_glb(PCB, A.meshes(FACE, L.BOARD_T + G.FRONT_Z), CAD / f'assembly/{L.VARIANT}-assembly.glb', X.parts(PCB), L.BOARD_T, L.PANEL_T,
                nuts=A.nut_colours(FACE), core=core())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--renders', type=Path)
    a = ap.parse_args()
    build()
    export()
    if a.renders:
        a.renders.mkdir(parents=True, exist_ok=True)
        for pcb, name in ((PCB, 'board'), (PANEL, 'panel')):
            for side, view in (('top', 'front'), ('bottom', 'rear')):
                X.render(pcb, a.renders / f'{name}-{view}.png', side, 600, 1800)


if __name__ == '__main__':
    main()
