# tzdm-minmax-3u-core

Core board of the 2HP module [tzdm-minmax-3u](../tzdm-minmax-3u/README.md). It carries both MIN/MAX sets, the power entry with a shrouded header, and four sockets that meet the plugs of the front board. Four copper layers, parts on both sides. Digital design complete, on physical hold.

- `cad/layout.py` is the only source of the placement. The outline and the positions of sockets and screw holes come from `../shared/gen/stack.py`, which the front board uses too.
- `cad/route.py` makes the tracks: it runs the grid router `cad/route.cpp` and writes `cad/routes.json`. Needed after a change of the placement or the circuit. The second inner layer is the ground plane and never gets a track.
- After a change of the tracks, run `../shared/sim/strays.py` and `../shared/sim/run.py`: the bus nodes of the MIN/MAX cells feel a few picofarads.
- Then run `/usr/bin/python3 cad/build.py` and the build of the front board, because its 3D model shows both. Commit every file they write.
- `test/check.sh` (needs KiCad) covers the rebuild, design rules, nets and copper isolation, with planted faults. The fit of the stack is checked by `../tzdm-minmax-3u/test/offline.sh`.
