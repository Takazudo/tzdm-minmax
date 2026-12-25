# Shared hardware

| Path | Purpose |
| --- | --- |
| `gen/spec.py` | Parts, sheets, sets and nets: the only circuit source |
| `gen/generate.py` | Writes the shared sheets and the schematics of both boards (`--check` compares) |
| `gen/stack.py` | What the two boards share: outline, jack column, connectors, spacers, gap |
| `gen/library.py` | Symbols, footprints and package models (`--check` compares with the receipt; `--central PATH` rebuilds from a tzdm-central checkout) |
| `gen/verify.py` | ERC and circuit rules for both boards (`--mutate` proves that faults are rejected) |
| `gen/board_tools.py` | Board building: part placement on both sides, tracks, vias, ground pour, silk, panel holes, stable save, DRC |
| `gen/exports.py` | Review Gerbers, parts list, placement file, assembly drawing, layer SVG, render |
| `gen/model_geometry.py` | Jack, header and cable shapes from their drawings, part envelopes, clearance and conflict helpers, assembly GLB, CAD receipts |
| `panel/` | Panel generator, an unchanged copy from [tzdm-central](https://github.com/Takazudo/tzdm-central/tree/main/panels). `python3 hardware/shared/panel/sync.py --check` compares it. Change it in central, not here |
| `sim/run.py` | ngspice simulation of the whole module with its power entry; writes `sim/results.json` |
| `sim/strays.py` | Capacitance of the tracks and pads of the core board; writes `sim/strays.json`, which `run.py` reads |
| `test/board_check.py`, `test/copper.py` | Checks that both boards share: rebuild, design rules, nets, copper traced without net names |
| `test/test_tools.py` | End-to-end trial of the tools on throwaway boards; also the shortest usage example |

Run with KiCad 10.0.9, `/usr/bin/python3` (for `pcbnew`), numpy 2.5.3 and trimesh 5.2.6. The simulation needs ngspice 42.

## After a change

| Changed | Run, in this order |
| --- | --- |
| `gen/spec.py` | `gen/generate.py`, then everything below |
| `tzdm-minmax-3u-core/cad/layout.py` or `gen/stack.py` | `tzdm-minmax-3u-core/cad/route.py`, `sim/strays.py`, `sim/run.py`, both `cad/build.py` (core first), `node doc/viewer/build.mjs --pin` |

## Frame and sides

Front view, millimetres, X right, Y down. Board files are shifted by `board_tools.ORIGIN` (100, 100). `rear()` in each `layout.py` names the parts on the rear. A jack at rotation 0 has its origin on the barrel axis, the sleeve pad above it and the tip pad below. In this module the jacks are turned by 180 degrees. A rear part mirrors its local Y before it turns, as KiCad stores it: `model_geometry.xform()`.

`model_geometry.placed_features()` gives every body, terminal and cable envelope in board coordinates, with Z as the height above the front face. `conflicts()` lists the ones that come too close.

## Simulation

The limits are checked with `sim/opa4991-fit.lib`, a model of the OPA4991 **fitted to its data sheet**. It is not a maker's model. The run also compares some cases with TI's model, which it downloads and checks by hash; a case that takes longer than 60 s is recorded as NOT RUN. TI does not allow its model to be redistributed, so never commit it. The diodes are fits to their data sheets. Noise is not simulated.

`sim/run.py --check` runs offline and fails when the circuit or its tracks have changed after the recorded run.

## Holds

The jack holes come from the maker's drawing; no real jack has been tried in them. The footprint is a copy of the central one: change it in [tzdm-central](https://github.com/Takazudo/tzdm-central/tree/main/catalog), not here. Nut, washer, terminal and cable bend sizes are trial values.
