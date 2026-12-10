# Effect of the settled-code readout on the October 8 exact-tie probe

On October 8 the engineering reviewer ran the same 410 ns probe at
`sf_27c_2.97v` on two testbench revisions, on one host with ngspice-46
and gf180mcuD at open_pdks `c6d73a3`. The table transcribes the reviewer's
measurements. The later PR head `01f85017` carried the testbench introduced
in `60336f22`. [Original engineering review](https://github.com/2AMLogic/gf180-sar-adc/pull/413#pullrequestreview-5460875187)

| Testbench revision | Testbench netlist SHA-256 | Last simulated time | Accepted points | Comparator reversals | Mid-rail dwell |
|---|---|---|---:|---:|---:|
| `f063c771` | `cd57d203850b1c88529f20eedfab3c75358ec33405965470cfee1d2cacc9f69d` | 399.655 ns, timestep too small at `vvdd_gate#branch` | 2,446 | 481 | 8.416 ns |
| `60336f22` | `9a9405e60589b8e34e87dca34d9b8746ced365619a0aa704954d30295f6a450c` | 410 ns, reached stop time | 7,337 | 1,483 | 12.636 ns |

On the historical deck the reviewer reproduced the terminal-window median
differential of 3.4 × 10⁻¹⁴ V and two bit-identical samples. The reviewer
did not reproduce an upper bound over that 97-point window. The original
investigation gives 3.8 × 10⁻¹³ V for its **25-point** tail. On the later
deck the reviewer reported a median of 2.7 × 10⁻¹³ V and a minimum of one
ulp between 393 and 399.66 ns. [Historical high-precision probe](20260921-issue-332-quiescent-supply-row-nonconvergence.md#evidence-3--the-differential-is-at-the-floating-point-ulp-not-at-a-solver-tolerance)

Run the following from the repository root of each indicated revision
with the recorded simulator and PDK.

```sh
sha256sum sim/sar-logic-timing-gates-tie/testbench/tb_sar_logic_timing_gates_tie.spice
python3 design/sar-logic/flow/probe_cmp_convergence.py sar-logic-timing-gates-tie \
    --corner sf --temp 27 --vdd 2.97 --until 410n --probe --chatter --numdgt 17
```

The settled-code readout added a buffered copy of `drdy` and an RC guard
on the measurement. At the later revision the probe crossed the old abort
time while the differential still reached the floating-point floor. The
410 ns stop precedes the cadence measurement. For the separate November
run on a third deck, ngspice reported `dev_tie` at `8.50000e-06` s, the
requested stop time. [November single-corner result](../records/20261125-193834-c361768.md) · [Endpoint evidence and retrieval command](../../../spec/decision-records/DR-0033-tie-loop-nonconvergence-coverage-hole.md#single-corner)
