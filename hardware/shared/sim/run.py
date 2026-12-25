#!/usr/bin/env python3
"""Simulate the core board with both sets and its power entry, and write results.json.

    python3 hardware/shared/sim/run.py             # every gate, writes results.json
    python3 hardware/shared/sim/run.py --check     # offline: the recorded results belong to the current circuit

The deck is built from gen/spec.py. The op amp is opa4991-fit.lib, a simple model fitted to the data sheet. The gates that depend on
it run a second time with the model of Texas Instruments, for comparison. Its licence does not allow redistribution: it stays in the
git-ignored cache, and only its address, hash and results are recorded. Needs ngspice 42 and numpy.
"""
from __future__ import annotations

import argparse
import cmath
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / 'gen'))
import spec  # noqa: E402

RESULTS, STRAYS = HERE / 'results.json', HERE / 'strays.json'
MODEL = HERE / 'opa4991-fit.lib'
CACHE = ROOT / '.circuit-cache/models/SBOMB49'
VENDOR = {'title': 'TI OPA2991 PSpice model Rev. B, one amplifier of the OPAx991 family', 'url': 'https://www.ti.com/lit/zip/SBOMB49',
          'zip_sha256': '52ee8d475ac133a224b4f8a782453aab9c13d9a54c639417df09a453e3ff4674', 'file': 'opa2991.lib'}

VOS_MAX = 830e-6          # OPA4991 offset limit at 25 C and the lower input pair (SBOS969F)
FUSE_R = 4.5              # 1206L016 R1max, one hour after reflow or a trip
R_1206_W = 0.25           # RC1206 rating at 70 C
CLAMP_A, OPA_IN_A = 0.160, 0.010   # BAV199 single-diode continuous current, OPA4991 input current limit
IQ_MAX = 685e-6           # per amplifier, 25 C
CABLES = (0, 100e-12, 330e-12, 1e-9, 3.3e-9, 10e-9)
SETS = tuple(spec.SETS)
OUTS = tuple(f'{s}_{k}' for s in SETS for k in spec.KINDS)
VENDOR_SECONDS = 60          # a case that needs longer with the TI model is reported as NOT RUN
USED = {'vendor': None}      # file of the TI model while the comparison runs
CELLS = tuple(f'{k}{n}' for k in spec.KINDS for n in (1, 2))


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def strays() -> dict[str, float]:
    """Capacitance of the real tracks to ground, farad by net. Written by strays.py from the board file."""
    return {k: v * 1e-12 for k, v in json.loads(STRAYS.read_text())['picofarad'].items()} if STRAYS.exists() else {}


def circuit_digest() -> str:
    """Hash of everything the deck is built from: values, nets, models and strays."""
    parts = {r: p['value'] for r, p in spec.placed(spec.CORE).items()}
    nets = sorted((r, p, n or '') for (r, p), n in spec.nets(spec.CORE).items())
    models = [sha(p.read_bytes()) for p in (HERE / 'diodes.lib', MODEL)]
    return sha(json.dumps([parts, nets, spec.SWITCH, FUSE_R, VOS_MAX, models, sorted(strays().items())]).encode())


def value(text: str) -> float:
    number, unit = re.match(r'([\d.]+)([pnukM]?)', text).groups()
    return float(number) * {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'k': 1e3, 'M': 1e6, '': 1}[unit]


def node(net: str | None) -> str:
    return '0' if net == spec.GND else re.sub(r'\W+', '_', net or 'nc').strip('_').lower()


def v(net: str) -> str:
    return f'v({node(net)})'


