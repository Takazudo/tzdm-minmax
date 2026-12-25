"""The circuit: two independent sets of MIN and MAX, one power entry, and the connectors between the two boards.

The front board (tzdm-minmax-3u) holds the jacks, the core board (tzdm-minmax-3u-core) the circuit. CONNECTORS joins them.

This is the only maintained electrical source. Every pin of every part is listed; None is a deliberate no-connect.
Orderable identities live here once; the evidence for them is in the component owner bundles.
"""
from __future__ import annotations

from core import Instance, Part, Sheet, designator

LIB = 'tzdm-minmax'
JACK_FP = 'Jack_3.5mm_HOAUC_PJ301CM'
BOX_FP = 'IDC-Header_2x05_XUNPU_Vertical'
PLUG_FP = 'PinHeader_1x03_P2.54mm_HX_SMD_Staggered'
SOCKET_FP = 'PinSocket_1x03_P2.54mm_H8.5mm'
SPACER_FP = 'Spacer_Sinhoo_SMTSO30120_M3x12'
GND, VCC, VEE = 'GND', 'VCC', 'VEE'
GLOBAL = (GND, VCC, VEE)
KINDS = ('MAX', 'MIN')

# kind: (symbol, prefix, value, footprint, MPN, manufacturer, LCSC code; empty = none adopted)
LINES = {
    'jack': ('PJ301CM', 'J', 'PJ301CM', JACK_FP, 'HYCW-PJ301CM-146B', 'HOAUC', 'C56407603'),
    'opamp': ('OPA4991IPWR', 'U', 'OPA4991IPWR', 'TSSOP-14_4.4x5mm_P0.65mm', 'OPA4991IPWR', 'Texas Instruments', 'C2873620'),
    'clamp': ('BAV199-7-F', 'D', 'BAV199-7-F', 'SOT-23', 'BAV199-7-F', 'Diodes Incorporated', 'C155248'),
    'pair': ('BAV99', 'D', 'BAV99', 'SOT-23', 'BAV99,215', 'Nexperia', 'C2500'),
    'schottky': ('D_Schottky', 'D', 'SS14', 'D_SMA', 'SS14-E3/61T', 'Vishay', 'C47460'),
    'fuse': ('Polyfuse', 'F', '160mA 30V PTC', 'R_1206_3216Metric', '1206L016WR', 'Littelfuse', 'C151161'),
    'box': ('Conn_02x05_Odd_Even', 'P', 'IDC2.54-01-05PZS', BOX_FP, 'IDC2.54-01-05PZS', 'XUNPU', 'C7501626'),
    'plug': ('Conn_01x03', 'P', '1x3 plug', PLUG_FP, 'HX PZ2.54-1x3P TP-YQ', 'hanxia', 'C41417360'),
    'socket': ('Conn_01x03', 'P', '1x3 socket', SOCKET_FP, 'PM254V-11-03-H85', 'XFCN', 'C541850'),
    'spacer': ('Spacer', 'M', 'M3 x 12 spacer', SPACER_FP, 'SMTSO30120CTJ-B', 'Sinhoo', 'C5138292'),
    '2.49M': ('R', 'R', '2.49M 1%', 'R_0603_1608Metric', 'RC0603FR-072M49L', 'YAGEO', 'C482797'),
    '22k': ('R', 'R', '22k 1%', 'R_0603_1608Metric', 'RC0603FR-0722KL', 'YAGEO', 'C114065'),
    '4.7k': ('R', 'R', '4.7k 1%', 'R_0603_1608Metric', 'RC0603FR-074K7L', 'YAGEO', 'C99782'),
    '1k': ('R', 'R', '1k 1%', 'R_1206_3216Metric', 'RC1206FR-071KL', 'YAGEO', 'C131398'),
    '47p': ('C', 'C', '47p 50V C0G', 'C_0603_1608Metric', 'CC0603JRNPO9BN470', 'YAGEO', 'C105622'),
    '560p': ('C', 'C', '560p 50V C0G', 'C_0603_1608Metric', 'CC0603JRNPO9BN561', 'YAGEO', 'C107054'),
    '100n': ('C', 'C', '100n 50V X7R', 'C_0603_1608Metric', 'CC0603KRX7R9BB104', 'YAGEO', 'C14663'),
    '10u': ('C', 'C', '10u 50V X5R', 'C_1206_3216Metric', 'CL31A106KBHNNNE', 'Samsung Electro-Mechanics', 'C13585'),
}


def _part(kind: str, ordinal: int, column: float, row: float, pins: dict[str, str | None], role: str, unit: int = 1) -> Part:
    symbol, prefix, value, fp, mpn, maker, lcsc = LINES[kind]
    return Part(symbol, prefix, ordinal, round(38.1 + 50.8 * column, 4), round(38.1 + 45.72 * row, 4), pins, value, f'{LIB}:{fp}',
                {'MPN': mpn, 'Manufacturer': maker, 'LCSC': lcsc, 'Role': role}, unit)


