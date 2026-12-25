# tzdm-minmax

**Look at [tzdm-central](https://github.com/Takazudo/tzdm-central#readme) first.** It has the index of all tzdm modules, the shared parts and circuits, the common dimensions and rules, and the combined holds. This repository holds only what belongs to tzdm-minmax.

Two sets of MIN and MAX for Takazudo Modular (tzdm), Eurorack 3U, 2HP. Each set has two inputs. MAX gives the higher voltage of the two at every moment, MIN the lower one. With one cable in a set, both outputs repeat it.

| Folder | Content |
| --- | --- |
| [`tzdm-minmax-3u`](hardware/tzdm-minmax-3u/README.md) | Front board with the eight jacks, the panel, and the 3D model of the module |
| [`tzdm-minmax-3u-core`](hardware/tzdm-minmax-3u-core/README.md) | Core board behind it, with the circuit and the power header |
| [`shared`](hardware/shared/README.md) | Circuit source, schematics, simulation and board tools |

The digital design is complete: circuit, simulation, two boards, panel and 3D model. It is on physical hold. Nothing is ordered, built or measured.

- Documentation: [start here](doc/src/content/docs/project/index.mdx). The site address will be `https://tzdm-minmax.zudolab.dev`. **It is not live yet** ([what the owner has to set up](circuit/WORKFLOW.md#deployment)). Until then, read it with `pnpm dev`
- [Workflow](circuit/WORKFLOW.md)

```sh
pnpm install
pnpm dev                       # documentation site
bash verification/validate.sh  # offline checks
bash verification/kicad.sh     # KiCad 10.0.9 checks
python3 hardware/shared/sim/run.py  # simulation: ngspice 42, downloads the TI model
node verification/browser.mjs  # 3D viewer and page screenshots, after pnpm build; needs Playwright
```