def deck(control: str, inputs: dict[str, str] | None = None, rail=12.0, vos: float | dict = 0.0, loads=None, loop=None, off=False,
         ramp=True, iq=None, stray=None, change=None) -> str:
    """inputs: {'A_IN1': source text}; an input that is missing is an empty jack, joined to the other input of its set by the switch.
    vos: one offset for every amplifier or {drive net: volts}. loads: {output: (ohm, farad)}. loop: drive net of the amplifier that gets the
    loop-gain injection sources. change: {MPN or reference: value} replaces a value. The supplies rise in 20 us unless ramp is off."""
    vendor = USED['vendor']
    placed, nets, inputs = spec.placed(spec.CORE), spec.nets(spec.CORE), inputs or {}
    at = lambda ref, pin: node(nets[ref, pin])
    lines = ['* tzdm-minmax core board', f'.include "{vendor or MODEL}"', f'.include "{HERE / "diodes.lib"}"',
             f'.options method=gear abstol={"1e-10 reltol=1e-4" if not vendor else "1e-9 reltol=1e-3 gmin=1e-10"}']
    for ref, p in placed.items():
        kind = p['MPN']
        if kind == spec.LINES['box'][4]:
            # With the module off, the supply rails of the case are taken as shorted to ground.
            for name, pin, volts in (('P', '9', rail), ('N', '1', -rail)):
                lines.append(f'VRAIL{name} {at(ref, pin)} 0 {0 if off else f"PWL(0 0 20u {volts})" if ramp else volts}')
        elif kind == spec.LINES['opamp'][4]:
            for s, (o, i, q) in spec.SECTIONS.items():
                if off:
                    continue      # no unpowered model; the current of the source bounds every input current instead
                drive, x = at(ref, o), f'{ref}{s}'.lower()
                error = vos.get(nets[ref, o], 0.0) if isinstance(vos, dict) else vos
                own = f'{drive}_amp' if loop and node(loop) == drive else drive
                name = 'OPA2991' if vendor else 'OPA4991_FIT'
                pins = f'p{x} {at(ref, i)} {at(ref, "4")} {at(ref, "11")} {own}'
                lines += [f'VOS{x} p{x} {at(ref, q)} DC {error:g}', f'X{x} {pins} {name}' + ('' if vendor or iq is None else f' PARAMS: IQ={iq:g}')]
                if own != drive:
                    lines += [f'VINJ {own} {drive} DC 0 AC 1', f'IINJ 0 {drive} DC 0 AC 0']
        elif kind == 'BAV199-7-F':
            lines += [f'VC{ref} {at(ref, "3")} m{ref} DC 0', f'X{ref}L {at(ref, "1")} m{ref} BAV199_LEAK', f'X{ref}H m{ref} {at(ref, "2")} BAV199_LEAK']
        elif kind == 'BAV99,215':
            lines += [f'D{ref}A {at(ref, "1")} {at(ref, "3")} D_BAV99_TYP', f'D{ref}B {at(ref, "3")} {at(ref, "2")} D_BAV99_TYP']
        elif kind == 'SS14-E3/61T':
            lines.append(f'D{ref} {at(ref, "2")} {at(ref, "1")} D_SS14_TYP')
        elif kind == '1206L016WR':
            lines.append(f'R{ref} {at(ref, "1")} {at(ref, "2")} {FUSE_R}')
        elif ref[0] in 'RC':
            lines.append(f'{ref} {at(ref, "1")} {at(ref, "2")} {value((change or {}).get(ref, (change or {}).get(kind, p["value"]))):g}')
        elif kind not in (spec.LINES['socket'][4],):
            raise SystemExit(f'no model for {ref} {kind}')
    for out in OUTS:
        ohm, farad = (loads or {}).get(out, (100e3, 0))
        lines.append(f'RL_{out} {node("/" + out)} 0 {ohm:g}')
        if farad:
            lines.append(f'CL_{out} {node("/" + out)} 0 {farad:g}')
    empty = [i for i in spec.SWITCH if i not in inputs]
    lines += [f'V_{i} {node("/" + i)} 0 {source}' for i, source in inputs.items()]
    # Two empty jacks join the same two tips twice.
    lines += [f'RSW_{i} {node("/" + i)} {node("/" + spec.SWITCH[i])} 0.05' for i in empty]
    lines += [f'CS{n} {node(net)} 0 {farad:g}' for n, (net, farad) in enumerate(sorted((strays() if stray is None else stray).items())) if farad]
    return '\n'.join([*lines, '.control', 'set numdgt=12', control, '.endc', '.end']) + '\n'