def _power() -> Sheet:
    header = {'1': 'NEG_RAW', '2': 'NEG_RAW', **{str(n): GND for n in range(3, 9)}, '9': 'POS_RAW', '10': 'POS_RAW'}
    parts = [
        _part('box', 5, 0, 1, header, 'Eurorack 10-pin: 1-2 -12 V (red stripe), 3-8 GND, 9-10 +12 V'),
        _part('schottky', 1, 1.5, 0, {'1': 'POS_D', '2': 'POS_RAW'}, '+12 V reverse polarity'),
        _part('fuse', 1, 2.5, 0, {'1': 'POS_D', '2': VCC}, '+12 V resettable fuse'),
        _part('10u', 1, 3.5, 0, {'1': VCC, '2': GND}, 'VCC bulk'),
        _part('schottky', 2, 1.5, 1.5, {'1': 'NEG_RAW', '2': 'NEG_D'}, '-12 V reverse polarity'),
        _part('fuse', 2, 2.5, 1.5, {'1': 'NEG_D', '2': VEE}, '-12 V resettable fuse'),
        _part('10u', 2, 3.5, 1.5, {'1': GND, '2': VEE}, 'VEE bulk'),
    ]
    parts += [Part('PWR_FLAG', '#FLG', n, round(38.1 + 50.8 * (n + 0.5), 4), 175.26, {'1': net}, 'PWR_FLAG', flag=True)
              for n, net in enumerate(GLOBAL, 1)]
    return Sheet('power-box', 'Power entry', tuple(parts))


# OPA4991 TSSOP-14 sections: (output, inverting, non-inverting)
SECTIONS = {1: ('1', '2', '3'), 2: ('7', '6', '5'), 3: ('8', '9', '10'), 4: ('14', '13', '12')}
AMPS = 3
# Which op amp section does what: cell (kind, input) or output (kind). Chosen by the layout of the core board. One chip serves both sets.
USE = {
    'A': {('MAX', 1): (1, 3), ('MIN', 1): (1, 1), ('MAX', 2): (1, 4), ('MIN', 2): (1, 2), 'MAX': (2, 4), 'MIN': (2, 1)},
    'B': {('MAX', 1): (3, 1), ('MIN', 1): (3, 3), ('MAX', 2): (3, 2), ('MIN', 2): (3, 4), 'MAX': (2, 2), 'MIN': (2, 3)},
}


def _set(name: str) -> Sheet:
    """Two inputs, a MAX and a MIN cell for each, and the two outputs. The jacks are on the front board."""
    s = 'AB'.index(name)
    c, d, r = 9 + 6 * s, 3 + 6 * s, 1 + 14 * s        # first numbers of this set
    parts, use = [], USE[name]

    def section(key, column, row, out, inv, non, role):
        chip, unit = use[key]
        o, i, p = SECTIONS[unit]
        return _part('opamp', chip, column, row, {o: out, i: inv, p: non}, role, unit)
    for n in (1, 2):
        parts += [
            _part('2.49M', r + n - 1, 0, 2 * n - 2, {'1': f'IN{n}', '2': GND}, f'IN {n} load, on the jack side'),
            _part('4.7k', r + n + 1, 0.8, 2 * n - 2, {'1': f'IN{n}', '2': f'N{n}'}, f'IN {n} series'),
            _part('clamp', d + n - 1, 1.6, 2 * n - 2, {'1': VEE, '2': VCC, '3': f'N{n}'}, f'IN {n} clamp to the rails'),
        ]
        for k, kind in enumerate(KINDS):
            i, row = 2 * k + n - 1, 2 * n - 2 + k
            drive, sense, bus = f'{kind}{n}_O', f'{kind}{n}_FB', f'{kind}_BUS'
            # MAX: conducting diode 3 to 2, standby diode 1 to 3. MIN: both the other way.
            diodes = {'3': drive, '2': bus, '1': sense} if kind == 'MAX' else {'3': drive, '1': bus, '2': sense}
            parts += [
                section((kind, n), 2.6, row, drive, sense, f'N{n}', 'cells and output drivers'),
                _part('pair', d + 2 + i, 3.6, row, diodes, f'{kind} cell {n}: conducting and standby diode'),
                _part('22k', r + 4 + i, 4.4, row, {'1': bus, '2': sense}, f'{kind} cell {n} feedback'),
                _part('47p', c + i, 5, row, {'1': drive, '2': sense}, f'{kind} cell {n} compensation'),
            ]
    for k, kind in enumerate(KINDS):
        row, drive, sense, bus = 4 + k, f'{kind}_DRV', f'{kind}_SNS', f'{kind}_BUS'
        parts += [
            _part('22k', r + 8 + k, 0, row, {'1': bus, '2': VEE if kind == 'MAX' else VCC}, f'{kind} bus pull'),
            section(kind, 1, row, drive, sense, bus, 'cells and output drivers'),
            _part('560p', c + 4 + k, 2, row, {'1': drive, '2': sense}, f'{kind} output compensation'),
            _part('1k', r + 10 + k, 3, row, {'1': drive, '2': kind}, f'{kind} output short protection'),
            _part('4.7k', r + 12 + k, 4, row, {'1': kind, '2': sense}, f'{kind} output feedback from the jack'),
        ]
    return Sheet(f'set-{name.lower()}', f'Set {name}: MAX and MIN of two inputs', tuple(parts), ('IN1', 'IN2', *KINDS))


