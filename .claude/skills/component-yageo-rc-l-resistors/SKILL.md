---
name: component-yageo-rc-l-resistors
description: "Resolve the exact YAGEO RC_L resistors RC0603FR-072M49L, RC0603FR-0722KL, RC0603FR-074K7L and RC1206FR-071KL. Use whenever one of these MPNs or LCSC IDs, a rating, placement or substitution is relevant."
---

# YAGEO RC_L resistor evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-rc0603fr-072m49l](/docs/components/records/rc0603fr-072m49l/): YAGEO RC0603FR-072M49L (0603)
- [rec-rc0603fr-0722kl](/docs/components/records/rc0603fr-0722kl/): YAGEO RC0603FR-0722KL (0603)
- [rec-rc0603fr-074k7l](/docs/components/records/rc0603fr-074k7l/): YAGEO RC0603FR-074K7L (R0603)
- [rec-rc1206fr-071kl](/docs/components/records/rc1206fr-071kl/): YAGEO RC1206FR-071KL (R1206)

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- 4.7 k and 1 k are carried over from Takazudo/tzdm-b-mult, 2.49 M from tzdm-osc, 22 k from tzdm-scopes.
- The 1 kOhm output resistor is 1206 for its 0.25 W rating: a shorted output puts 0.14 W into it (hardware/shared/sim/results.json).
