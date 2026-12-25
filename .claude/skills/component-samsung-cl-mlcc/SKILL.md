---
name: component-samsung-cl-mlcc
description: "Resolve the exact Samsung Electro-Mechanics capacitors CL31A106KBHNNNE (C13585) and CL10C102JB8NNNC (C163508) with their ratings and DC-bias evidence. Use whenever one of these MPNs, a capacitor rating, bias derating or substitution is relevant."
---

# Samsung CL capacitor evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-cl31a106kbhnnne](/docs/components/records/cl31a106kbhnnne/): Samsung Electro-Mechanics CL31A106KBHNNNE (C1206)
- [rec-cl10c102jb8nnnc](/docs/components/records/cl10c102jb8nnnc/): Samsung Electro-Mechanics CL10C102JB8NNNC (C0603)

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- Evidence carried over from Takazudo/tzdm-ao@ba6106f.
- The loop capacitor is C0G on purpose. An X7R part there would change the response with the signal.