def _supply() -> Sheet:
    """Supply pins of the op amps with their capacitors."""
    parts = []
    for u in range(1, AMPS + 1):
        parts += [_part('opamp', u, 0, u - 1, {'4': VCC, '11': VEE}, 'cells and output drivers', 5),
                  _part('100n', 1 + 2 * u, 1, u - 1, {'1': VCC, '2': GND}, f'U{u} VCC decoupling'),
                  _part('100n', 2 + 2 * u, 2, u - 1, {'1': GND, '2': VEE}, f'U{u} VEE decoupling')]
    return Sheet('supply', 'Op amp supply', tuple(parts))


# Jacks in the order of the panel, with the net of their tip and of their switch contact.
SETS = {'A': ('J1', 'J2', 'J3', 'J4'), 'B': ('J5', 'J6', 'J7', 'J8')}      # input 1, input 2, MAX, MIN
SIGNALS = tuple(f'{s}_{p}' for s in SETS for p in ('IN1', 'IN2', *KINDS))
# An empty input repeats the other input of its set.
SWITCH = {f'{s}_IN{n}': f'{s}_IN{3 - n}' for s in SETS for n in (1, 2)}
# Board-to-board connectors: the nets of pins 1, 2 and 3. Pin 2 is the tip of the jack that the plug sits behind.
CONNECTORS = {
    'P1': ('A_IN2', 'A_IN1', GND),
    'P2': ('A_MIN', 'A_MAX', GND),
    'P3': ('B_IN2', 'B_IN1', GND),
    'P4': ('B_MAX', 'B_MIN', GND),
}


def _connectors(kind: str, column: float, role: str) -> list[Part]:
    return [_part(kind, i + 1, column, i, {str(n + 1): net for n, net in enumerate(nets)}, role) for i, nets in enumerate(CONNECTORS.values())]


def _front() -> Sheet:
    """The jacks of both sets."""
    parts = [_part('jack', i + 1, i // 4 * 1.5, i % 4, {'T': net, 'S': GND, 'TN': SWITCH.get(net)}, net.replace('_', ' '))
             for i, net in enumerate(SIGNALS)]
    parts += _connectors('plug', 3, 'to the core board')
    parts += [_part('spacer', n, 4.5, n - 1, {'1': GND}, 'soldered here, an M3 screw holds the core board') for n in (1, 2)]
    return Sheet('front', 'Jacks', tuple(parts))


SHEETS = (_power(), _supply(), _set('A'), _set('B'), _front(),
          Sheet('sockets', 'Connectors to the front board', tuple(_connectors('socket', 0, 'to the front board')), SIGNALS))
FRONT, CORE = 'tzdm-minmax-3u', 'tzdm-minmax-3u-core'
VARIANTS = {
    FRONT: ('tzdm-minmax-3u: 2 x (2 in, MAX, MIN), front board', (Instance('front', 'FRONT', {}, {}),)),
    CORE: ('tzdm-minmax-3u-core: 2 x (2 in, MAX, MIN), core board', (
        Instance('power-box', 'PWR', {}, {}), Instance('supply', 'SUPPLY', {}, {}),
        *(Instance(f'set-{s.lower()}', s, {}, {p: f'{s}_{p}' for p in ('IN1', 'IN2', *KINDS)}) for s in SETS),
        Instance('sockets', 'FROM_FRONT', {}, {s: s for s in SIGNALS}))),
}
MODULES = {FRONT: (FRONT, CORE)}     # module: its boards
MODULE = {board: module for module, boards in MODULES.items() for board in boards}


def placed(variant: str) -> dict[str, dict]:
    """{reference: {kind fields}} of every real part, for boards, parts lists and checks."""
    sheets, out = {s.name: s for s in SHEETS}, {}
    for inst in VARIANTS[variant][1]:
        for p in sheets[inst.sheet].parts:
            if not p.flag:
                out[designator(p, inst)] = dict(value=p.value, footprint=p.footprint.split(':')[1], group=inst.name, **p.attributes)
    return out


def nets(variant: str) -> dict[tuple[str, str], str | None]:
    """(reference, pin) to KiCad net name; None is unconnected."""
    sheets, out = {s.name: s for s in SHEETS}, {}
    for inst in VARIANTS[variant][1]:
        for p in sheets[inst.sheet].parts:
            if p.flag:
                continue
            for pin, net in p.pins.items():
                root = inst.wiring.get(net)
                if root is not None and root not in GLOBAL:
                    net = f'/{root}'
                elif (root or net) in GLOBAL:
                    net = root or net
                elif net is not None:
                    net = f'/{inst.name}/{net}'
                out[designator(p, inst), pin] = net
    return out
