#!/usr/bin/env python3
"""Schematic gate for all boards, from KiCad's own ERC and netlist exports.

    python3 verify.py [--mutate]

check_nets() traces the circuit from the jacks and the header with the data sheet pin numbers below, without reading
the specification: it also runs on a board's pad nets. The module has two boards: join() first merges their nets through the
connector pins that meet, so that the rules see the whole module. The netlist is then compared with the specification, and every
part with the component inventory. --mutate breaks a copy once per rule and requires the matching finding.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import spec  # noqa: E402

REPO = HERE.parents[2]
KICAD = '10.0.9'
INVENTORY = REPO / '.claude/skills/component-spec-audit/references/inventory.json'

# Data sheet pins. OPA4991 PW package (TI SBOS969F, page 8): out, in-, in+ per section; V+ 4, V- 11.
OPA = {'A': ('1', '2', '3'), 'B': ('7', '6', '5'), 'C': ('8', '9', '10'), 'D': ('14', '13', '12')}
OPA_VP, OPA_VM = '4', '11'
CLAMP_A1, CLAMP_K2, CLAMP_MID = '1', '2', '3'       # BAV199 (Diodes DS30232): anode 1, cathode 2, series midpoint 3
PAIR_A1, PAIR_K2, PAIR_MID = '1', '2', '3'          # BAV99 (Nexperia BAV99_SER): the same order
CATHODE, ANODE = '1', '2'                           # D_SMA footprint: pad 1 is the cathode band
HEADER = {'-12': ('1', '2'), 'gnd': ('3', '4', '5', '6', '7', '8'), '+12': ('9', '10')}  # Doepfer A-100 10-pin bus
KINDS = {'HYCW-PJ301CM-146B': 'jack', 'OPA4991IPWR': 'opamp', 'BAV199-7-F': 'clamp', 'BAV99,215': 'pair', 'SS14-E3/61T': 'schottky', '1206L016WR': 'fuse',
         'IDC2.54-01-05PZS': 'header', 'HX PZ2.54-1x3P TP-YQ': 'link', 'PM254V-11-03-H85': 'link', 'SMTSO30120CTJ-B': 'spacer',
         'RC0603FR-072M49L': '2.49M', 'RC0603FR-0722KL': '22k', 'RC0603FR-074K7L': '4.7k', 'RC1206FR-071KL': '1k',
         'CC0603JRNPO9BN470': '47p', 'CC0603JRNPO9BN561': '560p', 'CC0603KRX7R9BB104': '100n', 'CL31A106KBHNNNE': '10u'}
FIELDS = ('MPN', 'Manufacturer', 'LCSC')


def kicad(*args) -> str:
    r = subprocess.run(['kicad-cli', *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f'kicad-cli {" ".join(map(str, args))} failed: {r.stdout}{r.stderr}')
    return r.stdout.strip()


def read_netlist(path: Path):
    """({net name: set of (ref, pin)}, {ref: (MPN, manufacturer, LCSC code, footprint)})."""
    root = ET.parse(path).getroot()
    nets = {n.get('name'): {(x.get('ref'), x.get('pin')) for x in n.iter('node')} for n in root.iter('net')}
    parts = {c.get('ref'): (*(c.findtext(f'fields/field[@name="{f}"]') or '' for f in FIELDS), c.findtext('footprint').split(':')[-1])
             for c in root.iter('comp')}
    return nets, parts


class Trace:
    """Follows nets through parts, and collects findings instead of stopping."""

    def __init__(self, nets, kinds):
        self.nets, self.kinds, self.errors = nets, kinds, []
        self.at = {node: name for name, nodes in nets.items() for node in nodes}

    def need(self, ok, message):
        if not ok:
            self.errors.append(message)
        return ok

    def on(self, net, kind):
        """Pins of one kind of part on a net."""
        return sorted(n for n in self.nets.get(net, ()) if self.kinds.get(n[0]) == kind)

    def through(self, net, kind, label):
        """(reference, net on the other side) of the only two-pin part of this kind on a net."""
        found = self.on(net, kind)
        if not self.need(len(found) == 1, f'{label}: expected one {kind} on {net}, found {[r for r, _ in found]}'):
            return None, None
        ref, pin = found[0]
        return ref, self.at.get((ref, '2' if pin == '1' else '1'))

    def members(self, net, want, label):
        self.need(self.nets.get(net, set()) == set(want),
                  f'{label}: {net} holds {sorted(self.nets.get(net, set()) ^ set(want))} more or less than expected')


def join(boards: list[dict[str, set]]) -> tuple[dict[str, set], list[str]]:
    """Nets of a module from {net name: {(ref, pin)}} of each of its boards, and the findings about the connectors between them.

    Pin n of a plug meets pin n of the socket with the same reference. The names of the first board win, and the pins of the
    connectors and spacers drop out. The ground names of two boards mean the same net only because connector pins join them."""
    if len(boards) == 1:
        return boards[0], []
    front, core = boards
    errors, links = [], {(ref, str(n)) for ref, pins in spec.CONNECTORS.items() for n in range(1, len(pins) + 1)}
    for name, board in (('front', front), ('core', core)):
        have = {n for nodes in board.values() for n in nodes if n[0] in spec.CONNECTORS}
        if have != links:
            errors.append(f'connector pins of the {name} board differ: {sorted(have ^ links)}')
    out = {name: set(nodes) for name, nodes in front.items()}
    for name, nodes in core.items():
        pins = nodes & links
        touched = [k for k, v in out.items() if v & pins]
        for other in touched[1:]:
            errors.append(f'{name} of the core board joins {touched[0]} and {other} of the front board')
        for k in touched:
            out[k] |= nodes
        if not touched:
            if name in out:
                errors.append(f'{name} of the two boards is not joined by a connector')
                name += ' (core)'
            out[name] = set(nodes)
    ground = [ref for ref, pins in spec.CONNECTORS.items() if any((ref, str(n)) in front.get(spec.GND, ()) and (ref, str(n)) in core.get(spec.GND, ()) for n in range(1, len(pins) + 1))]
    if ground != list(spec.CONNECTORS):
        errors.append(f'connectors with a ground pin: {ground}, expected all')
    drop = {*spec.CONNECTORS, 'M1', 'M2'}
    return {k: {n for n in v if n[0] not in drop} for k, v in out.items()}, errors


def module_parts(module: str) -> dict[str, dict]:
    """Parts of all boards of a module without the connectors and spacers between them."""
    return {ref: p for board in spec.MODULES[module] for ref, p in spec.placed(board).items() if KINDS[p['MPN']] not in ('link', 'spacer')}


def check_nets(module: str, boards: list[dict[str, set]], kinds: dict[str, str] | None = None) -> list[str]:
    """Findings of the circuit rules on {net name: {(ref, pin)}} of each board of a module, from schematics or from board pads."""
    kinds = kinds or {ref: KINDS[p['MPN']] for ref, p in module_parts(module).items()}
    nets, joints = join(boards)
    t = Trace(nets, kinds)
    t.errors += joints
    gnd, vcc, vee = spec.GLOBAL
    header = [r for r, k in kinds.items() if k == 'header']
    t.need(len(header) == 1, f'expected one header, found {header}')
    rail = {name: {t.at.get((header[0], p)) for p in pins} for name, pins in HEADER.items()}
    t.need(rail['gnd'] == {gnd}, f'header ground pins are on {rail["gnd"]}')
    for name, supply, first, second in (('+12', vcc, ANODE, CATHODE), ('-12', vee, CATHODE, ANODE)):
        if not t.need(len(rail[name]) == 1, f'header {name} V pins are on {rail[name]}'):
            continue
        raw = next(iter(rail[name]))
        ref, middle = t.through(raw, 'schottky', f'{name} V entry')
        if ref is None:
            continue
        t.need(t.at.get((ref, first)) == raw and t.at.get((ref, second)) == middle, f'{name} V entry: {ref} is reversed')
        t.members(raw, [(header[0], p) for p in HEADER[name]] + [(ref, first)], f'{name} V entry')
        fuse, end = t.through(middle, 'fuse', f'{name} V entry')
        t.need(end == supply, f'{name} V entry: the fuse feeds {end}, not {supply}')
        t.members(middle, [(ref, second), (fuse, '1')], f'{name} V entry')
        bulk = [r for r, _ in t.on(supply, '10u') if {t.at.get((r, '1')), t.at.get((r, '2'))} == {supply, gnd}]
        t.need(len(bulk) == 1, f'{supply} has bulk capacitors {bulk}')

    owner, used = {}, {}
    for name, (one, two, *outs) in spec.SETS.items():
        tips = {jack: t.at.get((jack, 'T')) for jack in (one, two, *outs)}
        mine = {one, two, *outs}
        buses = {'MAX': set(), 'MIN': set()}
        returns = {'MAX': [], 'MIN': []}
        for jack, other in ((one, two), (two, one)):
            label, tip = f'set {name} {jack}', tips[jack]
            load, end = t.through(tip, '2.49M', f'{label}, jack side')
            t.need(end == gnd, f'{label}: the 2.49M load ends on {end}')
            series, node = t.through(tip, '4.7k', label)
            t.members(tip, [(jack, 'T'), (other, 'TN'), *(n for n in nets.get(tip, ()) if n[0] in (load, series))], f'{label} tip')
            t.need(t.at.get((jack, 'TN')) == tips[other], f'{jack}: switch contact is on {t.at.get((jack, "TN"))}, expected the tip of {other}')
            clamps = t.on(node, 'clamp')
            t.need([p for _, p in clamps] == [CLAMP_MID], f'{label}: clamp pins {clamps} behind the series resistor')
            for d, _ in clamps:
                t.need(t.at.get((d, CLAMP_A1)) == vee and t.at.get((d, CLAMP_K2)) == vcc, f'{label}: clamp {d} is not between the rails')
            cells = {}
            for u, s, o, i in sections(t, node, label, 2):
                drive, sense = t.at.get((u, o)), t.at.get((u, i))
                pairs = t.on(drive, 'pair')
                if not t.need(len(pairs) == 1 and pairs[0][1] == PAIR_MID, f'{label}: diode pins {pairs} at the output of {u}{s}'):
                    continue
                d = pairs[0][0]
                a, k = t.at.get((d, PAIR_A1)), t.at.get((d, PAIR_K2))
                if not t.need((a == sense) != (k == sense), f'{label}: {d} has no standby diode to the - input of {u}{s}'):
                    continue
                # Current leaves a MAX cell through the diode with its cathode at the bus.
                kind, bus = ('MAX', k) if a == sense else ('MIN', a)
                t.need(kind not in cells, f'{label}: two {kind} cells')
                cells[kind] = bus
                buses[kind].add(bus)
                r, end = t.through(sense, '22k', f'{label} {kind} feedback')
                t.need(end == bus, f'{label}: feedback of the {kind} cell ends on {end}')
                c, end = t.through(drive, '47p', f'{label} {kind} compensation')
                t.need(end == sense, f'{label}: compensation of the {kind} cell ends on {end}')
                t.members(drive, [(u, o), (d, PAIR_MID), *(n for n in nets.get(drive, ()) if n[0] == c)], f'{label} {kind} drive')
                t.members(sense, [(u, i), (d, PAIR_A1 if kind == 'MAX' else PAIR_K2), *(n for n in nets.get(sense, ()) if n[0] in (r, c))], f'{label} {kind} feedback')
                returns[kind] += [(d, PAIR_K2 if kind == 'MAX' else PAIR_A1), (r, '1'), (r, '2')]
                used[u, s] = f'{name} {jack} {kind}'
                mine |= {d, r, c}
            t.need(set(cells) == {'MAX', 'MIN'}, f'{label}: cells {sorted(cells)}')
            t.members(node, [*clamps, *(n for n in nets.get(node, ()) if n[0] == series), *t.on(node, 'opamp')], f'{label} behind the series resistor')
            mine |= {load, series, *(d for d, _ in clamps)}
        for kind, jack, rail_net in (('MAX', outs[0], vee), ('MIN', outs[1], vcc)):
            label = f'set {name} {kind}'
            if not t.need(len(buses[kind]) == 1, f'{label}: the two cells end on {sorted(map(str, buses[kind]))}'):
                continue
            bus = buses[kind].pop()
            pull = [n for n in t.on(bus, '22k') if n not in returns[kind]]
            if t.need(len(pull) == 1, f'{label}: bus resistors {pull}'):
                ref, pin = pull[0]
                end = t.at.get((ref, '2' if pin == '1' else '1'))
                t.need(end == rail_net, f'{label}: the bus resistor {ref} goes to {end}, not {rail_net}')
                mine.add(ref)
            for u, s, o, i in sections(t, bus, label, 1):
                drive, sense = t.at.get((u, o)), t.at.get((u, i))
                r, end = t.through(drive, '1k', f'{label} output')
                t.need(end == tips[jack], f'{label}: the 1k ends on {end}, not at the tip of {jack}')
                f, back = t.through(sense, '4.7k', f'{label} output feedback')
                t.need(back == tips[jack], f'{label}: output feedback comes from {back}, not from the tip of {jack}')
                c, end = t.through(drive, '560p', f'{label} output compensation')
                t.need(end == sense, f'{label}: output compensation ends on {end}')
                t.members(drive, [(u, o), *(n for n in nets.get(drive, ()) if n[0] in (r, c))], f'{label} output drive')
                t.members(sense, [(u, i), *(n for n in nets.get(sense, ()) if n[0] in (f, c))], f'{label} output feedback')
                t.members(tips[jack], [(jack, 'T'), *(n for n in nets.get(tips[jack], ()) if n[0] in (r, f))], f'{label} tip')
                used[u, s] = label
                mine |= {r, f, c}
            t.members(bus, [n for n in nets.get(bus, ()) if n in returns[kind] or n in pull or kinds.get(n[0]) == 'opamp'], f'{label} bus')
            switch = t.at.get((jack, 'TN'))
            t.need(switch is None or (len(nets[switch]) == 1 and switch.startswith('unconnected-')), f'{jack}: switch contact is on {switch}')
        for jack in spec.SETS[name]:
            t.need(t.at.get((jack, 'S')) == gnd, f'{jack}: sleeve is on {t.at.get((jack, "S"))}')
        for ref in mine - {None}:
            t.need(owner.setdefault(ref, name) == name, f'{ref} is shared by sets {owner[ref]} and {name}')
    for net, nodes in nets.items():
        shared = {owner[r] for r, _ in nodes if r in owner}
        t.need(len(shared) < 2 or net in spec.GLOBAL, f'{net} joins sets {sorted(shared)}')
    amps = sorted(r for r, k in kinds.items() if k == 'opamp')
    t.need(set(used) == {(u, s) for u in amps for s in OPA}, f'{len(used)} of {4 * len(amps)} op amp sections are used')
    for u in amps:
        t.need(t.at.get((u, OPA_VP)) == vcc and t.at.get((u, OPA_VM)) == vee, f'{u} supply pins are wrong')
    for supply in (vcc, vee):
        n = sum(1 for r, _ in t.on(supply, '100n') if gnd in (t.at.get((r, '1')), t.at.get((r, '2'))))
        t.need(n == len(amps), f'{supply} has {n} decoupling capacitors for {len(amps)} op amps')
    return [f'{module}: {e}' for e in t.errors]


def sections(t: Trace, net: str, label: str, count: int) -> list[tuple[str, str, str, str]]:
    """(reference, section, output pin, inverting pin) of the op amp sections whose + input is on a net."""
    found = [(u, s, o, i) for u, pin in t.on(net, 'opamp') for s, (o, i, p) in OPA.items() if p == pin]
    t.need(len(found) == count and len(found) == len(t.on(net, 'opamp')), f'{label}: {t.on(net, "opamp")} on {net}, expected {count} + inputs')
    return found


def inventory(variant: str) -> dict[str, tuple]:
    out = {}
    for line in json.loads(INVENTORY.read_text())['lines']:
        out |= {p['refdes']: (line['mpn'], line['manufacturer'], line['lcsc']) for p in line['placements'] if p['board'] == variant and not p['dnp']}
    return out


def check_board(root: Path, variant: str, erc=True) -> tuple[list[str], dict[str, set], dict[str, str]]:
    """(findings, nets, kinds) of one schematic."""
    sch = root / 'hardware' / variant / 'cad' / f'{variant}.kicad_sch'
    errors = []
    with tempfile.TemporaryDirectory() as d:
        if erc:
            kicad('sch', 'erc', '--severity-all', '--format', 'json', '-o', f'{d}/erc.json', sch)
            report = json.loads(Path(f'{d}/erc.json').read_text())
            errors += [f'{variant}: ERC {v["type"]}: {v["description"]}' for s in report['sheets'] for v in s['violations']]
        kicad('sch', 'export', 'netlist', '--format', 'kicadxml', '-o', f'{d}/net.xml', sch)
        nets, parts = read_netlist(Path(f'{d}/net.xml'))
    unknown = {r: p[0] for r, p in parts.items() if p[0] not in KINDS}
    if unknown:
        return errors + [f'{variant}: unknown parts {unknown}'], {}, {}
    at = {node: name for name, nodes in nets.items() for node in nodes}
    for pin, want in spec.nets(variant).items():
        have = at.pop(pin, None)
        if have != want and not (want is None and (have or '').startswith('unconnected-')):
            errors.append(f'{variant}: {pin} is on {have}, the specification says {want}')
    errors += [f'{variant}: unexpected pin {pin}' for pin in at]
    if (want := {r: (p['MPN'], p['Manufacturer'], p['LCSC'], p['footprint']) for r, p in spec.placed(variant).items()}) != parts:
        errors.append(f'{variant}: parts differ from the specification: {sorted(set(parts.items()) ^ set(want.items()))}')
    if (listed := inventory(variant)) != (have := {r: p[:3] for r, p in parts.items()}):
        errors.append(f'{variant}: parts differ from the inventory: {sorted(set(have.items()) ^ set(listed.items()))}')
    return errors, nets, {r: k for r, p in parts.items() if (k := KINDS[p[0]]) not in ('link', 'spacer')}


def check(root: Path, module: str, erc=True) -> list[str]:
    errors, boards, kinds = [], [], {}
    for variant in spec.MODULES[module]:
        found, nets, mine = check_board(root, variant, erc)
        errors += found
        boards.append(nets)
        if twice := kinds.keys() & mine.keys():
            errors.append(f'{module}: {sorted(twice)} are on two boards')
        kinds |= mine
    return errors + check_nets(module, boards, kinds) if all(boards) else errors


def move(node, net):
    """Mutation: put one pin on another net. Nets are named by one of their pins."""
    def change(nets):
        target = next(k for k, v in nets.items() if net in v or k == net)
        for nodes in nets.values():
            nodes.discard(node)
        nets[target].add(node)
    return change


def swap(ref):
    def change(nets):
        a, b = (next(k for k, v in nets.items() if (ref, p) in v) for p in '12')
        nets[a].remove((ref, '1')), nets[b].remove((ref, '2')), nets[a].add((ref, '2')), nets[b].add((ref, '1'))
    return change


def short(a, b):
    def change(nets):
        x, y = (next(k for k, v in nets.items() if n in v) for n in (a, b))
        nets[x] |= nets.pop(y)
    return change


def flip(ref):
    """Mutation: a diode pair turned over, so that its anode and its cathode end are exchanged."""
    def change(nets):
        a, b = (next(k for k, v in nets.items() if (ref, p) in v) for p in '12')
        nets[a].remove((ref, '1')), nets[b].remove((ref, '2')), nets[a].add((ref, '2')), nets[b].add((ref, '1'))
    return change


def amp(name, key, which):
    """(reference, pin) of an op amp section by its job; which: 0 output, 1 inverting, 2 non-inverting."""
    chip, unit = spec.USE[name][key]
    return f'U{chip}', spec.SECTIONS[unit][which]


# rule: (expected finding, change to the netlist of the whole module)
MUTATIONS = {
    'the 2.49M behind the series resistor': (r'set A J1, jack side: expected one 2.49M', move(('R1', '1'), ('R3', '2'))),
    'a missing series resistor': (r'set A J2: expected one 4.7k', short(('R4', '1'), ('R4', '2'))),
    'a reversed clamp': (r'clamp D3 is not between the rails', flip('D3')),
    **{f'the diodes of {ref} turned over': (r'two (MAX|MIN) cells', flip(ref)) for ref in (f'D{n}' for n in (5, 6, 7, 8, 11, 12, 13, 14))},
    'a missing standby diode': (r'D5 has no standby diode', move(('D5', '1'), 'VCC')),
    'a missing conducting diode': (r'set A MAX: the two cells end on', move(('D5', '2'), 'VCC')),
    'a diode pair with its middle at the - input': (r'diode pins \[\] at the output', move(('D5', '3'), ('R5', '2'))),
    'feedback of a cell from another bus': (r'feedback of the MAX cell ends on', move(('R5', '1'), ('R10', '1'))),
    'a missing feedback resistor': (r'MAX feedback: expected one 22k', move(('R5', '2'), 'GND')),
    'compensation of a cell from the bus': (r'MAX compensation: expected one 47p', move(('C9', '1'), ('R9', '1'))),
    'the MAX bus resistor to the wrong rail': (r'set A MAX: the bus resistor R9 goes to VCC', move(('R9', '2'), 'VCC')),
    'the MIN bus resistor to the wrong rail': (r'set B MIN: the bus resistor R24 goes to VEE', move(('R24', '2'), 'VEE')),
    'swapped op amp inputs': (r'expected 2 \+ inputs', lambda n: (move(amp('A', ('MAX', 1), 2), ('R5', '2'))(n), move(amp('A', ('MAX', 1), 1), ('R3', '2'))(n))),
    'MAX and MIN jacks swapped': (r'set A MAX: the 1k ends on', lambda n: (move(('J3', 'T'), ('R1', '2'))(n), move(('J4', 'T'), ('R11', '2'))(n), move(('J3', 'T'), ('R12', '2'))(n))),
    'two outputs joined': (r'set A MAX tip', short(('J3', 'T'), ('J4', 'T'))),
    'output feedback from the wrong side of the 1k': (r'set A MAX: output feedback comes from', move(('R13', '1'), ('R11', '1'))),
    'output compensation on another output': (r'set A MAX: output compensation ends on', move(('C13', '2'), amp('A', 'MIN', 1))),
    'a reversed Schottky on +12 V': (r'\+12 V entry: D1 is reversed', swap('D1')),
    'a reversed Schottky on -12 V': (r'-12 V entry: D2 is reversed', swap('D2')),
    'swapped header rails': (r'entry: D[12] is reversed', lambda n: [
        (move(('P5', a), ('D1', '2'))(n), move(('P5', b), ('D2', '1'))(n)) for a, b in (('1', '9'), ('2', '10'))]),
    'a header ground pin on a rail': (r'header ground pins', move(('P5', '3'), ('P5', '1'))),
    'swapped op amp supplies': (r'U2 supply pins are wrong', lambda n: (move(('U2', '4'), 'VEE')(n), move(('U2', '11'), 'VCC')(n))),
    'an input normalled to ground': (r'J1: switch contact is on GND', move(('J1', 'TN'), 'GND')),
    'an input normalled to an output': (r'J2: switch contact is on /FRONT/A_MAX', move(('J2', 'TN'), ('J3', 'T'))),
    'an input normalled to the other set': (r'J5: switch contact is on /FRONT/A_IN1', move(('J5', 'TN'), ('J1', 'T'))),
    'a connected output switch contact': (r'J7: switch contact is on', move(('J7', 'TN'), ('J6', 'T'))),
    'joined inputs of the two sets': (r'joins sets', short(('J1', 'T'), ('J5', 'T'))),
    'joined buses of the two sets': (r'joins sets', short(('R9', '1'), ('R23', '1'))),
    'a sleeve off ground': (r'J3: sleeve is on', move(('J3', 'S'), ('J2', 'T'))),
    'a missing decoupling capacitor': (r'VEE has 2 decoupling', move(('C8', '2'), 'GND')),
}


def link_faults() -> dict:
    """rule: (expected finding, change to the nets of the front and the core board)."""
    def core(change):
        return lambda front, core: change(core)

    def turned(front, core):        # the core board plugged in the wrong way round
        for ref in spec.CONNECTORS:
            a, b = (next(k for k, v in core.items() if (ref, p) in v) for p in '13')
            core[a].remove((ref, '1')), core[b].remove((ref, '3')), core[a].add((ref, '3')), core[b].add((ref, '1'))
    return {
        'an input and an output swapped in a connector': (r'set A J[23]', core(lambda n: (move(('P1', '1'), ('R11', '2'))(n), move(('P2', '2'), ('R2', '1'))(n)))),
        'connectors turned around': (r'connectors with a ground pin: \[\]', turned),
        'a connector without ground': (r"connectors with a ground pin: .*'P1', 'P2', 'P4'", core(move(('P3', '3'), 'unconnected'))),
        'a missing connector pin': (r'connector pins of the core board differ', core(lambda n: [v.discard(('P4', '2')) for v in n.values()])),
        'two outputs joined on the core board': (r'joins /FRONT/A_M(AX|IN) and /FRONT/A_M(AX|IN)', core(short(('R11', '2'), ('R12', '2')))),
    }


def mutate() -> int:
    variant = spec.FRONT

    def pins_by_net(board):
        nets = {}
        for pin, net in spec.nets(board).items():
            nets.setdefault(net or f'unconnected-({pin[0]}-{pin[1]})', set()).add(pin)
        return nets
    boards = [pins_by_net(b) for b in spec.MODULES[variant]]
    clean, _ = join(boards)
    assert not check_nets(variant, boards), check_nets(variant, boards)
    for label, (pattern, change) in MUTATIONS.items():
        nets = {k: set(v) for k, v in clean.items()}
        change(nets)
        found = [e for e in check_nets(variant, [nets]) if re.search(pattern, e)]
        if not found:
            print(f'FAIL accepts {label}: {check_nets(variant, [nets])}')
            return 1
        print(f'PASS rejects {label}: {found[0]}')
    for label, (pattern, change) in link_faults().items():
        copies = [{k: set(v) for k, v in b.items()} for b in boards]
        copies[1].setdefault('unconnected', set())
        change(*copies)
        found = [e for e in check_nets(variant, copies) if re.search(pattern, e)]
        if not found:
            print(f'FAIL accepts {label}: {check_nets(variant, copies)}')
            return 1
        print(f'PASS rejects {label}: {found[0]}')
    # The same rules on edited schematic files, to prove that the KiCad export path reaches them.
    files = {
        'a schematic with an open input': (r'R3.*is on|expected one 4.7k', 'set-a', '(hierarchical_label "IN1"', '(label "OPEN"', 1),
        'a schematic with another resistor': (r'differ from the inventory', 'set-a', '"RC1206FR-071KL"', '"RC0603FR-0722KL"', 0),
    }
    for label, (pattern, sheet, old, new, nth) in files.items():
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(REPO / 'hardware', Path(d) / 'hardware', ignore=shutil.ignore_patterns('fab', 'assembly', 'drawings', '*.glb'))
            path = Path(d) / f'hardware/shared/{sheet}.kicad_sch'
            pieces = path.read_text().split(old)
            path.write_text(old.join(pieces[:nth + 1]) + new + old.join(pieces[nth + 1:]))
            found = [e for e in check(Path(d), variant, erc=False) if re.search(pattern, e)]
        if not found:
            print(f'FAIL accepts {label}')
            return 1
        print(f'PASS rejects {label}: {found[0][:160]}')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mutate', action='store_true')
    a = ap.parse_args()
    if (v := kicad('version')) != KICAD:
        raise SystemExit(f'requires KiCad {KICAD}, found {v}')
    with ThreadPoolExecutor() as pool:
        errors = [e for found in pool.map(lambda m: check(REPO, m), spec.MODULES) for e in found]
    for e in errors:
        print('FAIL', e)
    if errors:
        return 1
    print(f'PASS schematics: {len(spec.VARIANTS)} boards, ERC empty, circuit rules, specification and inventory agree')
    return mutate() if a.mutate else 0


if __name__ == '__main__':
    raise SystemExit(main())
