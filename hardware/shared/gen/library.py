#!/usr/bin/env python3
"""Project symbol, footprint and 3D model library.

    python3 library.py --ao PATH --central PATH   # rebuild from checkouts of tzdm-ao and tzdm-central at the commits below
    python3 library.py --check     # offline: committed files match the receipt and the generated files
    python3 library.py --check --ao PATH --central PATH   # also rebuild from the checkouts and compare

Symbols, footprints and package models are copies of the tzdm-ao ones with only the library name changed: pads and
drills are untouched. The jack comes from tzdm-central. The fuse, the diode pair, the board connectors, the spacer and the shrouded header are drawn here
from the drawings that their owner bundles cite. The jack model comes from model_geometry.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import spec  # noqa: E402
from core import block  # noqa: E402

LIBDIR = HERE.parent / 'lib'
AO_COMMIT = 'ba6106f16a77505a587bb8daa672a2745f8407d5'
CENTRAL_COMMIT = '70f7b1be24107650977f50a60f91b6d41b603843'
JACK_SYMBOL, JACK_MASTER = 'catalog/symbols/PJ301CM.kicad_sym', f'catalog/footprints/{spec.JACK_FP}.kicad_mod'      # in tzdm-central
AO_LIB = 'hardware/shared/lib/tzdm-ao'
SYM = f'{spec.LIB}.kicad_sym'
WRL = f'{spec.LIB}.3dshapes/{spec.JACK_FP}.wrl'
RECEIPT = 'library-receipts.json'
AMP = ('OPA4197IPWR', 'OPA4991IPWR')      # the quad symbol of tzdm-ao and its name here: the PW package has the same pins (SBOS737, SBOS969F page 8)
SYMBOLS = (AMP[0], 'BAV199-7-F', 'D_Schottky', 'Conn_02x05_Odd_Even', 'R', 'C', 'PWR_FLAG')
OWN_FP = (spec.BOX_FP, spec.PLUG_FP, spec.SOCKET_FP, spec.SPACER_FP)
FOOTPRINTS = sorted({p.footprint.split(':')[1] for s in spec.SHEETS for p in s.parts if p.footprint} - set(OWN_FP))
WRLS = ('IC_SOT-23', 'IC_TSSOP-14_4.4x5.0')
# KiCad 10.0.9 package models as merged meshes for the 3D views; the jack and the header are drawn by model_geometry.py.
MESHES = [f for f in FOOTPRINTS if f != spec.JACK_FP]
MESH_LICENCE = 'KiCad libraries licence: https://www.kicad.org/libraries/license/'

_FONT = '(effects (font (size 1.27 1.27)){})'
POLYFUSE = f"""(symbol "Polyfuse"
    (pin_numbers (hide yes))
    (pin_names (offset 0) (hide yes))
    (exclude_from_sim no) (in_bom yes) (on_board yes)
    (property "Reference" "F" (at 2.54 1.27 0) {_FONT.format(' (justify left)')})
    (property "Value" "Polyfuse" (at 2.54 -1.27 0) {_FONT.format(' (justify left)')})
    (property "Footprint" "" (at 0 0 0) {_FONT.format(' (hide yes)')})
    (property "Datasheet" "" (at 0 0 0) {_FONT.format(' (hide yes)')})
    (property "Description" "Resettable fuse, polymeric positive temperature coefficient" (at 0 0 0) {_FONT.format(' (hide yes)')})
    (symbol "Polyfuse_0_1"
      (rectangle (start -0.762 2.54) (end 0.762 -2.54) (stroke (width 0.254) (type default)) (fill (type none)))
      (polyline (pts (xy 0 2.54) (xy 0 -2.54)) (stroke (width 0) (type default)) (fill (type none)))
      (polyline (pts (xy -1.524 2.54) (xy -1.524 1.524) (xy 1.524 -1.524) (xy 1.524 -2.54)) (stroke (width 0) (type default)) (fill (type none)))
    )
    (symbol "Polyfuse_1_1"
      (pin passive line (at 0 3.81 270) (length 1.27) (name "" {_FONT.format('')}) (number "1" {_FONT.format('')}))
      (pin passive line (at 0 -3.81 90) (length 1.27) (name "" {_FONT.format('')}) (number "2" {_FONT.format('')}))
    )
  )"""

# As in tzdm-mix4: 1 anode, 2 cathode, 3 the common point.
PAIR = """(symbol "BAV99"
    (pin_names (offset 1.016) (hide yes))
    (exclude_from_sim no) (in_bom yes) (on_board yes)
    (property "Reference" "D" (at 0 2.54 0) (effects (font (size 1.27 1.27))))
    (property "Value" "BAV99" (at 0 -2.54 0) (effects (font (size 1.27 1.27))))
    (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
    (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
    (property "Description" "High-speed switching diode pair in series, SOT-23" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
    (symbol "BAV99_1_1"
      (polyline (pts (xy -5.08 0) (xy 5.08 0)) (stroke (width 0.254) (type default)) (fill (type none)))
      (polyline (pts (xy 0 0) (xy 0 -2.54)) (stroke (width 0.254) (type default)) (fill (type none)))
      (polyline (pts (xy -3.81 1.27) (xy -1.27 0) (xy -3.81 -1.27) (xy -3.81 1.27)) (stroke (width 0.254) (type default)) (fill (type none)))
      (polyline (pts (xy -1.27 1.27) (xy -1.27 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))
      (polyline (pts (xy 1.27 1.27) (xy 3.81 0) (xy 1.27 -1.27) (xy 1.27 1.27)) (stroke (width 0.254) (type default)) (fill (type none)))
      (polyline (pts (xy 3.81 1.27) (xy 3.81 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))
      (pin passive line (at -7.62 0 0) (length 2.54) (name "A1" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
      (pin passive line (at 7.62 0 180) (length 2.54) (name "K2" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))
      (pin passive line (at 0 -5.08 90) (length 2.54) (name "K1A2" (effects (font (size 1.27 1.27)))) (number "3" (effects (font (size 1.27 1.27)))))
    )
  )"""
CONNECTOR = f"""(symbol "Conn_01x03"
    (pin_names (offset 1.016))
    (exclude_from_sim no) (in_bom yes) (on_board yes)
    (property "Reference" "P" (at 0 6.35 0) {_FONT.format('')})
    (property "Value" "Conn_01x03" (at 0 -6.35 0) {_FONT.format('')})
    (property "Footprint" "" (at 0 0 0) {_FONT.format(' (hide yes)')})
    (property "Datasheet" "" (at 0 0 0) {_FONT.format(' (hide yes)')})
    (property "Description" "Single-row connector, 3 pins" (at 0 0 0) {_FONT.format(' (hide yes)')})
    (symbol "Conn_01x03_0_1"
      (rectangle (start -2.54 3.81) (end 2.54 -3.81) (stroke (width 0.254) (type default)) (fill (type background)))
    )
    (symbol "Conn_01x03_1_1"
      (pin passive line (at -5.08 2.54 0) (length 2.54) (name "Pin_1" {_FONT.format('')}) (number "1" {_FONT.format('')}))
      (pin passive line (at -5.08 0 0) (length 2.54) (name "Pin_2" {_FONT.format('')}) (number "2" {_FONT.format('')}))
      (pin passive line (at -5.08 -2.54 0) (length 2.54) (name "Pin_3" {_FONT.format('')}) (number "3" {_FONT.format('')}))
    )
  )"""
SPACER = f"""(symbol "Spacer"
    (pin_names (offset 1.016) (hide yes))
    (exclude_from_sim yes) (in_bom yes) (on_board yes)
    (property "Reference" "M" (at 0 6.35 0) {_FONT.format('')})
    (property "Value" "Spacer" (at 0 -6.35 0) {_FONT.format('')})
    (property "Footprint" "" (at 0 0 0) {_FONT.format(' (hide yes)')})
    (property "Datasheet" "" (at 0 0 0) {_FONT.format(' (hide yes)')})
    (property "Description" "Threaded spacer that is soldered to the board" (at 0 0 0) {_FONT.format(' (hide yes)')})
    (symbol "Spacer_0_1"
      (circle (center 0 0) (radius 2.54) (stroke (width 0.254) (type default)) (fill (type background)))
      (circle (center 0 0) (radius 1.27) (stroke (width 0.254) (type default)) (fill (type none)))
    )
    (symbol "Spacer_1_1"
      (pin passive line (at -5.08 0 0) (length 2.54) (name "1" {_FONT.format('')}) (number "1" {_FONT.format('')}))
    )
  )"""


def _footprint(name: str, description: str, kind: str, pads: list[str], body, court, mark) -> str:
    """body and court: (x0, y0, x1, y1) of the outline on Fab and of the courtyard; mark: where the pin 1 dot stands on the silkscreen."""
    x0, y0, x1, y1 = court
    text = lambda key, value, y, layer: (f'  (property "{key}" "{value}" (at {(x0 + x1) / 2:.3f} {y:.3f} 0) (layer "{layer}")'
                                         ' (effects (font (size 1 1) (thickness 0.15))))')

    def rect(layer, box, width):
        a, b, c, d = box
        corners = [(a, b), (c, b), (c, d), (a, d)]
        return [f'  (fp_line (start {p[0]:.3f} {p[1]:.3f}) (end {q[0]:.3f} {q[1]:.3f}) (stroke (width {width}) (type solid)) (layer "{layer}"))'
                for p, q in zip(corners, corners[1:] + corners[:1])]
    dot = [f'  (fp_circle (center {mark[0]:.3f} {mark[1]:.3f}) (end {mark[0] + 0.2:.3f} {mark[1]:.3f}) (stroke (width 0.2) (type solid)) (fill none) (layer "F.SilkS"))'] if mark else []
    return '\n'.join([f'(footprint "{name}"', '  (version 20260206)', '  (generator "tzdm_minmax_library")', '  (generator_version "10.0")', '  (layer "F.Cu")',
                      f'  (descr "{description}")', text('Reference', 'REF**', y0 - 1.0, 'F.Fab'), text('Value', name, y1 + 1.0, 'F.Fab'), f'  (attr {kind})',
                      *rect('F.Fab', body, 0.1), *rect('F.CrtYd', court, 0.05), *dot, *pads, '  (embedded_fonts no)', ')']) + '\n'


def own_footprints() -> dict[str, bytes]:
    hole = lambda n, x, y: (f'  (pad "{n}" thru_hole {"rect" if n == 1 else "circle"} (at {x:g} {y:g}) (size 1.7 1.7) (drill 1.02) (layers "*.Cu" "*.Mask"))')
    grow = lambda b, by=0.25: (b[0] - by, b[1] - by, b[2] + by, b[3] + by)
    out = {}
    # XUNPU box header: pin 1 at the origin, rows down as in KiCad's 2x05 vertical headers. The key slot is on the odd side.
    body = (1.27 - 4.45, 5.08 - 10.15, 1.27 + 4.45, 5.08 + 10.15)
    out[spec.BOX_FP] = _footprint(spec.BOX_FP, 'XUNPU IDC2.54-01-NPZS, 10 pins, shrouded, 20.3 x 8.9 body', 'through_hole',
                                  [hole(2 * r + c + 1, 2.54 * c, 2.54 * r) for r in range(5) for c in (0, 1)], body, grow(body), None)
    # hanxia plug: row along X, pin 2 at the origin; the feet of pins 1 and 3 point up, the foot of pin 2 points down (type A).
    pad = lambda n, x, y: f'  (pad "{n}" smd rect (at {x:g} {y:g}) (size 1.02 3.2) (layers "F.Cu" "F.Mask" "F.Paste"))'
    body = (-3.81, -1.25, 3.81, 1.25)
    out[spec.PLUG_FP] = _footprint(spec.PLUG_FP, 'hanxia HX PZ2.54-1x3P TP, type A: 1x3 surface-mount pin header, land 6.40 over the pads', 'smd',
                                   [pad(1, -2.54, -1.6), pad(2, 0, 1.6), pad(3, 2.54, -1.6)], body, (-4.06, -3.45, 4.06, 3.45), (-3.6, -2.6))
    body = (-4.06, -1.25, 4.06, 1.25)
    out[spec.SOCKET_FP] = _footprint(spec.SOCKET_FP, 'XFCN PM254V-11-03-H85: 1x3 socket, 8.5 high', 'through_hole',
                                     [hole(n + 1, 2.54 * (n - 1), 0) for n in range(3)], body, grow(body), None)
    # Sinhoo spacer: hole 4.22 from the drawing. The land is 6.0 where the drawing asks for 6.2 or more, to stay clear of the jack pads.
    ring = 6.0
    out[spec.SPACER_FP] = _footprint(spec.SPACER_FP, 'Sinhoo SMTSO30120CTJ-B: soldered M3 spacer, 12.0 high, 5.56 body, land 6.0', 'smd',
                                     [f'  (pad "1" thru_hole circle (at 0 0) (size {ring:g} {ring:g}) (drill 4.22) (layers "*.Cu" "F.Mask"))',
                                      f'  (fp_circle (center 0 0) (end {(ring + 4.22) / 4:g} 0) (stroke (width {(ring - 4.22) / 2:g}) (type solid)) (fill none) (layer "F.Paste"))'],
                                     (-2.78, -2.78, 2.78, 2.78), (-3.0, -3.0, 3.0, 3.0), None)
    return {f'{spec.LIB}.pretty/{k}.kicad_mod': v.encode() for k, v in out.items()}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def wrl() -> bytes:
    import model_geometry
    return model_geometry.wrl().encode()


def build(ao: Path, central: Path) -> dict[str, bytes]:
    def show(path):
        return subprocess.run(['git', '-C', str(ao), 'show', f'{AO_COMMIT}:{path}'], check=True, capture_output=True).stdout
    def show_central(path):
        return subprocess.run(['git', '-C', str(central), 'show', f'{CENTRAL_COMMIT}:{path}'], check=True, capture_output=True).stdout
    rename = lambda data: data.replace(b'tzdm-ao', spec.LIB.encode())
    sources = {SYM: f'{AO_LIB}.kicad_sym'}
    sources |= {f'{spec.LIB}.pretty/{f}.kicad_mod': f'{AO_LIB}.pretty/{f}.kicad_mod' for f in FOOTPRINTS if f != spec.JACK_FP}
    sources |= {f'{spec.LIB}.3dshapes/{f}.wrl': f'{AO_LIB}.3dshapes/{f}.wrl' for f in WRLS}
    sources |= {f'packages/{f}.glb': f'hardware/shared/models/kicad-packages/{f}.glb' for f in MESHES}
    raw = {k: show(p) for k, p in sources.items()}
    out = {k: rename(v) if k.endswith('.kicad_mod') else v for k, v in raw.items()}
    text = raw[SYM].decode()
    symbols = [rename(block(text, f'(symbol "{name}"').encode()).decode() for name in SYMBOLS]
    symbols[0] = re.sub(r'"Quad 36V[^"]*"', '"Quad 40V, 4.5 MHz, rail-to-rail input and output operational amplifier, TSSOP-14"',
                        symbols[0].replace(AMP[0], AMP[1]).replace('opa4197.pdf', 'opa4991.pdf'))
    jack = {JACK_SYMBOL: show_central(JACK_SYMBOL), JACK_MASTER: show_central(JACK_MASTER)}
    here = lambda data: data.replace(b'tzdm-central', spec.LIB.encode())
    symbols += [here(block(jack[JACK_SYMBOL].decode(), '(symbol "PJ301CM"').encode()).decode(), POLYFUSE, PAIR, CONNECTOR, SPACER]
    out[SYM] = ('(kicad_symbol_lib\n  (version 20241209)\n  (generator "tzdm_minmax_library")\n  (generator_version "10.0")\n  '
                + '\n  '.join(symbols) + '\n)\n').encode()
    out[WRL] = wrl()
    out[jack_file := f'{spec.LIB}.pretty/{spec.JACK_FP}.kicad_mod'] = here(jack[JACK_MASTER])
    own = own_footprints()
    out |= own
    meshes = json.loads(show('hardware/shared/models/kicad-packages/manifest.json'))['packages']
    receipt = {'source': {'repository': 'https://github.com/Takazudo/tzdm-ao', 'commit': AO_COMMIT},
               'jack_source': {'repository': 'https://github.com/Takazudo/tzdm-central', 'commit': CENTRAL_COMMIT}, 'files': {}}
    for k, v in out.items():
        entry = {'sha256': sha(v)}
        if k in sources:
            entry |= {'from': sources[k], 'source_sha256': sha(raw[k])}
            entry['change'] = 'selected symbols, library name, own symbols from hardware/shared/gen/library.py' if k == SYM else 'library name only' if v != raw[k] else 'none'
        elif k == jack_file:
            entry |= {'from': f'tzdm-central: {JACK_MASTER}', 'source_sha256': sha(jack[JACK_MASTER]), 'change': 'library name only'}
        else:
            entry['generated_by'] = f'hardware/shared/gen/{"library" if k in own else "model_geometry"}.py'
        if k == SYM:
            entry['jack_symbol'] = {'from': f'tzdm-central: {JACK_SYMBOL}', 'source_sha256': sha(jack[JACK_SYMBOL])}
        if k.startswith('packages/'):
            m = meshes[Path(k).stem]
            entry |= {'fidelity': f'family: {m["note"]}; display only, not proven for the fitted part', 'licence': MESH_LICENCE,
                      'step': f'kicad-packages3D 10.0.9 {m["step"]}', 'step_sha256': m['step_sha256']}
        receipt['files'][k] = entry
    return out | {RECEIPT: (json.dumps(receipt, indent=2) + '\n').encode()}


def check() -> list[str]:
    receipt = json.loads((LIBDIR / RECEIPT).read_text())
    problems = [f'{k}: differs from the receipt' for k, v in receipt['files'].items() if sha((LIBDIR / k).read_bytes()) != v['sha256']]
    present = {str(p.relative_to(LIBDIR)) for p in LIBDIR.rglob('*') if p.is_file()}
    problems += [f'{k}: not in the receipt' for k in sorted(present - set(receipt['files']) - {RECEIPT})]
    if (LIBDIR / WRL).read_bytes() != wrl():
        problems.append(f'{WRL}: differs from model_geometry.py')
    problems += [f'{k}: differs from library.py' for k, v in own_footprints().items() if (LIBDIR / k).read_bytes() != v]
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--ao', type=Path)
    ap.add_argument('--central', type=Path)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if not a.check and not (a.ao and a.central):
        ap.error('--ao PATH and --central PATH are required to rebuild')
    files = build(a.ao, a.central) if a.ao and a.central else {}
    if a.check:
        problems = check() + [f'{k}: differs from a rebuild' for k, v in files.items() if (LIBDIR / k).read_bytes() != v]
        for p in problems:
            print('FAIL', p)
        if not problems:
            print('PASS library matches its receipt' + (' and a rebuild from its sources' if files else ''))
        return 1 if problems else 0
    for k, v in files.items():
        (LIBDIR / k).parent.mkdir(parents=True, exist_ok=True)
        (LIBDIR / k).write_bytes(v)
    print(f'{len(files)} files written')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
