"""Checks that every 3U board goes through (KiCad's python): rebuild, design rules, nets of the module, copper isolation, faults.

Each board's test/board.py calls run() with its own faults."""
from __future__ import annotations

import filecmp
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[3]
SOURCES = {'layout.py', 'panel.py', 'build.py', 'route.py', 'route.cpp', 'routes.json', 'fp-lib-table', 'sym-lib-table'}


def tree(cad: Path) -> set[str]:
    return {f.relative_to(cad).as_posix() for f in cad.rglob('*') if f.is_file() and f.suffix not in ('.pyc', '.kicad_prl', '.lck')}


def run(variant: str, pour: tuple[float, ...], faults) -> int:
    """pour: least share of the ground pour on each copper layer, front to rear. faults(build module): {label: (change(board), text of the copper finding)}."""
    sources = SOURCES | {f'{variant}.kicad_pro', f'{variant}.kicad_sch'}
    committed = REPO / 'hardware' / variant / 'cad'
    with tempfile.TemporaryDirectory() as d:
        shutil.copytree(REPO / 'hardware', Path(d) / 'hardware')
        cad = Path(d) / 'hardware' / variant / 'cad'
        for name in tree(cad) - sources:
            (cad / name).unlink()
        sys.path[:0] = [str(cad), str(Path(__file__).resolve().parent)]
        import build as B
        import copper
        T, L = B.T, B.L

        B.build()
        B.export()
        if tree(cad) != tree(committed):
            raise SystemExit(f'FAIL generated files differ: {sorted(tree(cad) ^ tree(committed))}')
        _, changed, errors = filecmp.cmpfiles(cad, committed, sorted(tree(cad)), shallow=False)
        if changed or errors:
            raise SystemExit(f'FAIL rebuild differs from the committed files: {changed + errors}')
        print(f'PASS rebuild: {len(tree(cad) - sources)} generated files are identical')

        module = T.spec.MODULE[variant]
        assert L.SETS == T.spec.SETS, 'the jacks of the sets differ from the specification'
        import verify
        nets = T.spec.nets(variant)
        boards = [T.pad_nets(cad.parents[1] / v / f'cad/{v}.kicad_pcb') for v in T.spec.MODULES[module]]
        findings = T.drc(B.PCB) + verify.check_nets(module, boards) + copper.check(B.PCB, nets, pour)
        findings += [f'{ref} is on the other side than in the layout' for ref, p in B.X.parts(B.PCB).items() if p['rear'] != (ref in L.rear())]
        if hasattr(B, 'PANEL'):
            findings += T.drc(B.PANEL, parity=False)
        if findings:
            raise SystemExit('FAIL\n  ' + '\n  '.join(findings))
        print('PASS design rules with schematic parity: 0 violations, 0 unconnected; pad nets of both boards together pass the circuit rules')
        print(f'PASS copper traced without net names: {len(set(nets.values()) - {None})} separate nets, every open pin alone, ground poured on every layer')

        for label, (change, want) in faults(B).items():
            pcb = B.draw_board()
            change(pcb)
            B.write(pcb)
            seen, rules = [f for f in copper.check(B.PCB, nets, pour) if want in f], T.drc(B.PCB)
            if not seen or not rules:
                raise SystemExit(f'FAIL accepts {label}: copper {seen}, design rules {rules}')
            print(f'PASS rejects {label}: {seen[0]}; design rules report {len(rules)}')
    return 0


def no_ground(pcb):
    for z in list(pcb.Zones()):
        if not z.GetIsRuleArea():
            pcb.Delete(z)


def cut(net: str, only=lambda track: True):
    """Fault: the tracks of a net are missing."""
    def change(pcb):
        for t in list(pcb.GetTracks()):
            if t.GetNetname() == net and only(t):
                pcb.Delete(t)
    return change
