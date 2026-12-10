# Issue #854 Part B -- `ss_-40c` conversion 3 (+15 LSB): trial-level probe (PARTIAL)

Status: **evidence, not a fix.** No RTL, netlist, testbench or bound changed.
Evidence extract: `20261210-issue-854-ss-cold-trial-probe.log.txt` -- the 17
trial-residue samples at `t = 3.0625 us + k x 62.5 ns` (k = 0..16, clk low) from
the baseline run, the `--ic-eng-zero` ring line and conversion table, and the
baseline conversion table. It is an extract, not the full per-timestep dump.

## What was run (single corner, local, main netlist at `aa37ff60`)

```
python3 design/sar-logic/flow/probe_code_readout.py sar-logic-functional-gates \
  --tag se --corner ss --temp -40 --vdd 3.30 --until 4.1u --bits --analog \
  --trials 3.06e-6,4.1e-6
python3 design/sar-logic/flow/probe_code_readout.py sar-logic-functional-gates \
  --tag se --corner ss --temp -40 --vdd 3.30 --until 4.1u --ic-eng-zero --ring
```

(`--trials` takes seconds as floats; `2.0u` raises `ValueError` -- a small
probe-tool wart, not fixed here.)

## Findings

1. **Reproduces #844:** conversion 3 reads 52 vs expected 37 (+15) on main.
2. **Not the `eng` power-up state:** with `--ic-eng-zero` the +15 is
   unchanged (52 vs 37), so the power-up value of the nine engaged flags is
   not the cause. The two arms differ only at conversion 1: baseline
   (`--bits`, 3242 accepted timepoints) reads 6 vs expected 5 (+1 LSB);
   `--ic-eng-zero` (3257 accepted timepoints) reads 5. That +1 LSB is the
   `eng` power-up effect the flag isolates; it is a separate, small datum and
   does not touch the conversion-3 error.
3. **Not the ring** (confirms the 2026-12-10 A/B): ring popcount over the
   scored window is 0..2 for 27 timepoints, longest 0.87 ns, no run > 5 ns.
4. **Trial residue (`topp-topn`, sampled at each trial's clk-low edge):**
   conversion 3 starts at +1528.7 mV (3.0625 us); after the first trials it
   sits at +2.9 mV with `cmpo` high at 3.1875, 3.25, 3.3125 us and +5.5 mV
   at 3.375 us -- i.e. balanced to a few mV, comparator keeping. At
   3.4375 us the residue jumps to **+1477.1 mV** and then halves
   (652, 240, 33, then -70 mV at 3.6875 us) like a fresh search; it ends
   near +/-2 mV by 4.0 us. The +1477.136369 mV value at 3.4375 us equals the
   +1477.136376 mV at 4.0625 us (start of conversion 4) to 7 digits.
   **Unverified reading:** the DAC returns to a first-trial-like state
   mid-conversion at ~3.44 us, after the search had already balanced, which
   would produce the one-sided +15 error. What drives that re-entry
   (a sequencer event, a latch capture, or the behavioural DAC expression
   seeing a select glitch) is not established; the ring readout shows no
   token event there, so it is not the ring.
5. The tt/sf events in the 2026-12-10 A/B (3500 ns) and this ss disturbance
   (3.4375 us) fall in the same ~3.44-3.50 us region; the input is a slow
   ramp (no stimulus step near 3.5 us in the testbench), so a coincidence is
   not excluded but a common cause is worth a probe.

## Not done

* Which `sel_*`/`rel_*` net changes at ~3.40-3.44 us (probe `--nodes` on the
  nine `rel_n_*` / `sel_hi_n_*` pairs) -- next step to name the re-entry.
* The tt/sf pre-3.5 us injection root cause (Part A).
* Pinned-Yosys steps (netlist regeneration, equivalence/STA/P&R/no-net
  re-mint, fleet deck re-run, decision record): Yosys 0.69+post is not on
  this worker (`yosys` here is the unpinned worker build). Tool gap for the
  worker spec, not worked around.