def spice(text: str) -> list:
    """Arrays of the numbers that the deck wrote to out*.txt with wrdata."""
    import numpy as np
    seconds = VENDOR_SECONDS if USED['vendor'] else 600
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / '.spiceinit').write_text('set ngbehavior=psa\nset num_threads=1\nset noaskquit\n')
        (Path(d) / 'deck.cir').write_text(text)
        r = subprocess.run(['ngspice', '-b', 'deck.cir'], cwd=d, capture_output=True, text=True, timeout=seconds, env=dict(os.environ, HOME=d))
        files = sorted(Path(d).glob('out*'))
        if not files or re.search(r'(?m)^Error|imestep too small|aborted', r.stdout + r.stderr):
            raise RuntimeError('ngspice failed:\n' + (r.stdout + r.stderr)[-2500:])
        return [np.loadtxt(f, ndmin=2) for f in files]


def tran(names: list[str], stop: str, step: str, **kw):
    """(time, one column per name) of a transient run from zero, with the supplies rising in the first 20 us."""
    y = spice(deck(f'tran {step} {stop} 0 {step} uic\nwrdata out ' + ' '.join(names), **kw))[0]
    return y[:, 0], y[:, 1::2]


def settled(names: list[str], **kw) -> list[float]:
    """Values 1.5 ms after switching on."""
    return [float(x) for x in tran(names, '1.5m', '2u', **kw)[1][-1]]


# --- gates ----------------------------------------------------------------------------------------------------

def both(first, second) -> dict[str, str]:
    """The same two signals into both sets."""
    return {f'{s}_IN{n}': x if isinstance(x, str) else f'DC {x}' for s in SETS for n, x in ((1, first), (2, second))}


def dc_error(first, second, vos=0.0, rail=12.0, ends=False, **kw) -> tuple[float, float]:
    """(MAX, MIN) at the jacks less the higher and the lower input voltage, the worst of the two sets."""
    row = settled([v('/' + o) for o in OUTS], inputs=both(first, second), vos=vos, rail=rail, **kw)
    worst = lambda k, ideal: max((row[OUTS.index(f'{s}_{k}')] - ideal for s in SETS), key=abs)
    return worst('MAX', max(first, second)), worst('MIN', min(first, second))


def gates_handover() -> tuple[float, float, float]:
    """5 V gates of 200 us with 1 us edges, the second starts as the first ends: lowest MAX meanwhile, time below 4.5 V, highest MIN outside the edge.
    Then both gates high together with a delay: the highest MIN while only one is high."""
    t, y = tran([v('/A_MAX'), v('/A_MIN')], '600u', '0.05u', inputs=both('PULSE(0 5 100u 1u 1u 200u 1)', 'PULSE(0 5 301u 1u 1u 200u 1)'))
    inside = (t > 110e-6) & (t < 495e-6)
    dip = float(y[inside, 0].min())
    low = y[:-1, 0][inside[:-1]] < 4.5
    return dip, float((low * (t[1:] - t[:-1])[inside[:-1]]).sum()), float(y[(t > 60e-6), 1].max())


def overlap() -> tuple[float, float, float]:
    t, y = tran([v('/A_MAX'), v('/A_MIN')], '600u', '0.05u', inputs=both('PULSE(0 5 100u 1u 1u 200u 1)', 'PULSE(0 5 200u 1u 1u 200u 1)'))
    one = ((t > 60e-6) & (t < 199e-6)) | ((t > 306e-6) & (t < 590e-6))
    return float(y[one, 1].max()), float(y[(t > 210e-6) & (t < 295e-6), 1].min()), float(y[(t > 110e-6) & (t < 395e-6), 0].min())


