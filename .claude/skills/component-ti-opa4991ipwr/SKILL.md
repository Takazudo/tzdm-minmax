---
name: component-ti-opa4991ipwr
description: "Resolve exact Texas Instruments OPA4991IPWR evidence: identity, LCSC code, pins, package, limits, project nets and open checks. Use whenever OPA4991IPWR or its role, footprint, substitution or bring-up is relevant."
---

# Texas Instruments OPA4991IPWR evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-opa4991ipwr](/docs/components/records/opa4991ipwr/): Texas Instruments OPA4991IPWR (TSSOP-14 (PW))

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- Read for this project from SBOS969F.
- The offset limit holds for the main input pair, up to about 2 V below the positive rail. Between about 9.6 V and 10.6 V at a 12 V supply no limit is given.
- TI does not allow its SPICE model to be redistributed. `hardware/shared/sim/run.py` downloads it for a comparison and checks its hash; never commit the model. The gates use `opa4991-fit.lib`, a simple model fitted to the data sheet.
