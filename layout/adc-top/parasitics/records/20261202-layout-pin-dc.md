# ADC_TOP input-pin DC verification, 2026-12-02

**PASS.** Both `pinp` and `pinn` are declared on the raw `ADC_TOP` extraction.
All 63 DC operating points converged. At the probe point (`tt`, −40 °C,
2.97 V), each of the 18 CDAC bottom plates tracked its own input through the
enabled fourth-leg T-gate. The verifier checks plate voltage at this point
and convergence across the full grid. [Per-point results and per-plate voltages](../reports/20261202-layout-pin-dc/verify_layout_pin_dc_adc_top.json)

| Driven pin | Bias | Plates probed | Largest absolute error | Tolerance |
| --- | ---: | ---: | ---: | ---: |
| `pinp` | 1.0 V | 9 | 5.80 nV | 5 mV |
| `pinn` | 2.3 V | 9 | 1.62 nV | 5 mV |

## Decision for #1218

Correct the verifier's comparison of drain and source nets. The klayout-tools
pin `875eac3` introduced parasitic terminal legs in #116. For example,
transistor `X$5` connects `pinp` and `\$10` in the August 6 14:04 extraction.
At 19:39 its terminals are `pinp__t0` and `\$10__t0`. The CDAC plate
collector already returns the hub names. Comparing both channel terminals
by hub restores nine distinct plates per input, with the same one-terminal
rule in both extractions. The raw-netlist voltage probe above confirms the
drawn connection. [14:04 netlist](../reports/20260806-140411-968d138/adc_top.para.spice) · [19:39 extraction record](20260806-193910-68ad582.md)

## Reproduction

- **Netlist.** The verifier selected the raw `ADC_TOP` netlist from `20261121-133413-c352cac`, SHA-256 `1a3388666be55a9199f030f67807b8912947e667c6d66e2b836979c0927a1ed4`. The extraction used klayout-tools 0.6.0 (`c622e8a`). [Netlist](../reports/20261121-133413-c352cac/adc_top.para.spice) · [Extraction record](20261121-133413-c352cac.md)
- **Simulation.** Host `host-d3f91a0f`, Linux x86_64, Python 3.12.3, ngspice 47. The `gf180mcuD` PDK matched the open_pdks pin `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.
- **PVT grid.** The `cdac` set covers `tt`, `cap_ff`, `cap_ss`, `mim_ff`, `mim_ss`, `moscap_ff` and `moscap_ss`, each at −40, 27 and 125 °C and at 2.97, 3.30 and 3.63 V.

From the repository root at this revision, run

```sh
python3 layout/adc-top/parasitics/verify_layout_pin_dc.py \
    --top ADC_TOP --corners cdac --json /tmp/verify_layout_pin_dc_adc_top.json
```