def ringing(t, y, start, end) -> tuple[float, float, float]:
    """(overshoot in % of the step, us until the error stays below 1 mV, peak to peak of the last 5 us in mV) of one step."""
    import numpy as np
    before, after = float(np.interp(start - 1e-6, t, y)), float(y[(t > end - 5e-6) & (t < end)].mean())
    m = (t > start) & (t < end)
    size = after - before
    out = abs(y[m] - after) > 1e-3
    last = t[m][np.nonzero(out)[0][-1]] - start if out.any() else 0.0
    return float(((y[m] - after) / size).max() * 100), last * 1e6, float(np.ptp(y[(t > end - 5e-6) & (t < end)]) * 1e3)


def bus_step(kind: str, up: bool, base: float, **kw):
    """0.1 V step of the leading input, seen at the bus and at the jack."""
    other = base - 3 if kind == 'MAX' else base + 3
    a, b = (base, base + 0.1) if up else (base + 0.1, base)
    t, y = tran([v(f'/A/{kind}_BUS'), v(f'/A_{kind}')], '200u', '0.02u', inputs=both(f'PULSE({a} {b} 100u 50n 50n 1 2)', other), **kw)
    return ringing(t, y[:, 0], 100e-6, 199e-6), ringing(t, y[:, 1], 100e-6, 199e-6)


def loop_gain(drive: str, inputs, loads=None, **kw) -> tuple[float, float]:
    """(phase margin, crossover) by Middlebrook's double injection at the output of one amplifier."""
    n = node(drive)
    control = ('op\n' f'ac dec 100 1k 100meg\nlet tv=-v({n}_amp)/v({n})\nwrdata out1 tv\n'
               f'alter vinj ac=0\nalter iinj ac=1\nac dec 100 1k 100meg\nlet ti=-i(vinj)/(i(vinj)+1)\nwrdata out2 ti')
    a, b = spice(deck(control, inputs=inputs, loads=loads, loop=drive, ramp=False, **kw))
    phase, last, points = 0.0, None, []
    for (f, p, q), (_, r, s) in zip(a, b):
        tv, ti = complex(p, q), complex(r, s)
        points.append((f, (tv * ti - 1) / (tv + ti + 2)))
    for f, g in points:
        phase = cmath.phase(g) if last is None else phase + cmath.phase(g / last)
        last = g
        if abs(g) < 1:
            return math.degrees(phase) + 180, f
    raise RuntimeError(f'no crossover for {drive}')


def cable_step(farad: float, out: str) -> tuple[float, float, float]:
    """The same step at a jack with a cable of this capacitance on it, the others open."""
    kind = out[2:]
    t, y = tran([v('/' + out)], '400u', '0.05u', inputs=both('PULSE(1 1.1 100u 50n 50n 1 2)', -2 if kind == 'MAX' else 4), loads={out: (100e3, farad)})
    return ringing(t, y[:, 0], 100e-6, 399e-6)


