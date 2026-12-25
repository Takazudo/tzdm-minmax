#!/usr/bin/env python3
"""End-to-end check of the shared board tools on throwaway boards (KiCad's python + trimesh).

    /usr/bin/python3 hardware/shared/test/test_tools.py [--keep DIR]

Builds a widely spaced trial board and panel per board of the project in a temporary copy of the hardware folder: every
part placed, parts on both sides, ground poured and one net routed. It then requires that only the unrouted nets
are reported, that the board nets match the specification, that a second build has identical bytes, that the
assembly model, parts list and placement file hold every part, and that a missing track, a short between outputs and
a part under a terminal are reported. The trial spacing is not a design: each variant's own geometry lives in
its cad folder.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
from pathlib import Path
import shutil
import struct
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]


# The part on the front whose pin starts the routed net, the pin that ends it, two pins to short, and the names in the DRC report.
TRIAL = {'tzdm-minmax-3u': (('J3', 'T'), ('P2', '2'), ('J3', 'T'), ('J4', 'T'), 'A_MAX]', 'A_MIN]'),
         'tzdm-minmax-3u-core': (('P1', '2'), ('R1', '1'), ('P2', '2'), ('P4', '2'), 'A_MAX]', 'B_MIN]')}


def on_rear(T, variant: str, others: list[str]) -> set[str]:
    """The front board has everything but the jacks on its rear. The core board has parts on both sides."""
    return set(others) if variant != T.spec.CORE else {'P5', *(r for r in others[1::2])} - {'R1'}


def build(T, cad: Path, variant: str, fault: str = ''):
    placed, nets = T.spec.placed(variant), T.spec.nets(variant)
    start, end, one, two, *_ = TRIAL[variant]
    jacks = [r for r, p in placed.items() if p['MPN'] in ('HYCW-PJ301CM-146B', 'PM254V-11-03-H85')]
    others = [r for r in placed if r not in jacks]
    rear = on_rear(T, variant, others)
    positions = {r: (8.0, 10.0 + 16.0 * i, 0.0) for i, r in enumerate(jacks)}
    # The others in columns beside the jacks, turned through all four directions.
    positions |= {r: (22.0 + 16.0 * (i % 3), 18.0 + 16.0 * (i // 3), 90.0 * (i % 4)) for i, r in enumerate(others)}
    height = max(y for _, y, _ in positions.values()) + 14.0
    board = T.new_board(1.6, f'{variant} tool trial', 'trial')
    T.place_parts(board, variant, positions, rear)
    T.outline(board, 0, 0, 62, height)
    pads = {(fp.GetReference(), p.GetNumber()): (p.GetPosition().x / 1e6 - T.ORIGIN[0], p.GetPosition().y / 1e6 - T.ORIGIN[1])
            for fp in board.GetFootprints() for p in fp.Pads()}
    if fault != 'open':
        (ax, ay), (bx, by) = pads[start], pads[end]
        layer = T.pcbnew.B_Cu if end[0] in rear else T.pcbnew.F_Cu
        T.track(board, nets[start], [(ax, ay), (ax, ay + 3.0), (15.0, ay + 3.0), (15.0, by - 5.0), (bx, by - 5.0), (bx, by)], layer)
    if fault == 'short':
        (ax, ay), (bx, by) = pads[one], pads[two]
        T.track(board, nets[one], [(ax, ay), (ax, ay + 3.0), (2.0, ay + 3.0), (2.0, by + 3.0), (bx, by + 3.0), (bx, by)])
    T.gnd_pour(board, 0.5, 0.5, 61.5, height - 0.5)
    for i in range(int(height // 8) - 1):
        T.via(board, T.spec.GND, 60.0, 8.0 * i + 6.0)
    T.text(board, 'TRIAL', 56, 2.0)
    pcb, panel = cad / f'{variant}.kicad_pcb', cad / f'{variant}-panel.kicad_pcb'
    T.save(board, pcb, T.BEHIND_JACKS)
    front = T.new_board(1.6, f'{variant} panel trial', 'trial')
    T.outline(front, -1, -1, 63, height + 1)
    for r in jacks:
        T.npth(front, f'H{r[1:]}', *positions[r][:2], 6.2, r)
    T.panel_project(panel.with_suffix('.kicad_pro'))
    T.save(front, panel, None)
    return pcb, panel


UNROUTED = 'unconnected_items: '


def wanted(nets: dict) -> dict[str, set]:
    out: dict[str, set] = {}
    for pin, net in nets.items():
        out.setdefault(net, set()).add(pin)
    return {net: pins for net, pins in out.items() if net and len(pins) > 1}


def exercise(T, X, G, verify, work: Path, variant: str) -> None:
    cad = work / 'hardware' / variant / 'cad'
    project = (cad / f'{variant}.kicad_pro').read_bytes()
    pcb, panel = build(T, cad, variant)
    drc = T.drc(pcb)
    findings = [f for f in drc if not f.startswith(UNROUTED)] + T.drc(panel, parity=False)
    start, end, _, _, *names = TRIAL[variant]
    if {n: p for n, p in T.pad_nets(pcb).items() if len(p) > 1} != wanted(T.spec.nets(variant)):
        findings.append('nets on the board differ from the specification')
    findings += [f for f in drc if f.startswith(UNROUTED) and ('[GND]' in f or (f'of {start[0]}' in f and f'of {end[0]}' in f))]
    if findings:
        raise SystemExit(f'FAIL {variant}:\n  ' + '\n  '.join(findings))
    first = (pcb.read_bytes(), panel.read_bytes())
    build(T, cad, variant)
    assert (pcb.read_bytes(), panel.read_bytes()) == first, 'second build differs'
    assert (cad / f'{variant}.kicad_pro').read_bytes() == project, 'project file changed'
    out = work / 'out' / variant
    out.mkdir(parents=True)
    placed, kinds = X.parts(pcb), {r: p['MPN'] for r, p in T.spec.placed(variant).items()}
    assert {r: p['mpn'] for r, p in placed.items()} == kinds, 'parts on the board differ from the specification'
    solids = [f for p in placed.values() for f in G.placed_features(p, 1.6, 1.6)]
    assert not G.conflicts(solids), G.conflicts(solids)
    assert len({p['rear'] for p in placed.values()}) == 2, 'the trial has parts on one side only'
    # A part of the other side under the terminals of the first one
    first_part = placed[start[0]]
    other = next(p for p in placed.values() if p['rear'] != first_part['rear'])
    at = {n: G.place(('circle', *p['at'], 0), first_part['x'], first_part['y'], first_part['rot'], first_part['rear'])[1:3] for n, p in G.pads(first_part['footprint']).items()}[start[1]]
    under = dict(other, x=at[0], y=at[1], ref='under')
    if not any('terminal-' in c and 'under' in c for c in G.conflicts(G.placed_features(under, 1.6) + solids)):
        raise SystemExit(f'FAIL {variant}: a part under a terminal was not reported')
    for name in ('a.glb', 'b.glb'):
        G.write_glb(pcb, panel, out / name, placed, 1.6, 1.6)
    glb = (out / 'a.glb').read_bytes()
    assert glb == (out / 'b.glb').read_bytes(), 'second model differs'
    nodes = {n.get('name', '') for n in json.loads(glb[20:20 + struct.unpack('<I', glb[12:16])[0]])['nodes']}
    body = {'J': 'body', 'P': 'insulator', 'M': 'spacer'}
    want = {f'{r}~{body.get(r[0], "package")}~{"rear" if p["rear"] else "front"}~{"derived" if r[0] in body else "family"}' for r, p in placed.items()}
    assert want <= nodes, f'missing from the model: {sorted(want - nodes)}'
    files, wanted_paste = X.gerbers(pcb, out / 'gerber'), ('F_Paste', 'B_Paste') if variant == T.spec.CORE else ('B_Paste',)
    assert all(any(paste in f for f in files) for paste in wanted_paste), f'a paste layer is missing: {files}'
    X.bom(pcb, out / 'bom.csv')
    X.placement(pcb, out / 'placement.csv')
    X.check_placement(pcb, out / 'bom.csv', out / 'placement.csv')
    X.assembly_drawing(pcb, out / 'assembly.svg', variant)
    X.layer_svg(pcb, out / 'rear.svg', 'B.Cu,B.Silkscreen,Edge.Cuts', mirror=True)
    X.render(pcb, out / 'rear.png', 'bottom', 600, 900)
    print(f'PASS {variant}: only unrouted nets reported, parity clean, rebuild identical, {len(placed)} parts in the model and lists')
    for fault, want in {'open': (UNROUTED, f'of {start[0]}', f'of {end[0]}'), 'short': tuple(names)}.items():
        broken, _ = build(T, cad, variant, fault)
        if not any(all(w in f for w in want) for f in T.drc(broken)):
            raise SystemExit(f'FAIL {variant}: {fault} was not reported')
    print(f'PASS {variant}: rejects a missing track, a short between two outputs and a part under a terminal')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--keep', type=Path, help='new directory to keep the trial files in')
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as d:
        work = a.keep or Path(d) / 'work'
        shutil.copytree(ROOT / 'hardware', work / 'hardware')
        sys.path.insert(0, str(work / 'hardware/shared/gen'))
        import board_tools
        import exports
        import model_geometry
        import verify
        jobs = [multiprocessing.get_context('fork').Process(target=exercise, args=(board_tools, exports, model_geometry, verify, work, v))
                for v in board_tools.spec.VARIANTS]
        for job in jobs:
            job.start()
        for job in jobs:
            job.join()
    return 1 if any(job.exitcode for job in jobs) else 0


if __name__ == '__main__':
    raise SystemExit(main())