def one_cable(vos) -> float:
    """5 V peak, 1 kHz into the first input of each set, the other one empty: largest distance of an output from the input after 0.2 ms."""
    t, y = tran([v('/' + x) for x in (*OUTS, 'A_IN1', 'B_IN1')], '2.2m', '0.5u', inputs={f'{s}_IN1': 'SIN(0 5 1000)' for s in SETS}, vos=vos)
    return float(max(abs(y[t > 2e-4, n] - y[t > 2e-4, 4 + n // 2]).max() for n in range(4)))


def audio(f: float) -> tuple[float, float]:
    """Error below 20 kHz against the ideal curve of the two input signals, in dB of the ideal curve, for MAX and MIN. 5 V at f and 3 V at 1.5 f around 1 V."""
    import numpy as np
    span = 4 / f
    t, y = tran([v('/A_MAX'), v('/A_MIN'), v('/A_IN1'), v('/A_IN2')], f'{span + 1e-4}', f'{1 / f / 4000}', inputs=both(f'SIN(0 5 {f})', f'SIN(1 3 {f * 1.5})'))
    grid = np.linspace(1e-4, 1e-4 + span, 16384, endpoint=False)
    ins, out = [np.interp(grid, t, y[:, k]) for k in (2, 3)], []
    for k, pick in ((0, np.maximum), (1, np.minimum)):
        ideal = pick(*ins)
        error, whole = (np.abs(np.fft.rfft(x)) for x in (np.interp(grid, t, y[:, k]) - ideal, ideal))
        hz = np.arange(len(whole)) / span
        band = (hz > 1) & (hz <= 20e3)
        out.append(float(20 * np.log10(np.sqrt((error[band] ** 2).sum() / (whole[band] ** 2).sum()))))
    return tuple(out)


def shorted(out: str, high: float) -> tuple[float, float, float]:
    """(largest move of another output in V, power in the 1 k, current) with one output at ground, 12.6 V rails."""
    names, drive = [v('/' + o) for o in OUTS], f'/{out[0]}/{out[2:]}_DRV'
    kw = dict(inputs=both(high, high / 2), rail=12.6)
    free, short = settled(names, **kw), settled([*names, v(drive)], loads={out: (1e-3, 0)}, **kw)
    volts = abs(short[4] - short[OUTS.index(out)])
    return max(abs(a - b) for o, a, b in zip(OUTS, free, short) if o != out), volts ** 2 / 1e3, volts / 1e3


def overvoltage(volts: float, off: bool) -> tuple[float, float]:
    """(clamp current, current of the source) with this voltage at both inputs of a set."""
    row = settled(['i(vcd3)', 'i(vcd4)', 'i(v_a_in1)', 'i(v_a_in2)'], inputs={'A_IN1': f'PWL(0 0 200u 0 300u {volts})', 'A_IN2': f'PWL(0 0 200u 0 300u {volts})'}, off=off)
    return max(map(abs, row[:2])), max(map(abs, row[2:]))


def reach(rail: float) -> float:
    """Highest whole 0.1 V that both outputs follow within 5 mV, with +V and -V at the inputs."""
    best = 0.0
    for tenth in range(95, 121):
        level = tenth / 10
        if max(map(abs, dc_error(level, -level, rail=rail))) > 5e-3:
            break
        best = level
    return best


def gates() -> dict:
    cpus = os.cpu_count()
    pool, jobs = ThreadPoolExecutor(cpus), {}
    put = lambda key, f, *a, **kw: jobs.__setitem__(key, pool.submit(f, *a, **kw))
    pairs = ((10, -10), (-10, 10), (10, 9.9), (-10, -9.9), (5, -5), (0, 3), (3, 3))
    for pair in pairs:
        for off in (-VOS_MAX, VOS_MAX):
            put(('dc', *pair, off), dc_error, *pair, vos=off)
    for pair in pairs:
        put(('ideal', *pair), dc_error, *pair)
    for rail in (11.4, 12.0):
        put(('reach', rail), reach, rail)
    put('handover', overlap)
    put('coincident', gates_handover)
    for kind in spec.KINDS:
        for up in (True, False):
            for base in (-8.0, 1.0, 8.0):
                put(('step', kind, up, base), bus_step, kind, up, base)
    for out in OUTS:
        for farad in CABLES:
            put(('cable', out, farad), cable_step, farad, out)
    # Input 1 leads MAX and input 2 leads MIN; then the other way round. Each cell is idle once and active once.
    for lead, (a, b) in (('1', (1, -2)), ('2', (-2, 1))):
        for cell in CELLS:
            for s in SETS:
                state = 'active' if (cell[3] == lead) == (cell[:3] == 'MAX') else 'idle'
                put(('loop', f'/{s}/{cell}_O', state, 0), loop_gain, f'/{s}/{cell}_O', both(a, b))
    for out in OUTS:
        for farad in CABLES:
            put(('loop', f'/{out[0]}/{out[2:]}_DRV', 'output', farad), loop_gain, f'/{out[0]}/{out[2:]}_DRV', both(1, -2), {out: (100e3, farad)})
    drives = {s: {n for n in {x for x in spec.nets(spec.CORE).values() if x} if re.fullmatch(rf'/{s}/\w+(_O|_DRV)', n)} for s in SETS}
    for sign in (1, -1):
        put(('one cable', sign), one_cable, sign * VOS_MAX)
        # The offsets of the two cells against each other, too.
        mixed = {n: sign * VOS_MAX * (-1 if '1_O' in n else 1) for s in SETS for n in drives[s]}
        put(('one cable mixed', sign), one_cable, mixed)
    for out in OUTS:
        for high in (10, -10):
            put(('short', out, high), shorted, out, high)
    for volts in (12, -12):
        for off in (False, True):
            put(('over', volts, off), overvoltage, volts, off)
    supply = ['i(vrailp)', 'i(vrailn)']
    put('supply', settled, supply)
    put('supply max', settled, supply, iq=IQ_MAX)
    put('supply short', settled, supply, inputs=both(10, 10), rail=12.6, iq=IQ_MAX, loads={o: (1e-3, 0) for o in OUTS})
    for f in (100, 1000, 5000):
        put(('audio', f), audio, f)
    r = {k: j.result() for k, j in jobs.items()}
    pick = lambda name: {k[1:]: x for k, x in r.items() if isinstance(k, tuple) and k[0] == name}

    table = {}

    def gate(name, limit, result, passed, **detail):
        table[name] = {'limit': limit, 'result': result, 'status': 'PASS' if passed else 'FAIL', **detail}
    where, err = max(((k, max(map(abs, x))) for k, x in pick('dc').items()), key=lambda kv: kv[1])
    gate('DC error of MAX and MIN, up to +/-10 V, 100 k load, 12.0 V supply, every op amp offset at its limit', '2.0 mV or less', f'{err * 1e3:.2f} mV', err <= 2e-3,
         worst=f'inputs {where[0]} V and {where[1]} V', without_offsets=f'{max(max(map(abs, x)) for x in pick("ideal").values()) * 1e3:.2f} mV',
         note='The data sheet gives the offset limit for the lower input pair, up to about 2 V below the positive rail. Between about 9.6 V and 10.6 V at a 12 V supply both pairs work and it gives no limit.')
    gate('Range at 12.0 V supply', '+/-10 V', f'+/-{r["reach", 12.0]:.1f} V', r['reach', 12.0] >= 10, at_11_4_volts=f'+/-{r["reach", 11.4]:.1f} V')
    high_min, both_high, lowest = r['handover']
    dip, below, _ = r['coincident']
    gate('MAX while one 5 V gate ends and the other one is on, 1 us edges', 'never below 3 V', f'{lowest:.2f} V', lowest >= 3,
         note=f'If the second gate starts in the same microsecond in which the first one ends, the ideal curve itself falls to 2.5 V; simulated {dip:.2f} V, {below * 1e6:.1f} us below 4.5 V.')
    gate('MIN while only one 5 V gate is high', 'never above 0.5 V', f'{high_min:.2f} V', high_min <= 0.5, both_high=f'{both_high:.2f} V')
    step = {k: x[0] for k, x in pick('step').items()}
    where, worst = max(step.items(), key=lambda kv: kv[1][0])
    gate('Step of 0.1 V at the bus', 'overshoot 40 % or less, within 1 mV after 10 us, no lasting oscillation',
         f'{worst[0]:.0f} %, {max(x[1] for x in step.values()):.1f} us, {max(x[2] for x in step.values()):.3f} mV left',
         worst[0] <= 40 and all(x[1] <= 10 and x[2] < 0.05 for x in step.values()), worst=f'{where[0]} at {where[2]:g} V, {"up" if where[1] else "down"}',
         at_the_jack=f'{max(x[1][0] for x in pick("step").values()):.0f} %')
    cable = pick('cable')
    where, worst = max(cable.items(), key=lambda kv: kv[1][0])
    gate('Every output with 0 to 10 nF of cable', 'no lasting oscillation', f'{max(x[2] for x in cable.values()):.3f} mV left', all(x[2] < 0.05 for x in cable.values()),
         worst_overshoot=f'{worst[0]:.0f} %, {where[0].replace("_", " ")} with {where[1] * 1e9:g} nF', settled=f'{max(x[1] for x in cable.values()):.1f} us')
    loop = pick('loop')
    where, worst = min(loop.items(), key=lambda kv: kv[1][0])
    least = lambda state: min(x[0] for k, x in loop.items() if k[1] == state)
    gate('Loop margin of each amplifier, idle and active, outputs with 0 to 10 nF', '30 degrees at the least, 45 wanted', f'{worst[0]:.0f} degrees', worst[0] >= 30,
         worst=f'{where[0].strip("/").replace("/", " ").replace("_", " ")} {where[1]}, {where[2] * 1e9:g} nF, crossover {worst[1] / 1e6:.2f} MHz',
         active_cells=f'{least("active"):.0f} degrees', idle_cells=f'{least("idle"):.0f} degrees', outputs=f'{least("output"):.0f} degrees')
    err = max(*pick('one cable').values(), *pick('one cable mixed').values())
    gate('One cable into a set, 5 V peak, 1 kHz, offsets included', 'both outputs within 5 mV of the input', f'{err * 1e3:.2f} mV', err <= 5e-3)
    moved, watts, amp = (max(x[n] for x in pick('short').values()) for n in range(3))
    gate('One output shorted to GND', f'others move 1 mV or less; 1 k below {R_1206_W} W', f'{moved * 1e3:.3f} mV, {watts:.3f} W', moved <= 1e-3 and watts <= R_1206_W, current=f'{amp * 1e3:.1f} mA')
    clamp, total = (max(x[n] for x in pick('over').values()) for n in range(2))
    gate('+/-12 V into both inputs of a set, module on and off', f'clamp {CLAMP_A * 1e3:.0f} mA; op amp inputs {OPA_IN_A * 1e3:.0f} mA or less',
         f'clamp {clamp * 1e3:.2f} mA; source {total * 1e3:.2f} mA per input in total', clamp <= CLAMP_A and total <= OPA_IN_A,
         on=f'source {max(x[1] for k, x in pick("over").items() if not k[1]) * 1e3:.3f} mA',
         note='The unpowered op amp has no model. The current from the source flows through the 4.7 k resistor and bounds every input current.')
    most = max(map(abs, r['supply max'])) * 1e3
    gate('Supply current, nothing patched, op amps at their data sheet maximum at 25 C', '15 mA per rail', f'{most:.1f} mA', most <= 15,
         typical=f'{max(map(abs, r["supply"])) * 1e3:.1f} mA', all_outputs_shorted_at_10_V=f'{max(map(abs, r["supply short"])) * 1e3:.1f} mA')
    report = {'audio error below 20 kHz against the ideal curve, MAX / MIN (dB)': {f'{f} Hz': ' / '.join(f'{x:.0f}' for x in r['audio', f]) for f in (100, 1000, 5000)}}
    return {'gates': table, 'report': report}


def fetch_vendor() -> Path:
    zipped = CACHE / 'SBOMB49.zip'
    if not zipped.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        zipped.write_bytes(urllib.request.urlopen(urllib.request.Request(VENDOR['url'], headers={'User-Agent': 'Mozilla/5.0'}), timeout=60).read())
    if sha(zipped.read_bytes()) != VENDOR['zip_sha256']:
        raise RuntimeError('the TI model archive differs from the recorded hash; review the new revision')
    with zipfile.ZipFile(zipped) as z:
        name = max((n for n in z.namelist() if n.endswith(VENDOR['file'])), key=lambda n: z.getinfo(n).file_size)
        (CACHE / VENDOR['file']).write_bytes(z.read(name))
    return CACHE / VENDOR['file']


def compare() -> dict:
    """The gates that depend on the op amp model, again with the model of Texas Instruments. A case that does not converge is NOT RUN."""
    try:
        USED['vendor'] = fetch_vendor()
    except (OSError, RuntimeError) as problem:
        return {'status': f'NOT RUN: {problem}'}
    cases = {
        'DC error at 10 V and -10 V, without added offsets (mV)': lambda: round(max(map(abs, dc_error(10, -10))) * 1e3, 2),
        'MAX while one gate ends and the other one is on, lowest (V)': lambda: round(overlap()[2], 2),
        'MIN while only one gate is high, highest (V)': lambda: round(overlap()[0], 2),
        'step of 0.1 V at the bus, MAX up at 1 V: overshoot (%), settled (us)': lambda: [round(x, 1) for x in bus_step('MAX', True, 1.0)[0][:2]],
        'step of 0.1 V at the bus, MIN down at 1 V: overshoot (%), settled (us)': lambda: [round(x, 1) for x in bus_step('MIN', False, 1.0)[0][:2]],
        'output MAX with 10 nF of cable: overshoot (%), settled (us), left (mV)': lambda: [round(x, 2) for x in cable_step(10e-9, 'A_MAX')],
        'one cable into a set, 5 V peak, 1 kHz, without added offsets (mV)': lambda: round(one_cable(0.0) * 1e3, 2),
        'loop margin of an active MAX cell (degrees)': lambda: round(loop_gain('/A/MAX1_O', both(1, -2))[0]),
        'loop margin of an idle MAX cell (degrees)': lambda: round(loop_gain('/A/MAX2_O', both(1, -2))[0]),
        'loop margin of the output MAX with 0 and 10 nF (degrees)': lambda: [round(loop_gain('/A/MAX_DRV', both(1, -2), {'A_MAX': (100e3, c)})[0]) for c in (0, 10e-9)],
    }

    def attempt(f):
        try:
            return f()
        except (RuntimeError, subprocess.TimeoutExpired) as problem:
            if isinstance(problem, subprocess.TimeoutExpired):
                return f'NOT RUN: longer than {VENDOR_SECONDS} s'
            text = str(problem)
            return 'NOT RUN: ' + next((x.strip() for x in text.splitlines() if re.search('too small|singular|abort|crossover', x)), 'ngspice gave no result')
    try:
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            return dict(zip(cases, pool.map(attempt, cases.values())))
    finally:
        USED['vendor'] = None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if a.check:
        data = json.loads(RESULTS.read_text())
        if data['circuit_sha256'] != circuit_digest():
            print('FAIL the circuit changed after the simulation: run hardware/shared/sim/run.py')
            return 1
        bad = {k: g['status'] for k, g in data['gates'].items() if g['status'] != 'PASS'}
        print(f'FAIL simulation gates {bad}' if bad else f'PASS {len(data["gates"])} recorded simulation gates belong to this circuit')
        return 1 if bad else 0
    version = re.search(r'ngspice-(\d+)', subprocess.run(['ngspice', '--version'], capture_output=True, text=True).stdout)[1]
    out = {'circuit_sha256': circuit_digest(), 'board': spec.CORE, 'ngspice': version,
           'model': {'op amp': 'opa4991-fit.lib: a simple model fitted to the data sheet, not a vendor model', 'diodes': 'diodes.lib: data sheet fits'},
           'stray capacitance': 'from the tracks of the core board, strays.json' if strays() else 'none, the board is not drawn yet',
           'model_note': 'Noise, distortion and offset drift of the op amp are not in the model. 25 C, typical op amp except where a line says otherwise.', **gates(),
           'comparison with the TI model': {'model': VENDOR, 'results': compare()}}
    RESULTS.write_text(json.dumps(out, indent=2) + '\n')
    for name, g in out['gates'].items():
        print(g['status'], name + ':', g['result'], {k: x for k, x in g.items() if k not in ('status', 'result', 'limit', 'note')})
    print(json.dumps([out['report'], out['comparison with the TI model']['results']], indent=1))
    return 0 if all(g['status'] == 'PASS' for g in out['gates'].values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
